/* SPDX-License-Identifier: MIT */
#include "mss/mss.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int failures;

#define CHECK(cond)                                                       \
    do {                                                                  \
        if (!(cond)) {                                                    \
            fprintf(stderr, "test_voice.c:%d: %s\n", __LINE__, #cond);    \
            ++failures;                                                   \
        }                                                                 \
    } while (0)

static _Alignas(8) unsigned char fast_mem[8192];
static _Alignas(8) unsigned char bulk_mem[16384];
static const mss_config cfg = {22050, 1, 16};

static mss_patch sample_patch(int n_ops, int alg)
{
    mss_patch p;

    memset(&p, 0, sizeof p);
    p.n_ops = (uint8_t)n_ops;
    p.alg = (uint8_t)alg;
    p.fb = 3;
    p.fb2 = 2;
    p.lfo = 2;
    p.trim = -12;
    for (int i = 0; i < n_ops; ++i) {
        p.op[i] = (mss_op){.multi = (uint8_t)(i + 1), .tl = (uint8_t)(10 + i), .ar = 15, .dr = 4, .sr = 2,
                           .rr = 7, .sl = 3, .ksl = 1, .ksr = 1, .wave = (uint8_t)(i * 5), .dt = 2,
                           .vib = 1, .am = (uint8_t)(1 + i % 3)};
    }
    return p;
}

static void test_roundtrip(void)
{
    for (int n = 2; n <= 4; n += 2) {
        mss_patch a = sample_patch(n, 1), b;
        uint8_t buf[MSS_PATCH_BYTES_MAX];
        int len = mss_patch_encode(&a, buf, sizeof buf);

        CHECK(len == 4 + 6 * n);
        CHECK(mss_patch_decode(buf, (size_t)len, &b) == len);
        CHECK(b.n_ops == a.n_ops && b.alg == a.alg && b.fb == a.fb && b.fb2 == a.fb2 && b.lfo == a.lfo && b.trim == a.trim);
        for (int i = 0; i < n; ++i) {
            CHECK(memcmp(&a.op[i], &b.op[i], sizeof a.op[i]) == 0);
        }
        CHECK(mss_patch_encode(&a, buf, (size_t)len - 1) < 0);
        CHECK(mss_patch_decode(buf, (size_t)len - 1, &b) < 0);
    }
}

static void test_invalid(void)
{
    mss_patch a = sample_patch(2, 1);
    uint8_t buf[MSS_PATCH_BYTES_MAX];

    a.alg = 2;
    CHECK(mss_patch_encode(&a, buf, sizeof buf) < 0);
    a = sample_patch(4, 6);
    CHECK(mss_patch_encode(&a, buf, sizeof buf) < 0);
    a = sample_patch(3, 0);
    CHECK(mss_patch_encode(&a, buf, sizeof buf) < 0);
    a = sample_patch(2, 0);
    a.op[0].tl = 64;
    CHECK(mss_patch_encode(&a, buf, sizeof buf) < 0);
}

static size_t bank_entry(uint8_t *out, int bank, int prog, const mss_patch *p)
{
    out[0] = (uint8_t)bank;
    out[1] = (uint8_t)prog;
    return 2 + (size_t)mss_patch_encode(p, out + 2, MSS_PATCH_BYTES_MAX);
}

static int isqrt_d(double v)
{
    int r = 0;

    while ((double)(r + 1) * (r + 1) <= v) {
        ++r;
    }
    return r;
}

static int rms_of(mss_synth *s, int frames)
{
    static int16_t buf[4096];
    double acc = 0;
    size_t n = mss_render(s, buf, (size_t)frames);

    for (size_t i = 0; i < n; ++i) {
        acc += (double)buf[i] * buf[i];
    }
    return n ? (int)isqrt_d(acc / (double)n) : 0;
}

static mss_synth *make(void)
{
    return mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem);
}

static void test_bank(void)
{
    uint8_t bank[256] = {'M', 'S', 'V', 'B', 1, 0, 2, 0, 0, 0};
    mss_patch p = sample_patch(2, 1);
    size_t n = 8;
    mss_synth *s = make();

    n += bank_entry(bank + n, 0, 5, &p);
    n += bank_entry(bank + n, 1, 6, &p);
    CHECK(mss_load_voices(s, bank, n) == MSS_OK);
    CHECK(mss_load_voices(s, bank, n - 1) != MSS_OK);
    bank[4] = 9;
    CHECK(mss_load_voices(s, bank, n) != MSS_OK);
    bank[4] = 1;
    bank[0] = 'X';
    CHECK(mss_load_voices(s, bank, n) != MSS_OK);
    CHECK(mss_load_voices(s, bank, 4) != MSS_OK);
}

