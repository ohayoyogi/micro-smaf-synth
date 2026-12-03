/* SPDX-License-Identifier: MIT */
#include "mss/mss.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int failures;

#define CHECK(cond)                                                          \
    do {                                                                     \
        if (!(cond)) {                                                       \
            fprintf(stderr, "test_seq.c:%d: check failed: %s\n", __LINE__, #cond); \
            ++failures;                                                      \
        }                                                                    \
    } while (0)

#define RATE 22050

static _Alignas(8) unsigned char fast_mem[16384];
static _Alignas(8) unsigned char bulk_mem[1 << 16];

static mss_synth *make_with(int channels, int voices, size_t bulk_size)
{
    mss_config cfg = {RATE, channels, voices};

    return mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, bulk_size);
}

static mss_synth *make(void)
{
    return make_with(1, 16, sizeof bulk_mem);
}

/* ---- a tiny SMF builder ---- */

typedef struct {
    uint8_t d[4096];
    size_t n;
} buf;

static void b8(buf *b, int v) { b->d[b->n++] = (uint8_t)v; }
static void b16(buf *b, int v) { b8(b, v >> 8); b8(b, v); }
static void b32(buf *b, uint32_t v) { b16(b, (int)(v >> 16)); b16(b, (int)(v & 0xFFFF)); }

static void vlq(buf *b, uint32_t v)
{
    uint8_t t[5];
    int n = 0;

    t[n++] = v & 0x7F;
    while ((v >>= 7) != 0) {
        t[n++] = (uint8_t)(0x80 | (v & 0x7F));
    }
    while (n > 0) {
        b8(b, t[--n]);
    }
}

static void header(buf *b, int fmt, int ntrks, int ppq)
{
    b->n = 0;
    memcpy(b->d, "MThd", 4);
    b->n = 4;
    b32(b, 6);
    b16(b, fmt);
    b16(b, ntrks);
    b16(b, ppq);
}

static size_t track_begin(buf *b)
{
    memcpy(b->d + b->n, "MTrk", 4);
    b->n += 4;
    b32(b, 0);
    return b->n;
}

static void track_end(buf *b, size_t start, uint32_t delta)
{
    vlq(b, delta);
    b8(b, 0xFF); b8(b, 0x2F); b8(b, 0);
    uint32_t len = (uint32_t)(b->n - start);

    b->d[start - 4] = (uint8_t)(len >> 24);
    b->d[start - 3] = (uint8_t)(len >> 16);
    b->d[start - 2] = (uint8_t)(len >> 8);
    b->d[start - 1] = (uint8_t)len;
}

static void tempo(buf *b, uint32_t delta, uint32_t us)
{
    vlq(b, delta);
    b8(b, 0xFF); b8(b, 0x51); b8(b, 3);
    b8(b, (int)(us >> 16)); b8(b, (int)(us >> 8)); b8(b, (int)us);
}

static void note(buf *b, uint32_t delta, int on, int ch, int key, int vel)
{
    vlq(b, delta);
    b8(b, (on ? 0x90 : 0x80) | ch);
    b8(b, key);
    b8(b, vel);
}

/* One note, C4, from tick 0 to tick 480 at 480 ticks per quarter. */
static void one_note(buf *b, uint32_t tempo_us, int ch)
{
    size_t t;

    header(b, 0, 1, 480);
    t = track_begin(b);
    tempo(b, 0, tempo_us);
    note(b, 0, 1, ch, 60, 100);
    note(b, 480, 0, ch, 60, 0);
    track_end(b, t, 0);
}

/* ---- rendering helpers ---- */

static int peak_of(const int16_t *x, size_t n)
{
    int p = 0;

    for (size_t i = 0; i < n; ++i) {
        int v = x[i] < 0 ? -x[i] : x[i];

        if (v > p) {
            p = v;
        }
    }
    return p;
}

/* Renders `ms` milliseconds and returns the peak magnitude. */
static int render_ms(mss_synth *s, int ms)
{
    static int16_t tmp[512];
    long left = (long)ms * RATE / 1000;
    int peak = 0;

    while (left > 0) {
        size_t n = left > 512 ? 512 : (size_t)left;
        int p;

        mss_render(s, tmp, n);
        p = peak_of(tmp, n);
        if (p > peak) {
            peak = p;
        }
        left -= (long)n;
    }
    return peak;
}

