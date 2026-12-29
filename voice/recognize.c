#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include "tinyasr.h"

int main(int argc, char **argv) {
    if (argc != 4) {
        fprintf(stderr, "usage: ada-recognize MODEL.tzf silero_vad.onnx audio.f32\n");
        return 2;
    }
    char err[512] = {0};
    tinyasr_models *models = tinyasr_load_file(argv[1], argv[2], err, sizeof err);
    if (!models) { fprintf(stderr, "TinyASR load failed: %s\n", err); return 3; }
    tinyasr_file *file = tinyasr_file_new(models, "fa", 1, err, sizeof err);
    if (!file) {
        fprintf(stderr, "TinyASR session failed: %s\n", err);
        tinyasr_free(models); return 4;
    }
    FILE *audio = fopen(argv[3], "rb");
    if (!audio) {
        perror("audio"); tinyasr_file_free(file); tinyasr_free(models); return 5;
    }
    float pcm[16000];
    size_t n;
    while ((n = fread(pcm, sizeof(float), 16000, audio)) > 0) {
        tinyasr_file_push(file, pcm, n);
        const char *part;
        while ((part = tinyasr_file_next(file)) != NULL) puts(part);
    }
    fclose(audio);
    tinyasr_file_finish(file);
    const char *part;
    while ((part = tinyasr_file_next(file)) != NULL) puts(part);
    tinyasr_file_free(file);
    tinyasr_free(models);
    return 0;
}
