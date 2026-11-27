/* SPDX-License-Identifier: MIT */
#include "mss/mss.h"

#include <stdio.h>
#include <stdlib.h>

static int failures;

#define CHECK(cond)                                                          \
    do {                                                                     \
        if (!(cond)) {                                                       \
            fprintf(stderr, "test_limiter.c:%d: check failed: %s\n", __LINE__, #cond); \
            ++failures;                                                      \
        }                                                                    \
    } while (0)

#define RATE 22050

static _Alignas(8) unsigned char fast_mem[16384];
static _Alignas(8) unsigned char bulk_mem[1 << 16];

static int peak_of(const int16_t *p, size_t n, size_t from)
{
    int peak = 0;

    for (size_t i = from; i < n; ++i) {
        if (abs(p[i]) > peak) {
            peak = abs(p[i]);
        }
    }
    return peak;
}

int main(void)
{
    /* format 0 SMF: a 16-note chord of C major spread over keys, held for 1 s, then one soft note */
    unsigned char smf[512];
    size_t n = 0;
    static int16_t pcm[RATE * 3];
    mss_config cfg = {RATE, 1, 16};
    mss_synth *s = mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem);
    size_t body;

    const unsigned char hdr[] = {'M', 'T', 'h', 'd', 0, 0, 0, 6, 0, 0, 0, 1, 0, 96, 'M', 'T', 'r', 'k', 0, 0, 0, 0};
    for (n = 0; n < sizeof hdr; ++n) {
        smf[n] = hdr[n];
    }
    body = n;
    for (int i = 0; i < 16; ++i) {
        smf[n++] = 0; smf[n++] = 0x90; smf[n++] = (unsigned char)(48 + (i % 4) * 4 + (i / 4) * 12); smf[n++] = 127;
    }
    for (int i = 0; i < 16; ++i) {
        if (i == 0) {
            smf[n++] = 0x83; smf[n++] = 0x00; /* 384 ticks at 96 ppq, 120 bpm = 2 s */
        } else {
            smf[n++] = 0;
        }
        smf[n++] = 0x80; smf[n++] = (unsigned char)(48 + (i % 4) * 4 + (i / 4) * 12); smf[n++] = 0;
    }
    smf[n++] = 0; smf[n++] = 0xFF; smf[n++] = 0x2F; smf[n++] = 0;
    smf[body - 1] = (unsigned char)(n - body);

    CHECK(s != NULL);
    {
        int r = mss_load_midi(s, smf, n);
        CHECK(r == MSS_OK);
    }
    mss_start(s, 1);
    mss_render(s, pcm, RATE / 2);
    CHECK(peak_of(pcm, RATE / 2, 0) < 32767); /* limited, not clipped */
    CHECK(peak_of(pcm, RATE / 2, 0) > 4000);

    if (failures) {
        fprintf(stderr, "%d check(s) failed\n", failures);
        return 1;
    }
    puts("test_limiter: ok");
    return 0;
}
