/* SPDX-License-Identifier: MIT */
/* Bare-metal harness for tools/emu/run.py: plays each embedded clip (and, with -DSTRESS, a
 * synthetic worst case) and tells the emulator where each phase starts and ends. */
#include "mss/mss.h"
#include "songs.h"

#include <stddef.h>
#include <stdint.h>

#ifndef RATE
#define RATE 22050
#endif
#define CHUNK 256
#ifndef CHANNELS
#define CHANNELS 1
#endif

enum { M_LOAD0 = 1, M_LOAD1, M_CALL0, M_CALL1, M_SONG_END, M_SONG_BEGIN };

void bench_mark(int id, int arg) __attribute__((noinline, noclone));
void bench_mark(int id, int arg)
{
    (void)id;
    (void)arg;
    __asm__ volatile("" ::: "memory");
}
void bench_done(void) __attribute__((noinline, noclone));
void bench_done(void)
{
    for (;;) {
        __asm__ volatile("");
    }
}

/* the driver writes these before it starts the run */
volatile uint32_t cfg_voices = 16;
volatile uint32_t cfg_max_frames = 0xFFFFFFFFu;
volatile uint32_t cfg_stress_only = 0;

static uint8_t fast_mem[16384] __attribute__((aligned(8)));
static uint8_t bulk_mem[192 * 1024] __attribute__((aligned(8)));
static int16_t pcm[CHUNK * CHANNELS];

void *memcpy(void *d, const void *s, size_t n)
{
    uint8_t *dp = d;
    const uint8_t *sp = s;

    if ((((uintptr_t)dp | (uintptr_t)sp) & 3u) == 0) {
        for (; n >= 4; n -= 4, dp += 4, sp += 4) {
            *(uint32_t *)dp = *(const uint32_t *)sp;
        }
    }
    while (n--) {
        *dp++ = *sp++;
    }
    return d;
}

void *memmove(void *d, const void *s, size_t n)
{
    uint8_t *dp = d;
    const uint8_t *sp = s;

    if (dp < sp || dp >= sp + n) {
        return memcpy(d, s, n);
    }
    while (n--) {
        dp[n] = sp[n];
    }
    return d;
}

void *memset(void *d, int c, size_t n)
{
    uint8_t *dp = d;
    uint32_t w = (uint8_t)c * 0x01010101u;

    if (((uintptr_t)dp & 3u) == 0) {
        for (; n >= 4; n -= 4, dp += 4) {
            *(uint32_t *)dp = w;
        }
    }
    while (n--) {
        *dp++ = (uint8_t)c;
    }
    return d;
}

int memcmp(const void *a, const void *b, size_t n)
{
    const uint8_t *x = a, *y = b;

    for (; n; --n, ++x, ++y) {
        if (*x != *y) {
            return *x - *y;
        }
    }
    return 0;
}

#ifdef STRESS
/* 16 sustained FM voices with four operators, and eight drum hits kept ringing, for 4 s. */
static uint8_t stress_smf[1024];

static size_t build_stress(void)
{
    size_t n = 0;
    size_t len_at;
    static const uint8_t hdr[] = {'M', 'T', 'h', 'd', 0, 0, 0, 6, 0, 0, 0, 1, 0, 96, 'M', 'T', 'r', 'k', 0, 0, 0, 0};

    for (n = 0; n < sizeof hdr; ++n) {
        stress_smf[n] = hdr[n];
    }
    len_at = n;
    for (int c = 0; c < 15; ++c) {
        int ch = c < 9 ? c : c + 1;
        stress_smf[n++] = 0; stress_smf[n++] = (uint8_t)(0xC0 | ch); stress_smf[n++] = (uint8_t)c;
        stress_smf[n++] = 0; stress_smf[n++] = (uint8_t)(0x90 | ch); stress_smf[n++] = (uint8_t)(48 + c * 2); stress_smf[n++] = 110;
    }
    stress_smf[n++] = 0; stress_smf[n++] = 0x90; stress_smf[n++] = 72; stress_smf[n++] = 110; /* the 16th voice */
    for (int i = 0; i < 24; ++i) { /* a drum hit every 1/12 s: 16 ticks at 96 ppq, 120 bpm */
        static const uint8_t keys[] = {36, 42, 38, 46, 49, 51, 45, 54};

        stress_smf[n++] = 16; stress_smf[n++] = 0x99; stress_smf[n++] = keys[i & 7]; stress_smf[n++] = 120;
    }
    stress_smf[n++] = 0x00; stress_smf[n++] = 0xFF; stress_smf[n++] = 0x2F; stress_smf[n++] = 0;
    stress_smf[len_at - 1] = (uint8_t)(n - len_at);
    return n;
}

static void stress_patches(mss_synth *s)
{
    for (int p = 0; p < 16; ++p) {
        mss_patch m = {.n_ops = 4, .alg = 1, .fb = 7, .op = {{.multi = 1, .tl = 6, .ar = 15, .rr = 8}, {.multi = 2, .tl = 6, .ar = 15, .rr = 8},
                                    {.multi = 3, .tl = 6, .ar = 15, .rr = 8}, {.multi = 1, .tl = 6, .ar = 15, .rr = 8}}};

        mss_set_patch(s, 0, p, &m, sizeof m);
    }
}
#endif

static void run(const struct mss_song *song, int stress)
{
    mss_config cfg = {RATE, CHANNELS, (int)cfg_voices};
    mss_synth *s = mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem);
    const uint8_t *data = song ? song->data : 0;
    size_t size = song ? song->size : 0;
    uint32_t frames = 0;
    int r;

#ifdef STRESS
    if (stress) {
        size = build_stress();
        data = stress_smf;
    }
#else
    (void)stress;
#endif
    if (s == 0) {
        return;
    }
#ifdef STRESS
    if (stress) {
        stress_patches(s);
    }
#endif
    bench_mark(M_SONG_BEGIN, stress);
    bench_mark(M_LOAD0, 0);
    r = (size >= 4 && data[0] == 'M' && data[1] == 'M' && data[2] == 'M' && data[3] == 'D')
            ? mss_load_smaf(s, data, size)
            : mss_load_midi(s, data, size);
    bench_mark(M_LOAD1, r);
    if (r != MSS_OK) {
        return;
    }
    mss_start(s, 1);
    do {
        bench_mark(M_CALL0, 0);
        mss_render(s, pcm, CHUNK);
        bench_mark(M_CALL1, 0);
        frames += CHUNK;
    } while (!mss_finished(s) && frames < cfg_max_frames);
    bench_mark(M_SONG_END, (int)frames);
}

void _start(void)
{
#ifdef STRESS
    run(0, 1);
    if (!cfg_stress_only)
#endif
    {
        for (int i = 0; i < mss_song_count; ++i) {
            run(&mss_songs[i], 0);
        }
    }
    bench_done();
}
