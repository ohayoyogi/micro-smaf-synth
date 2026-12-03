/* SPDX-License-Identifier: MIT */
/* MMAPI tone sequences: timing, blocks, repeat, volume, rejection and rendering. */
#include "../src/internal.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int failures;

#define CHECK(cond)                                                          \
    do {                                                                     \
        if (!(cond)) {                                                       \
            fprintf(stderr, "test_tone.c:%d: check failed: %s\n", __LINE__, #cond); \
            ++failures;                                                      \
        }                                                                    \
    } while (0)

#define RATE 22050

/* Signed bytes of the sequence format. */
#define VER (-2)
#define TEMPO (-3)
#define RES (-4)
#define BS (-5)
#define BE (-6)
#define PLAY (-7)
#define VOL (-8)
#define REP (-9)
#define SIL (-1)

static _Alignas(8) unsigned char fast_mem[16384];
static _Alignas(8) unsigned char bulk_mem[1 << 16];
static _Alignas(8) unsigned char fast2[16384];
static _Alignas(8) unsigned char bulk2[1 << 16];

static mss_synth *make_at(int rate, size_t bulk)
{
    mss_config cfg = {rate, 1, 16};
    mss_synth *s = mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, bulk);

    CHECK(s != NULL);
    return s;
}

static mss_synth *make(void)
{
    return make_at(RATE, sizeof bulk_mem);
}

static int load(mss_synth *s, const signed char *seq, size_t n)
{
    return mss_load_tone_seq(s, (const uint8_t *)seq, n);
}

#define LOAD(s, ...)                                                         \
    do {                                                                     \
        static const signed char q_[] = {__VA_ARGS__};                       \
        CHECK(load((s), q_, sizeof q_) == MSS_OK);                           \
    } while (0)

#define REJECT(s, err, ...)                                                  \
    do {                                                                     \
        static const signed char q_[] = {__VA_ARGS__};                       \
        CHECK(load((s), q_, sizeof q_) == (err));                            \
        CHECK(mss_duration_ms(s) == -1);                                     \
    } while (0)

static int count(const mss_synth *s, int type)
{
    int n = 0;

    for (size_t i = 0; i < s->nevents; ++i) {
        n += s->events[i].type == type;
    }
    return n;
}

static void test_duration(void)
{
    mss_synth *s = make();

    /* defaults: 120 bpm, resolution 64, so 16 units are a quarter note of 500 ms */
    LOAD(s, VER, 1, 60, 16, 62, 16, 64, 16, SIL, 16);
    CHECK(mss_duration_ms(s) == 2000);
    CHECK(s->end_frame == 2 * RATE);
    CHECK(s->events[0].type == EV_PROGRAM && s->events[0].a == 80 && s->events[0].frame == 0);
    CHECK(s->events[1].type == EV_CC && s->events[1].a == 7 && s->events[1].b == 127);
    CHECK(s->events[2].type == EV_NOTE_ON && s->events[2].a == 60 && s->events[2].b == 127 && s->events[2].frame == 0);
    CHECK(s->events[3].type == EV_NOTE_OFF && s->events[3].a == 60 && s->events[3].frame == RATE / 2);
    CHECK(s->events[4].type == EV_NOTE_ON && s->events[4].a == 62 && s->events[4].frame == RATE / 2);
    CHECK(s->events[7].type == EV_NOTE_OFF && s->events[7].frame == 3 * RATE / 2);
    CHECK(s->events[8].type == EV_END && s->events[8].frame == 2 * RATE);
    CHECK(s->nevents == 9);

    /* an empty body is accepted and lasts 0 ms */
    LOAD(s, VER, 1, TEMPO, 60);
    CHECK(mss_duration_ms(s) == 0);
}

