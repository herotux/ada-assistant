#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <math.h>

#include "tinyasr.h"

#define CHUNK_SAMPLES 640u       /* 40 ms at 16 kHz, TinyASR live frame */
#define PREROLL_FRAMES 5u        /* 200 ms to preserve the start of a word */
#define STARTUP_SAMPLES 3200u   /* 200 ms; use the 5-frame pre-roll as startup context */
#define START_RMS 0.0015f

static void emit(const char *json) {
    if (json && *json) {
        puts(json);
        fflush(stdout);
    }
}

static int is_end_of_turn(const char *json) {
    const char *p = json;
    while ((p = strstr(p, "\"type\":\"eou\"")) != NULL) {
        const char *prob = strstr(p, "\"p\":");
        if (!prob) return 0;
        prob += 4;
        if (strtof(prob, NULL) > 0.50f) return 1;
        p += 11;
    }
    return 0;
}

static int push_chunk(tinyasr_session *session, const float *pcm, size_t count) {
    const char *events = tinyasr_session_push(session, pcm, count);
    emit(events);
    return is_end_of_turn(events);
}

static void finish_turn(tinyasr_session **session) {
    if (!*session) return;
    emit(tinyasr_session_finish(*session));
    tinyasr_session_free(*session);
    *session = NULL;
    emit("{\"type\":\"turn_end\"}");
}

static int read_chunk(float *pcm) {
    size_t bytes = 0;
    while (bytes < CHUNK_SAMPLES * sizeof(float)) {
        size_t n = fread((uint8_t *)pcm + bytes, 1,
                         CHUNK_SAMPLES * sizeof(float) - bytes, stdin);
        if (n == 0) return bytes == 0 ? 0 : -1;
        bytes += n;
    }
    return 1;
}

int main(int argc, char **argv) {
    if (argc != 3) {
        fprintf(stderr, "Usage: ada-recognize-live MODEL.tzf VAD.onnx < audio.f32\n");
        return 2;
    }

    char err[512] = {0};
    tinyasr_models *models = tinyasr_load_file(argv[1], argv[2], err, sizeof(err));
    if (!models) {
        fprintf(stderr, "TinyASR loading failed: %s\n", err);
        return 3;
    }

    float pending[STARTUP_SAMPLES];
    float chunk[CHUNK_SAMPLES];
    float pre_roll[PREROLL_FRAMES][CHUNK_SAMPLES];
    size_t pre_roll_count = 0;
    size_t pre_roll_next = 0;
    size_t pending_count = 0;
    unsigned int voiced_blocks = 0;
    int capturing = 0;
    unsigned int silence_blocks = 0;
    tinyasr_session *session = NULL;
    const char *debug_env = getenv("ADA_ASR_DEBUG");
    const int debug = debug_env && strcmp(debug_env, "1") == 0;
    unsigned int debug_frames = 0;

    fprintf(stderr, "ADA live recognizer ready (16 kHz, 40 ms frames).\n");

    for (;;) {
        int got = read_chunk(chunk);
        if (got == 0) break;
        if (got < 0) {
            fprintf(stderr, "Incomplete audio frame received.\n");
            break;
        }

        if (!session) {
            memcpy(pre_roll[pre_roll_next], chunk, sizeof(chunk));
            pre_roll_next = (pre_roll_next + 1) % PREROLL_FRAMES;
            if (pre_roll_count < PREROLL_FRAMES) pre_roll_count++;

            double energy = 0.0;
            for (size_t i = 0; i < CHUNK_SAMPLES; i++)
                energy += (double)chunk[i] * chunk[i];
            float rms = (float)sqrt(energy / CHUNK_SAMPLES);

            if (debug && (++debug_frames % 25u) == 0u)
                fprintf(stderr, "ADA ASR debug: idle rms=%.5f voiced=%u preroll=%zu\n", rms, voiced_blocks, pre_roll_count);

            int started_now = 0;
            if (!capturing) {
                if (rms >= START_RMS) voiced_blocks++;
                else voiced_blocks = 0;
                if (voiced_blocks < 2) continue;
                capturing = 1;
                started_now = 1;
                if (debug) fprintf(stderr, "ADA ASR debug: speech start rms=%.5f preroll=%zu\n", rms, pre_roll_count);
                pending_count = 0;
                size_t oldest = (pre_roll_next + PREROLL_FRAMES - pre_roll_count) % PREROLL_FRAMES;
                for (size_t i = 0; i < pre_roll_count; i++) {
                    size_t slot = (oldest + i) % PREROLL_FRAMES;
                    memcpy(pending + pending_count, pre_roll[slot], sizeof(chunk));
                    pending_count += CHUNK_SAMPLES;
                }
            }

            if (!started_now && pending_count + CHUNK_SAMPLES <= STARTUP_SAMPLES) {
                memcpy(pending + pending_count, chunk, sizeof(chunk));
                pending_count += CHUNK_SAMPLES;
            }

            if (pending_count < STARTUP_SAMPLES) continue;

            /* ADA is Persian-first: bypass language identification and always use Persian ASR. */
            const char *language = "fa";

            session = tinyasr_session_new(models, language, NULL, 1, 1,
                                          err, sizeof(err));
            if (!session) {
                fprintf(stderr, "TinyASR live session failed: %s\n", err);
                pending_count = 0;
                voiced_blocks = 0;
                capturing = 0;
                pre_roll_count = 0;
                pre_roll_next = 0;
                continue;
            }

            if (debug) fprintf(stderr, "ADA ASR debug: session created; initial_samples=%zu\n", pending_count);
            int ended = 0;
            for (size_t offset = 0; offset < pending_count; offset += CHUNK_SAMPLES) {
                size_t count = pending_count - offset;
                if (count > CHUNK_SAMPLES) count = CHUNK_SAMPLES;
                if (push_chunk(session, pending + offset, count)) {
                    ended = 1;
                    break;
                }
            }
            pending_count = 0;
            capturing = 0;
            voiced_blocks = 0;
            pre_roll_count = 0;
            pre_roll_next = 0;
            if (ended) finish_turn(&session);
            continue;
        }

        /* TinyASR's EOU event is useful when present, but do not depend on
           its JSON formatting or confidence threshold to end a spoken turn.
           A short trailing-silence endpoint guarantees command dispatch. */
        double energy = 0.0;
        for (size_t i = 0; i < CHUNK_SAMPLES; i++)
            energy += (double)chunk[i] * chunk[i];
        float rms = (float)sqrt(energy / CHUNK_SAMPLES);

        int ended = push_chunk(session, chunk, CHUNK_SAMPLES);
        if (rms < START_RMS) silence_blocks++;
        else silence_blocks = 0;

        /* 10 x 40 ms = 400 ms of trailing silence for quicker turn dispatch. */
        if (debug && (ended || silence_blocks == 1u || silence_blocks == 10u))
            fprintf(stderr, "ADA ASR debug: active rms=%.5f silence_blocks=%u eou=%d\n", rms, silence_blocks, ended);
        if (ended || silence_blocks >= 10) {
            if (debug) fprintf(stderr, "ADA ASR debug: finishing turn (%s)\n", ended ? "eou" : "silence");
            finish_turn(&session);
            silence_blocks = 0;
        }
    }

    finish_turn(&session);
    tinyasr_free(models);
    return 0;
}