static void test_algorithms(void)
{
    for (int n = 2; n <= 4; n += 2) {
        for (int alg = 0; alg < (n == 2 ? 2 : 6); ++alg) {
            mss_synth *s = make();
            mss_patch p = sample_patch(n, alg);

            for (int i = 0; i < n; ++i) {
                p.op[i].wave = 0;
                p.op[i].tl = 8;
            }
            CHECK(mss_set_patch(s, 0, 80, &p, sizeof p) == MSS_OK);
            CHECK(mss_play_tone(s, 69, 300, 100) == MSS_OK);
            CHECK(rms_of(s, 2048) > 100);
        }
    }
}

static void test_silent_wave(void)
{
    mss_synth *s = make();
    mss_patch p = sample_patch(2, 1);

    for (int i = 0; i < 2; ++i) {
        p.op[i].wave = 23;
    }
    CHECK(mss_set_patch(s, 0, 80, &p, sizeof p) == MSS_OK);
    CHECK(mss_play_tone(s, 69, 300, 100) == MSS_OK);
    CHECK(rms_of(s, 2048) == 0);
}

static void test_tl_monotonic(void)
{
    int prev = 1 << 30;

    for (int tl = 0; tl < 64; tl += 8) {
        mss_synth *s = make();
        mss_patch p = sample_patch(2, 1);

        p.op[0] = (mss_op){.multi = 1, .tl = (uint8_t)tl, .ar = 15, .sl = 15, .rr = 8};
        p.op[1] = (mss_op){.multi = 1, .tl = 63, .ar = 15, .sl = 15, .rr = 8, .wave = 23};
        p.trim = 0;
        CHECK(mss_set_patch(s, 0, 80, &p, sizeof p) == MSS_OK);
        CHECK(mss_play_tone(s, 69, 300, 100) == MSS_OK);
        int r = rms_of(s, 1024);
        CHECK(r < prev);
        prev = r;
    }
}

static void test_am(void)
{
    int level[5];

    for (int am = 0; am < 5; ++am) {
        mss_synth *s = make();
        mss_patch p = sample_patch(2, 1);

        p.lfo = 1;
        p.trim = 0;
        p.op[0] = (mss_op){.multi = 1, .ar = 15, .sl = 15, .rr = 8, .am = (uint8_t)am};
        p.op[1] = (mss_op){.multi = 1, .tl = 63, .ar = 15, .sl = 15, .rr = 8, .wave = 23};
        CHECK(mss_set_patch(s, 0, 80, &p, sizeof p) == MSS_OK);
        CHECK(mss_play_tone(s, 69, 1500, 100) == MSS_OK);
        level[am] = 0;
        for (int k = 0; k < 11; ++k) { /* 11 x 2000 frames: two periods of the 2 Hz LFO at 22050 Hz */
            int r = rms_of(s, 2000);

            level[am] += r * r / 11;
        }
        level[am] = (int)sqrt(level[am]);
    }
    /* over whole LFO periods the RMS follows the profile's AM triangle: sqrt of the mean of the squared gain */
    for (int am = 1; am < 5; ++am) {
        const uint16_t *g = mss_default_profile()->am_gain[am];
        double sum = 0;

        for (int i = 0; i < 64; ++i) {
            double x = g[i > 32 ? 64 - i : i] / 32768.0;

            sum += x * x;
        }
        CHECK(level[am] < level[0] * sqrt(sum / 64) * 1.06 && level[am] > level[0] * sqrt(sum / 64) * 0.94);
    }
    CHECK(level[3] < level[2] && level[4] < level[3]);
}

int main(void)
{
    test_roundtrip();
    test_invalid();
    test_bank();
    test_algorithms();
    test_silent_wave();
    test_tl_monotonic();
    test_am();
    if (failures) {
        fprintf(stderr, "%d failures\n", failures);
        return 1;
    }
    puts("test_voice: ok");
    return 0;
}