static void test_tempo_resolution(void)
{
    mss_synth *s = make();

    /* tempo 5 = 20 bpm, resolution 1: one unit is a whole note, 4 beats of 3 s */
    LOAD(s, VER, 1, TEMPO, 5, RES, 1, 60, 1);
    CHECK(mss_duration_ms(s) == 12000);

    /* order of TEMPO and RESOLUTION does not matter: 30 * 4 = 120 bpm, resolution 8: 1 unit = 250 ms */
    LOAD(s, VER, 1, RES, 8, TEMPO, 30, 60, 3);
    CHECK(mss_duration_ms(s) == 750);

    /*
     * The shortest unit: tempo 127 (508 bpm), resolution 127, 240000 / (127 * 508) = 3.72 ms = 82.03 frames.
     * 127 such notes are one whole note: 10417.3 frames, rounded once from the start, not per note.
     */
    LOAD(s, VER, 1, TEMPO, 127, RES, 127, REP, 127, 60, 1);
    CHECK(s->end_frame == 10417);
    for (size_t i = 2, k = 0; i + 1 < s->nevents; i += 2, ++k) {
        uint64_t on = (2u * k * 240u * RATE + 127u * 508u) / (2u * 127u * 508u);
        uint64_t off = (2u * (k + 1) * 240u * RATE + 127u * 508u) / (2u * 127u * 508u);

        CHECK(s->events[i].type == EV_NOTE_ON && s->events[i].frame == on);
        CHECK(s->events[i + 1].type == EV_NOTE_OFF && s->events[i + 1].frame == off);
    }
    CHECK(count(s, EV_NOTE_ON) == 127);

    /* the same at 48 kHz */
    {
        mss_config c48 = {48000, 1, 8};
        mss_synth *t = mss_create(&c48, fast2, sizeof fast2, bulk2, sizeof bulk2);
        static const signed char q[] = {VER, 1, TEMPO, 127, RES, 127, REP, 127, 60, 1};

        CHECK(t != NULL);
        CHECK(load(t, q, sizeof q) == MSS_OK);
        CHECK(t->end_frame == 22677); /* 48000 * 240 / 508 = 22677.2 */
        CHECK(mss_duration_ms(t) == 472);
    }
}

static void test_blocks_repeat(void)
{
    mss_synth *s = make();

    /* block 0 is two eighth notes (500 ms); played twice, then a note of 4 units repeated 4 times */
    LOAD(s, VER, 1, BS, 0, 60, 8, 62, 8, BE, 0, PLAY, 0, PLAY, 0, REP, 4, 64, 4);
    CHECK(mss_duration_ms(s) == 1500);
    CHECK(count(s, EV_NOTE_ON) == 8);
    CHECK(count(s, EV_NOTE_OFF) == 8);

    /* a definition alone does not play */
    LOAD(s, VER, 1, BS, 3, 60, 8, BE, 3);
    CHECK(mss_duration_ms(s) == 0);
    CHECK(count(s, EV_NOTE_ON) == 0);

    /* nested: block 1 plays block 0 three times around a silence */
    LOAD(s, VER, 1, BS, 0, 60, 16, BE, 0, BS, 1, PLAY, 0, SIL, 16, PLAY, 0, PLAY, 0, BE, 1, PLAY, 1, PLAY, 0);
    CHECK(mss_duration_ms(s) == 2500);
    CHECK(count(s, EV_NOTE_ON) == 4);

    /* a repeated silence */
    LOAD(s, VER, 1, REP, 3, SIL, 16, 60, 16);
    CHECK(mss_duration_ms(s) == 2000);
    CHECK(s->events[2].type == EV_NOTE_ON && s->events[2].frame == 3 * RATE / 2);

    /* a redefinition replaces the block for later PLAY_BLOCK events */
    LOAD(s, VER, 1, BS, 0, 60, 16, BE, 0, PLAY, 0, BS, 0, 62, 32, BE, 0, PLAY, 0);
    CHECK(mss_duration_ms(s) == 1500);

    /* eight levels of nesting are allowed */
    LOAD(s, VER, 1, BS, 0, 60, 1, BE, 0, BS, 1, PLAY, 0, BE, 1, BS, 2, PLAY, 1, BE, 2, BS, 3, PLAY, 2, BE, 3,
         BS, 4, PLAY, 3, BE, 4, BS, 5, PLAY, 4, BE, 5, BS, 6, PLAY, 5, BE, 6, BS, 7, PLAY, 6, BE, 7, PLAY, 7);
    CHECK(count(s, EV_NOTE_ON) == 1);
}

static void test_volume(void)
{
    mss_synth *s = make();

    LOAD(s, VER, 1, VOL, 50, 60, 16, VOL, 0, 60, 16, VOL, 100, 60, 16, VOL, 1, 60, 16);
    CHECK(s->events[2].type == EV_CC && s->events[2].a == 7 && s->events[2].b == 64 && s->events[2].frame == 0);
    CHECK(s->events[5].type == EV_CC && s->events[5].b == 0 && s->events[5].frame == RATE / 2);
    CHECK(s->events[8].type == EV_CC && s->events[8].b == 127 && s->events[8].frame == RATE);
    CHECK(s->events[11].type == EV_CC && s->events[11].b == 1);
    CHECK(count(s, EV_CC) == 5);
}

