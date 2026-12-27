/* SPDX-License-Identifier: MIT */
/* The velocity and master-volume laws of the two file classes: the MTR chunk 5 class (the "old" class) and the others.
 * Each case renders one note or hit of a Mobile Standard file and compares peaks; the expected ratios come from the laws
 * (FM: the velocity gain of the profile in the new class and its square root in the old; drums: linear and saturating in
 * the old class; the master volume scales both by (master / 100)^2). */
#include "mss/mss.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int failures;

#define CHECK(cond)                                                                      \
    do {                                                                                 \
        if (!(cond)) {                                                                   \
            fprintf(stderr, "test_old_class.c:%d: check failed: %s\n", __LINE__, #cond); \
            ++failures;                                                                  \
        }                                                                                \
    } while (0)

#define NEAR(a, b, tol) (fabs((double)(a) / (double)(b) - 1.0) < (tol))

static _Alignas(8) unsigned char fast_mem[32768];
static _Alignas(8) unsigned char bulk_mem[1 << 17];

typedef struct {
    unsigned char d[512];
    size_t n;
} buf;

static void put8(buf *b, int v) { b->d[b->n++] = (unsigned char)v; }
static void put32(buf *b, unsigned v) { put8(b, v >> 24); put8(b, v >> 16); put8(b, v >> 8); put8(b, v); }
static void patch32(buf *b, size_t at, unsigned v)
{
    b->d[at] = (unsigned char)(v >> 24); b->d[at + 1] = (unsigned char)(v >> 16);
    b->d[at + 2] = (unsigned char)(v >> 8); b->d[at + 3] = (unsigned char)v;
}

static unsigned crc16(const unsigned char *p, size_t n)
{
    unsigned r = 0xFFFFu;

    while (n--) {
        r ^= (unsigned)(*p++ << 8);
        for (int i = 0; i < 8; ++i) {
            r = (r & 0x8000u) ? ((r << 1) ^ 0x1021u) & 0xFFFFu : (r << 1) & 0xFFFFu;
        }
    }
    return ~r & 0xFFFFu;
}

/* One hit on channel 9 (a drum key) or channel 0 (an FM note), master volume Exclusive `master` (0: none),
 * in a file of track number `track` (5: the old class). */
static size_t build(buf *b, int track, int master, int ch, int key, int vel)
{
    size_t track_at, q;

    b->n = 0;
    memcpy(b->d + b->n, "MMMD", 4); b->n += 4;
    put32(b, 0);
    memcpy(b->d + b->n, "CNTI", 4); b->n += 4;
    put32(b, 5);
    put8(b, 0); put8(b, track == 5 ? 0x33 : 0x34); put8(b, 0); put8(b, 0); put8(b, 0);
    memcpy(b->d + b->n, "MTR", 3); b->n += 3;
    put8(b, track);
    track_at = b->n;
    put32(b, 0);
    put8(b, 2); put8(b, 0); put8(b, 0); put8(b, 0);
    memset(b->d + b->n, 0, 16); b->n += 16;
    memcpy(b->d + b->n, "Mtsq", 4); b->n += 4;
    q = b->n;
    put32(b, 0);
    if (master != 0) {
        put8(b, 0); put8(b, 0xF0); put8(b, 7); put8(b, 0x43); put8(b, 0x79); put8(b, track == 5 ? 6 : 7);
        put8(b, 0x7F); put8(b, 0); put8(b, master); put8(b, 0xF7);
    }
    put8(b, 0); put8(b, 0x90 | ch); put8(b, key); put8(b, vel); put8(b, 0x83); put8(b, 0x48); /* 456 ticks */
    put8(b, 0x84); put8(b, 0x40); put8(b, 0xFF); put8(b, 0x2F); put8(b, 0);
    patch32(b, q, (unsigned)(b->n - q - 4));
    patch32(b, track_at, (unsigned)(b->n - track_at - 4));
    put8(b, 0); put8(b, 0);
    patch32(b, 4, (unsigned)(b->n - 8));
    {
        unsigned c = crc16(b->d, b->n - 2);

        b->d[b->n - 2] = (unsigned char)(c >> 8);
        b->d[b->n - 1] = (unsigned char)c;
    }
    return b->n;
}

static mss_profile prof;
static int laws = 1; /* the old class plays by the laws of its own (profile old_master) */

static int pm_scale = 256;

static double last_energy;

static int peak_of(int track, int master, int ch, int key, int vel)
{
    buf b;
    int16_t out[256];
    mss_config cfg = {22050, 1, 16};
    mss_synth *s = mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem);
    int peak = 0;

    last_energy = 0;
    build(&b, track, master, ch, key, vel);
    prof = *mss_default_profile();
    prof.pm_scale_q8 = (uint16_t)pm_scale;
    if (laws) {
        prof.old_master = 46;
    }
    if (!s || mss_set_profile(s, &prof) != MSS_OK || mss_load_smaf(s, b.d, b.n) != MSS_OK) {
        fprintf(stderr, "test_old_class.c: load failed (track %d)\n", track);
        ++failures;
        return 0;
    }
    mss_start(s, 1);
    for (int i = 0; i < 40; ++i) {
        size_t n = mss_render(s, out, 256);

        for (size_t k = 0; k < n; ++k) {
            int a = abs(out[k]);

            peak = a > peak ? a : peak;
            last_energy += (double)out[k] * out[k];
        }
    }
    return peak;
}

