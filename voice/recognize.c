#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <math.h>

#include "tinyasr.h"
#include "tinylid.h"

static uint8_t *read_file(const char *path, size_t *length) {
    FILE *f = fopen(path, "rb");
    if (!f) {
        perror(path);
        return NULL;
    }

    if (fseek(f, 0, SEEK_END) != 0) {
        fclose(f);
        return NULL;
    }

    long size = ftell(f);
    if (size <= 0 || fseek(f, 0, SEEK_SET) != 0) {
        fclose(f);
        return NULL;
    }

    uint8_t *data = malloc((size_t)size);
    if (!data) {
        fclose(f);
        return NULL;
    }

    if (fread(data, 1, (size_t)size, f) != (size_t)size) {
        free(data);
        fclose(f);
        return NULL;
    }

    fclose(f);
    *length = (size_t)size;
    return data;
}

static int has_language(const tinyasr_models *models, const char *wanted) {
    for (uint32_t i = 0; i < tinyasr_lang_count(models); i++) {
        const char *lang = tinyasr_lang(models, i);
        if (lang && strcmp(lang, wanted) == 0)
            return 1;
    }
    return 0;
}

int main(int argc, char **argv) {
    if (argc != 5) {
        fprintf(stderr,
            "Usage: ada-recognize MODEL.tzf VAD.onnx LID.bin AUDIO.f32\n");
        return 2;
    }

    const char *asr_path = argv[1];
    const char *vad_path = argv[2];
    const char *lid_path = argv[3];
    const char *audio_path = argv[4];

    char err[512] = {0};

    size_t lid_size = 0;
    uint8_t *lid_data = read_file(lid_path, &lid_size);
    if (!lid_data) {
        fprintf(stderr, "TinyLID model could not be read.\n");
        return 3;
    }

    size_t vad_size = 0;
    uint8_t *vad_data = read_file(vad_path, &vad_size);
    if (!vad_data) {
        fprintf(stderr, "VAD model could not be read.\n");
        free(lid_data);
        return 3;
    }

    size_t audio_size = 0;
    uint8_t *audio_data = read_file(audio_path, &audio_size);
    if (!audio_data || audio_size % sizeof(float) != 0) {
        fprintf(stderr, "Invalid Float32 audio file.\n");
        free(audio_data);
        free(vad_data);
        free(lid_data);
        return 3;
    }

    float *pcm = (float *)audio_data;
    size_t samples = audio_size / sizeof(float);

    if (samples == 0) {
        free(audio_data);
        free(vad_data);
        free(lid_data);
        return 0;
    }

    TinylidModel *lid = tinylid_load(lid_data, lid_size);
    free(lid_data);

    if (!lid) {
        fprintf(stderr, "TinyLID model loading failed.\n");
        free(audio_data);
        free(vad_data);
        return 4;
    }

    if (tinylid_set_vad(lid, vad_data, vad_size) != 0) {
        fprintf(stderr, "TinyLID VAD setup failed.\n");
        tinylid_free(lid);
        free(audio_data);
        free(vad_data);
        return 4;
    }

    tinyasr_models *models =
        tinyasr_load_file(asr_path, vad_path, err, sizeof(err));

    if (!models) {
        fprintf(stderr, "TinyASR loading failed: %s\n", err);
        tinylid_free(lid);
        free(audio_data);
        free(vad_data);
        return 4;
    }

    if (!has_language(models, "fa") || !has_language(models, "en")) {
        fprintf(stderr, "ASR model must contain both fa and en.\n");
        tinyasr_free(models);
        tinylid_free(lid);
        free(audio_data);
        free(vad_data);
        return 4;
    }

    char language[32] = {0};
    float confidence = 0.0f;

    int detected = tinylid_detect(
        lid, pcm, samples, "fa,en",
        language, sizeof(language), &confidence
    );

    if (detected == 0) {
        fprintf(stderr, "TinyLID: no speech detected.\n");
        tinyasr_free(models);
        tinylid_free(lid);
        free(audio_data);
        free(vad_data);
        return 0;
    }

    if (detected < 0) {
        fprintf(stderr, "TinyLID detection failed.\n");
        tinyasr_free(models);
        tinylid_free(lid);
        free(audio_data);
        free(vad_data);
        return 5;
    }

    float threshold = 0.50f;
    const char *threshold_env = getenv("ADA_LID_MIN_CONFIDENCE");

    if (threshold_env && *threshold_env) {
        char *end = NULL;
        float parsed = strtof(threshold_env, &end);
        if (end != threshold_env && *end == '\0' &&
            isfinite(parsed) && parsed >= 0.0f && parsed <= 1.0f) {
            threshold = parsed;
        } else {
            fprintf(stderr, "Invalid ADA_LID_MIN_CONFIDENCE; using 0.50.\n");
        }
    }

    fprintf(stderr, "TinyLID: language=%s confidence=%.3f\n",
            language, confidence);

    if (confidence < threshold) {
        fprintf(stderr, "TinyLID: confidence below threshold %.3f.\n",
                threshold);
        tinyasr_free(models);
        tinylid_free(lid);
        free(audio_data);
        free(vad_data);
        return 0;
    }

    tinyasr_file *file =
        tinyasr_file_new(models, language, 1, err, sizeof(err));

    if (!file) {
        fprintf(stderr, "TinyASR session failed: %s\n", err);
        tinyasr_free(models);
        tinylid_free(lid);
        free(audio_data);
        free(vad_data);
        return 6;
    }

    for (size_t offset = 0; offset < samples; offset += 16000) {
        size_t count = samples - offset;
        if (count > 16000)
            count = 16000;

        tinyasr_file_push(file, pcm + offset, count);

        const char *part;
        while ((part = tinyasr_file_next(file)) != NULL)
            puts(part);
    }

    tinyasr_file_finish(file);

    const char *part;
    while ((part = tinyasr_file_next(file)) != NULL)
        puts(part);

    tinyasr_file_free(file);
    tinyasr_free(models);
    tinylid_free(lid);
    free(audio_data);
    free(vad_data);

    return 0;
}