static void test_reject(void)
{
    mss_synth *s = make();
    static const signed char ok[] = {VER, 1, 60, 16};

    CHECK(load(NULL, ok, sizeof ok) == MSS_ERR_ARG);
    CHECK(mss_load_tone_seq(s, NULL, 4) == MSS_ERR_ARG);
    CHECK(load(s, ok, 0) == MSS_ERR_FORMAT);
    CHECK(load(s, ok, 3) == MSS_ERR_FORMAT); /* odd trailing byte */

    REJECT(s, MSS_ERR_FORMAT, VER, 2, 60, 16);            /* version */
    REJECT(s, MSS_ERR_FORMAT, TEMPO, 30, VER, 1, 60, 16); /* VERSION not first */
    REJECT(s, MSS_ERR_FORMAT, 60, 16);
    REJECT(s, MSS_ERR_FORMAT, VER, 1, TEMPO, 4, 60, 16);  /* tempo below 5 */
    REJECT(s, MSS_ERR_FORMAT, VER, 1, TEMPO, -1, 60, 16);
    REJECT(s, MSS_ERR_FORMAT, VER, 1, RES, 0, 60, 16);
    REJECT(s, MSS_ERR_FORMAT, VER, 1, 60, 16, TEMPO, 30); /* TEMPO after an event */
    REJECT(s, MSS_ERR_FORMAT, VER, 1, 60, 16, RES, 32);
    REJECT(s, MSS_ERR_FORMAT, VER, 1, 60, 16, VER, 1);
    REJECT(s, MSS_ERR_FORMAT, VER, 1, 60, 0);             /* duration 0 */
    REJECT(s, MSS_ERR_FORMAT, VER, 1, 60, -16);
    REJECT(s, MSS_ERR_FORMAT, VER, 1, SIL, 0);
    REJECT(s, MSS_ERR_FORMAT, VER, 1, VOL, 101);
    REJECT(s, MSS_ERR_FORMAT, VER, 1, VOL, -1);
    REJECT(s, MSS_ERR_FORMAT, VER, 1, REP, 1, 60, 16);    /* multiplier below 2 */
    REJECT(s, MSS_ERR_FORMAT, VER, 1, REP, 2, VOL, 50);   /* REPEAT of a non-tone event */
    REJECT(s, MSS_ERR_FORMAT, VER, 1, REP, 2);            /* REPEAT at the end */
    REJECT(s, MSS_ERR_FORMAT, VER, 1, -10, 1);            /* unknown code */
    REJECT(s, MSS_ERR_FORMAT, VER, 1, -128, 1);
    REJECT(s, MSS_ERR_FORMAT, VER, 1, BS, 0, 60, 16);     /* unterminated block */
    REJECT(s, MSS_ERR_FORMAT, VER, 1, BS, 0, 60, 16, BE, 1); /* mismatched BLOCK_END */
    REJECT(s, MSS_ERR_FORMAT, VER, 1, BE, 0);             /* stray BLOCK_END */
    REJECT(s, MSS_ERR_FORMAT, VER, 1, BS, -1, 60, 16, BE, -1);
    REJECT(s, MSS_ERR_FORMAT, VER, 1, BS, 0, BS, 1, 60, 16, BE, 1, BE, 0); /* nested definition */
    REJECT(s, MSS_ERR_FORMAT, VER, 1, BS, 0, TEMPO, 30, BE, 0);
    REJECT(s, MSS_ERR_FORMAT, VER, 1, PLAY, 0);           /* undefined block */
    REJECT(s, MSS_ERR_FORMAT, VER, 1, PLAY, 0, BS, 0, 60, 16, BE, 0); /* used before its definition */
    REJECT(s, MSS_ERR_FORMAT, VER, 1, PLAY, -1);
    REJECT(s, MSS_ERR_FORMAT, VER, 1, BS, 0, PLAY, 0, BE, 0, PLAY, 0); /* direct recursion */
    REJECT(s, MSS_ERR_FORMAT, VER, 1, BS, 0, 60, 8, BE, 0, BS, 1, PLAY, 0, BE, 1, /* recursion through a redefinition */
           BS, 0, PLAY, 1, BE, 0, PLAY, 0);
    /* nine levels of nesting */
    REJECT(s, MSS_ERR_FORMAT, VER, 1, BS, 0, 60, 1, BE, 0, BS, 1, PLAY, 0, BE, 1, BS, 2, PLAY, 1, BE, 2, BS, 3, PLAY, 2,
           BE, 3, BS, 4, PLAY, 3, BE, 4, BS, 5, PLAY, 4, BE, 5, BS, 6, PLAY, 5, BE, 6, BS, 7, PLAY, 6, BE, 7, BS, 8, PLAY, 7,
           BE, 8, PLAY, 8);

    /* a failed load leaves nothing to play, and a later valid load works */
    CHECK(s->nevents == 0 && !s->loaded);
    CHECK(load(s, ok, sizeof ok) == MSS_OK);
    CHECK(mss_duration_ms(s) == 500);
}