int main(void)
{
    /* the master volume: (master / 100)^2, for FM and for drums, in both classes */
    for (int track = 5; track <= 6; ++track) {
        int fm100 = peak_of(track, 100, 0, 60, 100), fm50 = peak_of(track, 50, 0, 60, 100);
        int dr100 = peak_of(track, 100, 9, 38, 20), dr50 = peak_of(track, 50, 9, 38, 20);

        CHECK(fm100 > 100 && dr100 > 100);
        CHECK(NEAR(fm100, 4.0 * fm50, 0.06));
        CHECK(NEAR(dr100, 4.0 * dr50, 0.06));
    }
    /* the velocity gain of an FM note: a square (the profile's curve) in the new class, linear in the old class */
    {
        int new100 = peak_of(6, 100, 0, 60, 100), new50 = peak_of(6, 100, 0, 60, 50);
        int old100 = peak_of(5, 100, 0, 60, 100), old50 = peak_of(5, 100, 0, 60, 50);

        CHECK(NEAR(new100, 4.0 * new50, 0.12));
        CHECK(NEAR(old100, 2.0 * old50, 0.08));
    }
    /* drums in the old class: linear in the velocity below the saturation, flat above it */
    {
        int v10 = peak_of(5, 100, 9, 38, 10), v20 = peak_of(5, 100, 9, 38, 20), v70 = peak_of(5, 100, 9, 38, 70),
            v127 = peak_of(5, 100, 9, 38, 127);

        CHECK(NEAR(v20, 2.0 * v10, 0.08));
        /* The two velocities can select different samples. Divide out each
         * sample's peak using the new-class render and its known gain. */
        const uint16_t *gain = mss_default_profile()->drum_vel_gain;
        int new70 = peak_of(6, 100, 9, 38, 70), new127 = peak_of(6, 100, 9, 38, 127);

        CHECK(new70 > 0 && new127 > 0);
        CHECK(NEAR((double)v70 * gain[70] / new70, (double)v127 * gain[127] / new127, 0.02));
        /* the other class keeps the profile's curve: a harder hit is louder to the end */
        CHECK(NEAR(new127, peak_of(6, 100, 9, 38, 100) * (double)gain[127] / gain[100], 0.02));
    }
    /* without old_master in the profile, the old class is played like the others: v^2, the master Exclusive 07 */
    laws = 0;
    {
        int a = peak_of(5, 100, 0, 60, 100), b = peak_of(5, 100, 0, 60, 50);

        CHECK(NEAR(a, 4.0 * b, 0.12));
        CHECK(NEAR(peak_of(5, 0, 0, 60, 100), a, 0.02));
    }
    laws = 1;
    /* before the Exclusive, the old class plays at a master of 46 (0.21 of 100) */
    CHECK(NEAR(peak_of(5, 0, 0, 60, 100), 0.2116 * peak_of(5, 100, 0, 60, 100), 0.08));
    CHECK(NEAR(peak_of(6, 0, 0, 60, 100), peak_of(6, 100, 0, 60, 100), 0.02));
    /* the modulation depth: a scale of 256 leaves the tone as it is, a larger one changes it */
    {
        double base, deep;

        (void)peak_of(6, 0, 0, 60, 100);
        base = last_energy;
        pm_scale = 512;
        (void)peak_of(6, 0, 0, 60, 100);
        deep = last_energy;
        pm_scale = 256;
        CHECK(fabs(deep / base - 1.0) > 0.01);
    }
    if (failures) {
        fprintf(stderr, "%d failures\n", failures);
        return 1;
    }
    puts("ok");
    return 0;
}