static void test_basic_playback(void)
{
    buf b;
    mss_synth *s = make();

    one_note(&b, 500000, 0);
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_OK);
    CHECK(mss_duration_ms(s) == 500);
    CHECK(render_ms(s, 100) == 0); /* nothing plays before start */
    CHECK(mss_start(s, 1) == MSS_OK);
    CHECK(render_ms(s, 200) > 1000);
    CHECK(mss_finished(s) == 0);
    CHECK(render_ms(s, 400) > 0);
    CHECK(mss_finished(s) == 1);
    render_ms(s, 4000);
    CHECK(render_ms(s, 100) == 0); /* the release tail dies out completely */
    CHECK(mss_position_ms(s) >= 480 && mss_position_ms(s) <= 560);
}

static void test_tempo(void)
{
    buf b;
    mss_synth *s = make();

    one_note(&b, 250000, 0);
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_OK);
    CHECK(mss_duration_ms(s) == 250);

    /* the tempo changes halfway: 240 ticks at 500000, then 240 ticks at 1000000 */
    header(&b, 0, 1, 480);
    {
        size_t t = track_begin(&b);

        note(&b, 0, 1, 0, 60, 100);
        tempo(&b, 240, 1000000);
        note(&b, 240, 0, 0, 60, 0);
        track_end(&b, t, 0);
    }
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_OK);
    CHECK(mss_duration_ms(s) == 750);
}

static void test_format1_merge(void)
{
    buf b;
    mss_synth *s = make();
    size_t t;

    header(&b, 1, 2, 480);
    t = track_begin(&b);
    note(&b, 0, 1, 0, 60, 100);
    note(&b, 240, 0, 0, 60, 0);
    track_end(&b, t, 240);
    t = track_begin(&b);
    note(&b, 240, 1, 1, 67, 100);
    note(&b, 240, 0, 1, 67, 0);
    track_end(&b, t, 0);

    CHECK(mss_load_midi(s, b.d, b.n) == MSS_OK);
    CHECK(mss_duration_ms(s) == 500);
    mss_start(s, 1);
    CHECK(render_ms(s, 200) > 1000);   /* track 1 sounds first */
    CHECK(render_ms(s, 40) >= 0);
    CHECK(render_ms(s, 200) > 1000);   /* track 2 sounds in the second half */
}

static void test_running_status_and_velocity_zero(void)
{
    buf b;
    mss_synth *s = make();
    size_t t;

    header(&b, 0, 1, 96);
    t = track_begin(&b);
    vlq(&b, 0); b8(&b, 0x90); b8(&b, 60); b8(&b, 100);
    vlq(&b, 48); b8(&b, 64); b8(&b, 100);     /* running status: second note on */
    vlq(&b, 48); b8(&b, 60); b8(&b, 0);       /* running status, velocity 0 = note off */
    vlq(&b, 0); b8(&b, 64); b8(&b, 0);
    track_end(&b, t, 0);

    CHECK(mss_load_midi(s, b.d, b.n) == MSS_OK);
    CHECK(mss_duration_ms(s) == 500); /* 96 ticks at 120 bpm */
    mss_start(s, 1);
    CHECK(render_ms(s, 100) > 1000);
    CHECK(render_ms(s, 600) > 0);
    CHECK(mss_finished(s) == 1);
    render_ms(s, 4000);
    CHECK(render_ms(s, 100) == 0);
}

static void test_malformed(void)
{
    buf b;
    mss_synth *s = make();
    size_t t;

    one_note(&b, 500000, 0);
    CHECK(mss_load_midi(s, b.d, 10) == MSS_ERR_FORMAT);      /* shorter than the header */
    CHECK(mss_load_midi(s, b.d, 14) == MSS_ERR_FORMAT);      /* no track */
    CHECK(mss_load_midi(s, b.d, b.n - 5) == MSS_ERR_FORMAT); /* the last event is cut */

    b.d[8] = 0; b.d[9] = 2;                                  /* format 2 */
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_ERR_FORMAT);
    b.d[9] = 0;
    b.d[12] = 0x80;                                          /* SMPTE time division */
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_ERR_FORMAT);

    header(&b, 0, 1, 480);
    t = track_begin(&b);
    vlq(&b, 0); b8(&b, 0x3C); b8(&b, 0x64);                  /* data byte with no running status */
    track_end(&b, t, 0);
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_ERR_FORMAT);

    CHECK(mss_duration_ms(s) == -1);
}

