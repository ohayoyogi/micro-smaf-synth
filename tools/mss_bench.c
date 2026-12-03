/* SPDX-License-Identifier: MIT */
/* Host timing of the render path: renders a Standard MIDI File or a SMAF file repeatedly and reports the cost. */
#define _POSIX_C_SOURCE 200809L
#include "mss/mss.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static double now_s(void)
{
    struct timespec t;

    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + (double)t.tv_nsec * 1e-9;
}

int main(int argc, char **argv)
{
    mss_config cfg = {22050, 1, 16};
    uint8_t *data;
    long n;
    FILE *f;
    size_t fast_n, bulk_n;
    void *fast, *bulk;
    mss_synth *s;
    static int16_t buf[256];
    int reps = 20;
    double best = 1e9, load_worst = 0;
    uint64_t frames = 0;

    if (argc < 2) {
        fprintf(stderr, "usage: %s in.mid|in.mmf [reps]\n", argv[0]);
        return 2;
    }
    if (argc > 2) {
        reps = atoi(argv[2]);
    }
    f = fopen(argv[1], "rb");
    if (!f) {
        perror(argv[1]);
        return 1;
    }
    fseek(f, 0, SEEK_END);
    n = ftell(f);
    fseek(f, 0, SEEK_SET);
    data = malloc((size_t)n);
    if (!data || fread(data, 1, (size_t)n, f) != (size_t)n) {
        return 1;
    }
    fclose(f);
    mss_memory_needed(&cfg, &fast_n, &bulk_n);
    bulk_n = (bulk_n + (4u << 20) + 7u) & ~(size_t)7u;
    fast_n = (fast_n + 7u) & ~(size_t)7u;
    fast = aligned_alloc(8, fast_n);
    bulk = aligned_alloc(8, bulk_n);
    s = mss_create(&cfg, fast, fast_n, bulk, bulk_n);
    if (!s || (n >= 4 && !memcmp(data, "MMMD", 4) ? mss_load_smaf(s, data, (size_t)n)
                                                  : mss_load_midi(s, data, (size_t)n)) != MSS_OK) {
        fprintf(stderr, "load failed\n");
        free(data);
        free(fast);
        free(bulk);
        return 1;
    }
    for (int r = 0; r < reps; ++r) {
        double t0, t1, blk_worst = 0;
        uint64_t fr = 0;

        mss_rewind(s);
        mss_start(s, 1);
        t0 = now_s();
        do {
            double b0 = now_s(), b1;

            mss_render(s, buf, 256);
            b1 = now_s();
            if (b1 - b0 > blk_worst) {
                blk_worst = b1 - b0;
            }
            fr += 256;
        } while (!mss_finished(s));
        t1 = now_s();
        if (t1 - t0 < best) {
            best = t1 - t0;
            frames = fr;
            load_worst = blk_worst;
        }
    }
    printf("%s: %.1f ns/frame, %.2f%% of real time at %d Hz, worst 256-frame block %.2f%%\n", argv[1],
           best * 1e9 / (double)frames, 100.0 * best * cfg.rate_hz / (double)frames, cfg.rate_hz,
           100.0 * load_worst * cfg.rate_hz / 256.0);
    free(data);
    free(fast);
    free(bulk);
    return 0;
}