static void test_limits(void)
{
    static signed char big[4 + 4 * 127 + 4 + 2 * 127 + 4 + 2];
    size_t n = 0;
    mss_synth *s;
    size_t fast, bulk;
    mss_config cfg = {RATE, 1, 16};

    /* 20 events do not fit in a region with room for 8 */
    CHECK(mss_memory_needed(&cfg, &fast, &bulk) == MSS_OK);
    s = make_at(RATE, bulk + 7 * sizeof(mss_event));
    REJECT(s, MSS_ERR_NOMEM, VER, 1, REP, 9, 60, 1);
    LOAD(s, VER, 1, REP, 2, 60, 1); /* 2 + 4 + END = 7 */
    s = make_at(RATE, sizeof bulk_mem);

    /* block 0 is 127 * 127 silences; block 1 plays it 127 times: over 2^20 steps, refused quickly */
    big[n++] = VER;
    big[n++] = 1;
    big[n++] = BS;
    big[n++] = 0;
    for (int i = 0; i < 127; ++i) {
        big[n++] = REP;
        big[n++] = 127;
        big[n++] = SIL;
        big[n++] = 1;
    }
    big[n++] = BE;
    big[n++] = 0;
    big[n++] = BS;
    big[n++] = 1;
    for (int i = 0; i < 127; ++i) {
        big[n++] = PLAY;
        big[n++] = 0;
    }
    big[n++] = BE;
    big[n++] = 1;
    big[n++] = PLAY;
    big[n++] = 0;
    CHECK(load(s, big, n) == MSS_OK);
    CHECK(mss_duration_ms(s) == 127L * 127 * 500 / 16);
    big[n - 1] = 1;
    CHECK(load(s, big, n) == MSS_ERR_NOMEM);
    CHECK(mss_duration_ms(s) == -1);
}

static int peak(const int16_t *p, size_t n)
{
    int m = 0;

    for (size_t i = 0; i < n; ++i) {
        int a = abs(p[i]);

        m = a > m ? a : m;
    }
    return m;
}

static void test_render(void)
{
    static int16_t a[RATE], b[RATE];
    mss_synth *s = make();
    int spins = 0;

    /* one A4 of 500 ms sounds like mss_play_tone(69, 500, 100) */
    LOAD(s, VER, 1, 69, 16);
    CHECK(mss_start(s, 1) == MSS_OK);
    mss_render(s, a, RATE);
    CHECK(mss_finished(s));
    CHECK(peak(a, RATE / 2) > 2000);
    CHECK(peak(a + RATE / 2 + RATE / 4, RATE / 4) < peak(a, RATE / 2) / 8); /* released by the end */

    s = make();
    CHECK(mss_play_tone(s, 69, 500, 100) == MSS_OK);
    mss_render(s, b, RATE);
    CHECK(memcmp(a, b, sizeof(int16_t) * (RATE / 2 - MSS_BLOCK)) == 0);

    /* SET_VOLUME 0 silences the notes that follow */
    s = make();
    LOAD(s, VER, 1, VOL, 0, 69, 16);
    CHECK(mss_start(s, 1) == MSS_OK);
    mss_render(s, a, RATE / 2);
    CHECK(peak(a, RATE / 2) == 0);

    /* looping: two passes of 250 ms finish within 0.6 s */
    s = make();
    LOAD(s, VER, 1, 72, 8);
    CHECK(mss_start(s, 2) == MSS_OK);
    while (!mss_finished(s) && spins < 40) {
        mss_render(s, a, RATE / 40);
        ++spins;
    }
    CHECK(spins >= 20 && spins <= 24);

    /* loading a second tone sequence after stopping the first mid-way resets position and channel state */
    s = make();
    LOAD(s, VER, 1, VOL, 0, 69, 32);
    CHECK(mss_start(s, 1) == MSS_OK);
    mss_render(s, a, RATE / 4);
    CHECK(mss_position_ms(s) >= 200);
    CHECK(mss_stop(s) == MSS_OK);
    mss_render(s, a, 64);
    LOAD(s, VER, 1, 69, 16);
    CHECK(mss_position_ms(s) == 0);
    CHECK(mss_start(s, 1) == MSS_OK);
    mss_render(s, a, RATE / 2);
    CHECK(peak(a, RATE / 2) > 2000);
}

int main(void)
{
    test_duration();
    test_tempo_resolution();
    test_blocks_repeat();
    test_volume();
    test_reject();
    test_limits();
    test_render();
    if (failures) {
        fprintf(stderr, "%d failure(s)\n", failures);
        return 1;
    }
    puts("test_tone: ok");
    return 0;
}