static void test_looping(void)
{
    buf b;
    mss_synth *s = make();

    one_note(&b, 500000, 0);
    mss_load_midi(s, b.d, b.n);
    mss_start(s, 2);
    render_ms(s, 700);
    CHECK(mss_finished(s) == 0);
    render_ms(s, 600);
    CHECK(mss_finished(s) == 1);

    mss_start(s, -1);
    render_ms(s, 3000);
    CHECK(mss_finished(s) == 0);
    mss_stop(s);
    render_ms(s, 4000);
    CHECK(render_ms(s, 100) == 0);
}

static void test_stop_and_rewind(void)
{
    buf b;
    mss_synth *s = make();

    one_note(&b, 500000, 0);
    mss_load_midi(s, b.d, b.n);
    mss_start(s, 1);
    render_ms(s, 100);
    mss_stop(s);
    render_ms(s, 4000);
    CHECK(render_ms(s, 100) == 0);
    mss_rewind(s);
    render_ms(s, 10);
    CHECK(mss_position_ms(s) == 0);
    mss_start(s, 1);
    CHECK(render_ms(s, 100) > 1000);
}

static void test_empty_clip_loops_without_hanging(void)
{
    buf b;
    mss_synth *s = make();
    size_t t;

    header(&b, 0, 1, 480);
    t = track_begin(&b);
    track_end(&b, t, 0);
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_OK);
    CHECK(mss_duration_ms(s) == 0);
    mss_start(s, -1);
    CHECK(render_ms(s, 100) == 0);
}

static void test_polyphony_limit(void)
{
    buf b;
    mss_synth *s = make_with(1, 4, sizeof bulk_mem);
    size_t t;

    header(&b, 0, 1, 480);
    t = track_begin(&b);
    for (int i = 0; i < 40; ++i) {
        note(&b, 0, 1, 0, 40 + i, 127);
    }
    for (int i = 0; i < 40; ++i) {
        note(&b, i == 0 ? 960 : 0, 0, 0, 40 + i, 0);
    }
    track_end(&b, t, 0);
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_OK);
    mss_start(s, 1);
    CHECK(render_ms(s, 500) > 0);
    render_ms(s, 5000);
    CHECK(render_ms(s, 100) == 0);
}

static int hits(int key, int vel, int ms)
{
    buf b;
    mss_synth *s = make();
    size_t t;

    header(&b, 0, 1, 480);
    t = track_begin(&b);
    tempo(&b, 0, 500000);
    note(&b, 0, 1, 9, key, vel);
    note(&b, 480, 0, 9, key, 0);
    track_end(&b, t, 0);
    if (mss_load_midi(s, b.d, b.n) != MSS_OK) {
        return -1;
    }
    mss_start(s, 1);
    return render_ms(s, ms);
}

static void test_percussion(void)
{
    CHECK(hits(36, 100, 600) > 1000);   /* bass drum */
    CHECK(hits(38, 100, 600) > 1000);   /* snare */
    CHECK(hits(49, 100, 800) > 1000);   /* crash cymbal */
    CHECK(hits(20, 100, 600) == 0);     /* below the GM percussion range */
    CHECK(hits(100, 100, 600) == 0);    /* above it */
    CHECK(hits(38, 40, 600) < hits(38, 120, 600)); /* velocity */
    CHECK(hits(36, 100, 600) < 32768);
}

static void test_percussion_ends(void)
{
    buf b;
    mss_synth *s = make();
    size_t t;

    header(&b, 0, 1, 480);
    t = track_begin(&b);
    tempo(&b, 0, 500000);
    note(&b, 0, 1, 9, 49, 127);
    track_end(&b, t, 480);
    mss_load_midi(s, b.d, b.n);
    mss_start(s, 1);
    render_ms(s, 4000);
    CHECK(render_ms(s, 200) == 0); /* the longest tail has ended */
}

