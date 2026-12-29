#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <math.h>

#include "tinyasr.h"
#include "tinylid.h"

#define CHUNK_SAMPLES 640u       /* 40 ms at 16 kHz, TinyASR live frame */
#define PREROLL_FRAMES 5u        /* 200 ms to preserve the start of a word */
#define LID_SAMPLES 32000u       /* 2 seconds for language identification */
#define START_RMS 0.0040f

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
    if (argc != 4) {
        fprintf(stderr, "Usage: ada-recognize-live MODEL.tzf VAD.onnx LID.bin < audio.f32\n");
        return 2;
    }

    char err[512] = {0};
    tinyasr_models *models = tinyasr_load_file(argv[1], argv[2], err, sizeof(err));
    if (!models) {
        fprintf(stderr, "TinyASR loading failed: %s\n", err);
        return 3;
    }

    size_t lid_size = 0;
    FILE *lf = fopen(argv[3], "rb");
    if (!lf || fseek(lf, 0, SEEK_END) != 0) {
        fprintf(stderr, "TinyLID model could not be opened.\n");
        if (lf) fclose(lf);
        tinyasr_free(models);
        return 3;
    }
    long lid_len = ftell(lf);
    if (lid_len <= 0 || fseek(lf, 0, SEEK_SET) != 0) {
        fprintf(stderr, "TinyLID model is empty or unreadable.\n");
        fclose(lf);
        tinyasr_free(models);
        return 3;
    }
    uint8_t *lid_data = malloc((size_t)lid_len);
    if (!lid_data || fread(lid_data, 1, (size_t)lid_len, lf) != (size_t)lid_len) {
        fprintf(stderr, "TinyLID model could not be read.\n");
        free(lid_data);
        fclose(lf);
        tinyasr_free(models);
        return 3;
    }
    fclose(lf);
    lid_size = (size_t)lid_len;

    TinylidModel *lid = tinylid_load(lid_data, lid_size);
    free(lid_data);
    if (!lid) {
        fprintf(stderr, "TinyLID model loading failed.\n");
        tinyasr_free(models);
        return 4;
    }

    FILE *vf = fopen(argv[2], "rb");
    if (!vf || fseek(vf, 0, SEEK_END) != 0) {
        fprintf(stderr, "VAD model could not be opened.\n");
        if (vf) fclose(vf);
        tinylid_free(lid);
        tinyasr_free(models);
        return 3;
    }
    long vad_len = ftell(vf);
    if (vad_len <= 0 || fseek(vf, 0, SEEK_SET) != 0) {
        fprintf(stderr, "VAD model is empty or unreadable.\n");
        fclose(vf);
        tinylid_free(lid);
        tinyasr_free(models);
        return 3;
    }
    uint8_t *vad_data = malloc((size_t)vad_len);
    if (!vad_data || fread(vad_data, 1, (size_t)vad_len, vf) != (size_t)vad_len) {
        fprintf(stderr, "VAD model could not be read.\n");
        free(vad_data);
        fclose(vf);
        tinylid_free(lid);
        tinyasr_free(models);
        return 3;
    }
    fclose(vf);
    if (tinylid_set_vad(lid, vad_data, (size_t)vad_len) != 0) {
        fprintf(stderr, "TinyLID VAD setup failed.\n");
        free(vad_data);
        tinylid_free(lid);
        tinyasr_free(models);
        return 4;
    }
    free(vad_data);

    float pending[LID_SAMPLES];
    float chunk[CHUNK_SAMPLES];
    float pre_roll[PREROLL_FRAMES][CHUNK_SAMPLES];
    size_t pre_roll_count = 0;
    size_t pre_roll_next = 0;
    size_t pending_count = 0;
    unsigned int voiced_blocks = 0;
    int capturing = 0;
    unsigned int silence_blocks = 0;
    tinyasr_session *session = NULL;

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

            int started_now = 0;
            if (!capturing) {
                if (rms >= START_RMS) voiced_blocks++;
                else voiced_blocks = 0;
                if (voiced_blocks < 2) continue;
                capturing = 1;
                started_now = 1;
                pending_count = 0;
                size_t oldest = (pre_roll_next + PREROLL_FRAMES - pre_roll_count) % PREROLL_FRAMES;
                for (size_t i = 0; i < pre_roll_count; i++) {
                    size_t slot = (oldest + i) % PREROLL_FRAMES;
                    memcpy(pending + pending_count, pre_roll[slot], sizeof(chunk));
                    pending_count += CHUNK_SAMPLES;
                }
            }

            if (!started_now && pending_count + CHUNK_SAMPLES <= LID_SAMPLES) {
                memcpy(pending + pending_count, chunk, sizeof(chunk));
                pending_count += CHUNK_SAMPLES;
            }

            if (pending_count < LID_SAMPLES) continue;

            char language[32] = {0};
            float confidence = 0.0f;
            int detected = tinylid_detect(lid, pending, pending_count,
                                          "fa,en", language, sizeof(language),
                                          &confidence);
            if (detected != 1 || !language[0]) {
                pending_count = 0;
                voiced_blocks = 0;
                capturing = 0;
                pre_roll_count = 0;
                pre_roll_next = 0;
                continue;
            }

            float min_confidence = 0.50f;
            const char *threshold_env = getenv("ADA_LID_MIN_CONFIDENCE");
            if (threshold_env && *threshold_env) {
                char *end = NULL;
                float parsed = strtof(threshold_env, &end);
                if (end != threshold_env && *end == '\0' &&
                    isfinite(parsed) && parsed >= 0.0f && parsed <= 1.0f) {
                    min_confidence = parsed;
                }
            }
            fprintf(stderr, "TinyLID: %s (%.3f, minimum %.2f)\n",
                    language, confidence, min_confidence);
            if (confidence < min_confidence) {
                /* Do not discard a real utterance just because language
                   identification is uncertain. ADA is Persian-first; use
                   a configurable fallback language and let TinyASR/VAD
                   decide whether the audio contains recognizable speech. */
                const char *fallback = getenv("ADA_LOW_CONFIDENCE_LANGUAGE");
                if (!fallback || !*fallback) fallback = "fa";
                fprintf(stderr,
                        "TinyLID: confidence low; using fallback language %s.\n",
                        fallback);
                if (strcmp(fallback, "fa") == 0 || strcmp(fallback, "en") == 0) {
                    snprintf(language, sizeof(language), "%s", fallback);
                }
            }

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

        /* 15 x 40 ms = 600 ms of trailing silence. */
        if (ended || silence_blocks >= 15) {
            finish_turn(&session);
            silence_blocks = 0;
        }
    }

    finish_turn(&session);
    tinylid_free(lid);
    tinyasr_free(models);
    return 0;
}
