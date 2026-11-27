/* SPDX-License-Identifier: MIT */
/* Every drum key at the extreme velocities, full channel volume and expression, at several output rates.
 * Built with -DMSS_SANITIZE=ON this reports signed overflow in the drum filters. */
#include "mss/mss.h"

#include <stdio.h>
#include <stdlib.h>

static int failures;

#define CHECK(cond)                                                                       \
    do {                                                                                  \
        if (!(cond)) {                                                                    \
            fprintf(stderr, "test_drum_range.c:%d: check failed: %s\n", __LINE__, #cond); \
            ++failures;                                                                   \
        }                                                                                 \
    } while (0)

static _Alignas(8) unsigned char fast_mem[32768];
static _Alignas(8) unsigned char bulk_mem[1 << 16];

static size_t build_smf(unsigned char *smf, int vel)
{
    static const unsigned char hdr[] = {'M', 'T', 'h', 'd', 0, 0, 0, 6, 0, 0, 0, 1, 0x01, 0xE0, 'M', 'T', 'r', 'k', 0, 0, 0, 0};
    size_t n = sizeof hdr, body = n;

    for (size_t i = 0; i < n; ++i) {
        smf[i] = hdr[i];
    }
    smf[n++] = 0; smf[n++] = 0xB9; smf[n++] = 7; smf[n++] = 127;
    smf[n++] = 0; smf[n++] = 0xB9; smf[n++] = 11; smf[n++] = 127;
    for (int key = 35; key <= 81; ++key) {
        smf[n++] = 0; smf[n++] = 0x99; smf[n++] = (unsigned char)key; smf[n++] = (unsigned char)vel;
        smf[n++] = 0x81; smf[n++] = 0x60; /* 224 ticks at 480 ppq, 120 bpm = 0.23 s */
        smf[n++] = 0x89; smf[n++] = (unsigned char)key; smf[n++] = 0;
    }
    smf[n++] = 0; smf[n++] = 0xFF; smf[n++] = 0x2F; smf[n++] = 0;
    smf[body - 4] = 0;
    smf[body - 3] = 0;
    smf[body - 2] = (unsigned char)((n - body) >> 8);
    smf[body - 1] = (unsigned char)(n - body);
    return n;
}

static void run(int rate, int channels, int vel)
{
    unsigned char smf[1024];
    int16_t buf[256 * 2];
    mss_config cfg = {rate, channels, 8};
    mss_synth *s = mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem);
    size_t n = build_smf(smf, vel);
    long frames = 0;
    int peak = 0;

    CHECK(s != NULL);
    if (!s) {
        return;
    }
    CHECK(mss_load_midi(s, smf, n) == MSS_OK);
    mss_start(s, 1);
    while (!mss_finished(s) && frames < 20L * rate) {
        mss_render(s, buf, 256);
        for (int i = 0; i < 256 * channels; ++i) {
            if (abs(buf[i]) > peak) {
                peak = abs(buf[i]);
            }
        }
        frames += 256;
    }
    CHECK(mss_finished(s));
    CHECK(vel < 64 || peak > 0); /* velocity 1 may be inaudible */
}

int main(void)
{
    static const int rates[] = {8000, 22050, 32000, 48000};

    for (size_t r = 0; r < sizeof rates / sizeof rates[0]; ++r) {
        run(rates[r], 1, 1);
        run(rates[r], 1, 127);
    }
    run(48000, 2, 127);
    return failures ? 1 : 0;
}