static void test_percussion_choke(void)
{
    buf b;
    int open_alone = 0, open_choked = 0;
    size_t t;

    for (int pass = 0; pass < 2; ++pass) {
        mss_synth *s = make();
        int16_t tmp[4410];

        header(&b, 0, 1, 480);
        t = track_begin(&b);
        tempo(&b, 0, 500000);
        note(&b, 0, 1, 9, 46, 110);
        if (pass) {
            note(&b, 48, 1, 9, 42, 1); /* a closed hi-hat, very soft, 50 ms later */
        }
        track_end(&b, t, 960);
        mss_load_midi(s, b.d, b.n);
        mss_start(s, 1);
        mss_render(s, tmp, 2205); /* 100 ms */
        mss_render(s, tmp, 4410); /* the next 200 ms */
        if (pass) {
            open_choked = peak_of(tmp, 4410);
        } else {
            open_alone = peak_of(tmp, 4410);
        }
    }
    CHECK(open_alone > 300);
    CHECK(open_choked < open_alone / 4);
}

static void test_nomem(void)
{
    buf b;
    mss_synth *s;
    size_t fast, bulk_min;
    mss_config cfg = {RATE, 1, 16};

    one_note(&b, 500000, 0);
    mss_memory_needed(&cfg, &fast, &bulk_min);
    s = make_with(1, 16, bulk_min); /* room for the patches and one event: not three */
    CHECK(s != NULL);
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_ERR_NOMEM);
    CHECK(mss_duration_ms(s) == -1);
    mss_start(s, 1);
    render_ms(s, 50);
    CHECK(mss_finished(s) == 1); /* no clip: start finishes at once */
}

static void test_play_tone(void)
{
    mss_synth *s = make();

    CHECK(mss_play_tone(s, 69, 200, 100) == MSS_OK);
    CHECK(render_ms(s, 150) > 1000);
    render_ms(s, 4000);
    CHECK(render_ms(s, 100) == 0);
    CHECK(mss_play_tone(s, 128, 200, 100) == MSS_ERR_ARG);
    CHECK(mss_play_tone(s, 60, 0, 100) == MSS_ERR_ARG);
}

static void test_pitch(void)
{
    static int16_t x[RATE];
    mss_synth *s = make();
    mss_patch p;
    int crossings = 0;

    memset(&p, 0, sizeof p);
    p.n_ops = 2;
    p.alg = 1; /* two carriers; the second is silent */
    p.op[0] = (mss_op){.multi = 1, .ar = 15, .rr = 8};
    p.op[1] = (mss_op){.multi = 1, .ar = 15, .rr = 8, .wave = 23}; /* wave 23 is silent */
    CHECK(mss_set_patch(s, 0, 80, &p, sizeof p) == MSS_OK);
    CHECK(mss_play_tone(s, 69, 2000, 100) == MSS_OK);
    mss_render(s, x, RATE);
    for (int i = 1; i < RATE; ++i) {
        if (x[i - 1] < 0 && x[i] >= 0) {
            ++crossings;
        }
    }
    CHECK(crossings >= 438 && crossings <= 442); /* A4 = 440 Hz over one second */
    CHECK(peak_of(x + 2000, RATE - 2000) > 5000);
}

/* Counts upward zero crossings in one second of an A4 held on channel 0 after the given controller setup. */
static int bend_crossings(int range_semitones, int bend14)
{
    static int16_t x[RATE];
    static buf b;
    mss_synth *s = make();
    mss_patch p;
    size_t t;
    int crossings = 0;

    memset(&p, 0, sizeof p);
    p.n_ops = 2;
    p.alg = 1;
    p.op[0] = (mss_op){.multi = 1, .ar = 15, .rr = 8};
    p.op[1] = (mss_op){.multi = 1, .ar = 15, .rr = 8, .wave = 23};
    CHECK(mss_set_patch(s, 0, 80, &p, sizeof p) == MSS_OK);
    header(&b, 0, 1, 480);
    t = track_begin(&b);
    tempo(&b, 0, 500000);
    vlq(&b, 0); b8(&b, 0xC0); b8(&b, 80);
    if (range_semitones >= 0) {
        vlq(&b, 0); b8(&b, 0xB0); b8(&b, 101); b8(&b, 0);
        vlq(&b, 0); b8(&b, 0xB0); b8(&b, 100); b8(&b, 0);
        vlq(&b, 0); b8(&b, 0xB0); b8(&b, 6); b8(&b, range_semitones);
    }
    vlq(&b, 0); b8(&b, 0xE0); b8(&b, bend14 & 127); b8(&b, bend14 >> 7);
    note(&b, 0, 1, 0, 69, 100);
    note(&b, 960, 0, 0, 69, 0);
    track_end(&b, t, 0);
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_OK);
    CHECK(mss_start(s, 1) == MSS_OK);
    mss_render(s, x, RATE);
    for (int i = 1; i < RATE; ++i) {
        if (x[i - 1] < 0 && x[i] >= 0) {
            ++crossings;
        }
    }
    return crossings;
}

static void test_pitch_bend(void)
{
    int c;

    c = bend_crossings(-1, 8192);
    CHECK(c >= 438 && c <= 442);
    c = bend_crossings(-1, 0x3FFF); /* +2 semitones by default: 493.9 Hz */
    CHECK(c >= 491 && c <= 495);
    c = bend_crossings(-1, 0); /* -2 semitones: 391.9 Hz */
    CHECK(c >= 390 && c <= 394);
    c = bend_crossings(12, 0x3FFF); /* RPN 0 sets a range of an octave: 879.8 Hz */
    CHECK(c >= 877 && c <= 882);

    /* Setting CC 38 (cents) before CC 6 = 24 must still clamp bend_range to 2400 cents (1760 Hz). */
    {
        static int16_t x[RATE];
        static buf b;
        mss_synth *s = make();
        mss_patch p;
        size_t t;
        int crossings = 0;

        memset(&p, 0, sizeof p);
        p.n_ops = 2;
        p.alg = 1;
        p.op[0] = (mss_op){.multi = 1, .ar = 15, .rr = 8};
        p.op[1] = (mss_op){.multi = 1, .ar = 15, .rr = 8, .wave = 23};
        CHECK(mss_set_patch(s, 0, 80, &p, sizeof p) == MSS_OK);
        header(&b, 0, 1, 480);
        t = track_begin(&b);
        tempo(&b, 0, 500000);
        vlq(&b, 0); b8(&b, 0xC0); b8(&b, 80);
        vlq(&b, 0); b8(&b, 0xB0); b8(&b, 101); b8(&b, 0);
        vlq(&b, 0); b8(&b, 0xB0); b8(&b, 100); b8(&b, 0);
        vlq(&b, 0); b8(&b, 0xB0); b8(&b, 38); b8(&b, 50);
        vlq(&b, 0); b8(&b, 0xB0); b8(&b, 6); b8(&b, 24);
        vlq(&b, 0); b8(&b, 0xE0); b8(&b, 127); b8(&b, 127);
        note(&b, 0, 1, 0, 69, 100);
        note(&b, 960, 0, 0, 69, 0);
        track_end(&b, t, 0);
        CHECK(mss_load_midi(s, b.d, b.n) == MSS_OK);
        CHECK(mss_start(s, 1) == MSS_OK);
        mss_render(s, x, RATE);
        for (int i = 1; i < RATE; ++i) {
            if (x[i - 1] < 0 && x[i] >= 0) {
                ++crossings;
            }
        }
        CHECK(crossings >= 1754 && crossings <= 1766);
    }
}

static void test_reload_and_rewind_resets_state(void)
{
    static int16_t ref[RATE / 4], got[RATE / 4];
    buf a, b;
    mss_synth *s;
    size_t t;

    /* Song B: single note at tick 0 using default channel state (volume 100, program 0, no bend). */
    one_note(&b, 500000, 0);
    s = make();
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_OK);
    CHECK(mss_start(s, 1) == MSS_OK);
    mss_render(s, ref, RATE / 4);
    CHECK(peak_of(ref, RATE / 4) > 1000);

    /* Case 1: Song A mutates channel 0 (volume 0, pitch bend max, program 40), stops mid-way, then Song B loads. */
    header(&a, 0, 1, 480);
    t = track_begin(&a);
    tempo(&a, 0, 500000);
    vlq(&a, 0); b8(&a, 0xC0); b8(&a, 40);
    vlq(&a, 0); b8(&a, 0xB0); b8(&a, 7); b8(&a, 0);
    vlq(&a, 0); b8(&a, 0xE0); b8(&a, 127); b8(&a, 127);
    note(&a, 0, 1, 0, 60, 100);
    note(&a, 960, 0, 0, 60, 0);
    track_end(&a, t, 0);

    s = make();
    CHECK(mss_load_midi(s, a.d, a.n) == MSS_OK);
    CHECK(mss_start(s, 1) == MSS_OK);
    render_ms(s, 200);
    CHECK(mss_position_ms(s) >= 180);
    CHECK(mss_stop(s) == MSS_OK);
    render_ms(s, 20);
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_OK);
    CHECK(mss_position_ms(s) == 0);
    CHECK(mss_start(s, 1) == MSS_OK);
    mss_render(s, got, RATE / 4);
    CHECK(memcmp(ref, got, sizeof ref) == 0);

    /* Case 2: Short Song A finishes (fewer events), then longer Song B loads with more events. */
    header(&a, 0, 1, 480);
    t = track_begin(&a);
    tempo(&a, 0, 500000);
    vlq(&a, 0); b8(&a, 0xB0); b8(&a, 7); b8(&a, 0);
    track_end(&a, t, 48); /* 50 ms, 2 events (EV_CC + EV_END) */

    header(&b, 0, 1, 480);
    t = track_begin(&b);
    tempo(&b, 0, 500000);
    note(&b, 0, 1, 0, 60, 100);
    note(&b, 240, 0, 0, 60, 0);
    note(&b, 0, 1, 0, 64, 100);
    note(&b, 240, 0, 0, 64, 0);
    track_end(&b, t, 0); /* 5 events */

    s = make();
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_OK);
    CHECK(mss_start(s, 1) == MSS_OK);
    mss_render(s, ref, RATE / 4);

    s = make();
    CHECK(mss_load_midi(s, a.d, a.n) == MSS_OK);
    CHECK(mss_start(s, 1) == MSS_OK);
    render_ms(s, 100);
    CHECK(mss_finished(s) == 1);
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_OK);
    CHECK(mss_position_ms(s) == 0);
    CHECK(mss_start(s, 1) == MSS_OK);
    mss_render(s, got, RATE / 4);
    CHECK(memcmp(ref, got, sizeof ref) == 0);

    /* Case 3: mss_rewind() resets channel state (volume changed mid-clip returns to default 100). */
    header(&a, 0, 1, 480);
    t = track_begin(&a);
    tempo(&a, 0, 500000);
    note(&a, 0, 1, 0, 60, 100);
    note(&a, 120, 0, 0, 60, 0);
    vlq(&a, 0); b8(&a, 0xB0); b8(&a, 7); b8(&a, 0); /* silence channel 0 at 125 ms */
    track_end(&a, t, 360);

    s = make();
    CHECK(mss_load_midi(s, a.d, a.n) == MSS_OK);
    CHECK(mss_start(s, 1) == MSS_OK);
    CHECK(render_ms(s, 100) > 1000);
    render_ms(s, 100); /* past CC 7 = 0 */
    CHECK(mss_rewind(s) == MSS_OK);
    CHECK(render_ms(s, 100) > 1000); /* channel volume reset to 100 */
}

static void pan_peaks(int pan, int *l, int *r)
{
    static int16_t x[RATE / 2 * 2];
    static buf b;
    mss_synth *s = make_with(2, 16, sizeof bulk_mem);
    size_t t;

    header(&b, 0, 1, 480);
    t = track_begin(&b);
    tempo(&b, 0, 500000);
    vlq(&b, 0); b8(&b, 0xB0); b8(&b, 10); b8(&b, pan);
    note(&b, 0, 1, 0, 69, 100);
    note(&b, 480, 0, 0, 69, 0);
    track_end(&b, t, 0);
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_OK);
    CHECK(mss_start(s, 1) == MSS_OK);
    mss_render(s, x, RATE / 2);
    *l = *r = 0;
    for (int i = 0; i < RATE / 2; ++i) {
        int a = x[2 * i] < 0 ? -x[2 * i] : x[2 * i];
        int c = x[2 * i + 1] < 0 ? -x[2 * i + 1] : x[2 * i + 1];

        *l = a > *l ? a : *l;
        *r = c > *r ? c : *r;
    }
}

static void test_pan(void)
{
    int l, r, l0, r0;

    pan_peaks(64, &l0, &r0);
    CHECK(l0 > 1000 && l0 == r0);
    pan_peaks(0, &l, &r);
    CHECK(r < l0 / 100 && l > l0 * 138 / 100 && l < l0 * 145 / 100); /* +3 dB on the near side */
    pan_peaks(127, &l, &r);
    CHECK(l < l0 / 100 && r > r0 * 138 / 100 && r < r0 * 145 / 100);
    pan_peaks(32, &l, &r); /* the constant-power law: left +2.3 dB, right -4.8 dB */
    CHECK(l > l0 * 125 / 100 && l < l0 * 140 / 100 && r > l0 * 52 / 100 && r < l0 * 62 / 100);
}

static void test_volume(void)
{
    buf b;
    mss_synth *s = make();
    int loud, quiet;

    one_note(&b, 500000, 0);
    mss_load_midi(s, b.d, b.n);
    mss_start(s, 1);
    loud = render_ms(s, 200);
    mss_rewind(s);
    mss_set_volume(s, 25);
    mss_start(s, 1);
    render_ms(s, 40);
    quiet = render_ms(s, 200);
    CHECK(loud > 0 && quiet > 0 && quiet < loud / 2);
}

static void test_stereo_duplicates(void)
{
    buf b;
    static int16_t st[2 * 2048];
    mss_synth *s = make_with(2, 16, sizeof bulk_mem);

    one_note(&b, 500000, 0);
    CHECK(mss_load_midi(s, b.d, b.n) == MSS_OK);
    mss_start(s, 1);
    mss_render(s, st, 2048);
    for (int i = 0; i < 2048; ++i) {
        CHECK(st[2 * i] == st[2 * i + 1]);
    }
    CHECK(peak_of(st, 4096) > 1000);
}

static void test_odd_render_sizes(void)
{
    buf b;
    int16_t a[1000], c[1000];
    mss_synth *s1, *s2;

    one_note(&b, 500000, 0);
    s1 = make();
    mss_load_midi(s1, b.d, b.n);
    mss_start(s1, 1);
    mss_render(s1, a, 1000);

    /* the second synth uses the other half of the static memory */
    {
        static _Alignas(8) unsigned char fast2[16384];
        static _Alignas(8) unsigned char bulk2[1 << 16];
        mss_config cfg = {RATE, 1, 16};

        s2 = mss_create(&cfg, fast2, sizeof fast2, bulk2, sizeof bulk2);
        mss_load_midi(s2, b.d, b.n);
        mss_start(s2, 1);
        for (int i = 0, got = 0; got < 1000; i++) {
            int n = (i % 7) + 1;

            if (got + n > 1000) {
                n = 1000 - got;
            }
            mss_render(s2, c + got, (size_t)n);
            got += n;
        }
    }
    CHECK(memcmp(a, c, sizeof a) == 0);
}

int main(void)
{
    test_basic_playback();
    test_tempo();
    test_format1_merge();
    test_running_status_and_velocity_zero();
    test_malformed();
    test_looping();
    test_stop_and_rewind();
    test_empty_clip_loops_without_hanging();
    test_polyphony_limit();
    test_percussion();
    test_percussion_ends();
    test_percussion_choke();
    test_nomem();
    test_play_tone();
    test_pitch();
    test_pitch_bend();
    test_reload_and_rewind_resets_state();
    test_pan();
    test_volume();
    test_stereo_duplicates();
    test_odd_render_sizes();

    if (failures != 0) {
        fprintf(stderr, "%d check(s) failed\n", failures);
        return 1;
    }
    puts("ok");
    return 0;
}
