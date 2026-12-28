/* SPDX-License-Identifier: MIT */
#include "../src/internal.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int failures;

#define CHECK(cond)                                                          \
    do {                                                                     \
        if (!(cond)) {                                                       \
            fprintf(stderr, "test_loop.c:%d: check failed: %s\n", __LINE__, #cond); \
            ++failures;                                                      \
        }                                                                    \
    } while (0)

#define RATE 22050

static _Alignas(8) unsigned char fast_mem[16384];
static _Alignas(8) unsigned char bulk_mem[1 << 16];
static int16_t pcm[RATE];

/* Format 0 SMF at 96 ppq, 120 bpm: channel 0 volume, a note held for 1 s, then the end. */
static size_t build(unsigned char *smf)
{
    static const unsigned char body[] = {
        0x00, 0xB0, 0x07, 20,         /* volume 20 at tick 0 */
        0x00, 0x90, 60, 100,          /* note on */
        0x81, 0x40, 0x80, 60, 0,      /* note off after 192 ticks (1 s) */
        0x00, 0xFF, 0x2F, 0x00,
    };
    static const unsigned char hdr[] = {'M', 'T', 'h', 'd', 0, 0, 0, 6, 0, 0, 0, 1, 0, 96,
                                        'M', 'T', 'r', 'k', 0, 0, 0, sizeof body};
    size_t n = 0;

    for (size_t i = 0; i < sizeof hdr; ++i) {
        smf[n++] = hdr[i];
    }
    for (size_t i = 0; i < sizeof body; ++i) {
        smf[n++] = body[i];
    }
    return n;
}

static void render_ms(mss_synth *s, int ms)
{
    long left = (long)ms * RATE / 1000;

    while (left > 0) {
        size_t n = left > RATE ? RATE : (size_t)left;

        mss_render(s, pcm, n);
        left -= (long)n;
    }
}

static void test_loop_count(void)
{
    unsigned char smf[64];
    mss_config cfg = {RATE, 1, 16};
    mss_synth *s = mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem);
    size_t n = build(smf);
    long d;

    CHECK(mss_load_midi(s, smf, n) == MSS_OK);
    d = mss_duration_ms(s);
    CHECK(d == 1000);
    mss_start(s, 3);
    render_ms(s, 2900);
    CHECK(!mss_finished(s));
    CHECK(mss_passes(s) == 2);
    render_ms(s, 300);
    CHECK(mss_finished(s));
    CHECK(mss_passes(s) == 3);

    mss_start(s, -1);
    render_ms(s, 5050);
    CHECK(!mss_finished(s));
    CHECK(mss_passes(s) == 8); /* it keeps counting over a new start */
    mss_stop(s);
    render_ms(s, 100);
    CHECK(mss_finished(s) == 0); /* stop is not the end of the clip */
}

static void test_loop_resets_channels(void)
{
    unsigned char smf[64];
    mss_config cfg = {RATE, 1, 16};
    mss_synth *s = mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem);

    CHECK(mss_load_midi(s, smf, build(smf)) == MSS_OK);
    mss_start(s, -1);
    render_ms(s, 500);
    CHECK(s->chan[0].volume == 20);
    s->chan[0].volume = 99;
    s->chan[1].volume = 99; /* a channel the clip never sets */
    s->cursor = s->nevents - 1; /* the End event: the next block wraps */
    s->frame = s->events[s->cursor].frame;
    s->blk_pos = MSS_BLOCK;
    mss_render(s, pcm, MSS_BLOCK);
    CHECK(s->chan[1].volume == 100); /* back to the default */
    CHECK(s->chan[0].volume == 20);  /* the first events of the new pass are in the block of the wrap */
}

/* 96 ppq, 120 bpm: a tick is 5.2 ms. The end of the clip is on a block border at 24 kHz. */
#define SEAM_RATE 24000
#define SEAM_FRAMES 24000 /* 192 ticks */
static int16_t once[SEAM_FRAMES * 2 * 2], again[SEAM_FRAMES * 2 * 2];

static mss_synth *stereo(const unsigned char *body, size_t len)
{
    static const unsigned char hdr[] = {'M', 'T', 'h', 'd', 0, 0, 0, 6, 0, 0, 0, 1, 0, 96, 'M', 'T', 'r', 'k', 0, 0, 0};
    unsigned char smf[256];
    mss_config cfg = {SEAM_RATE, 2, 16};
    mss_synth *s = mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem);

    memcpy(smf, hdr, sizeof hdr);
    smf[sizeof hdr] = (unsigned char)len;
    memcpy(smf + sizeof hdr + 1, body, len);
    CHECK(s != NULL && mss_load_midi(s, smf, sizeof hdr + 1 + len) == MSS_OK);
    return s;
}

/* The clip ends on a ringing note and drum with other levels, pan and bend than it starts with, and its own first
 * note comes later: until then a new pass has to sound exactly like the end of a clip that is played once. */
static void test_tail_rings_through_the_seam(void)
{
    static const unsigned char body[] = {
        0x00, 0xC0, 11, 0x00, 0xB0, 7, 127, 0x00, 0xB0, 10, 0, 0x00, 0xE0, 0, 64, 0x00, 0xB9, 7, 127,
        0x60, 0x90, 60, 100, 0x18, 0x80, 60, 0, /* 96..120 */
        0x00, 0xB0, 7, 60, 0x00, 0xB0, 10, 100, 0x00, 0xE0, 0, 96, 0x00, 0xB9, 7, 50,
        0x30, 0x90, 72, 110, 0x12, 0x99, 49, 110, /* 168, 186 */
        0x06, 0x80, 72, 0, 0x00, 0xFF, 0x2F, 0x00, /* 192 */
    };
    const size_t quiet = SEAM_FRAMES / 2 - MSS_BLOCK; /* the first note of the clip is at tick 96 */
    int peak = 0;
    mss_synth *s = stereo(body, sizeof body);

    mss_start(s, 1);
    mss_render(s, once, SEAM_FRAMES + quiet);
    for (size_t i = SEAM_FRAMES * 2; i < (SEAM_FRAMES + quiet) * 2; ++i) {
        peak = abs(once[i]) > peak ? abs(once[i]) : peak;
    }
    CHECK(peak > 500); /* there is a tail */

    s = stereo(body, sizeof body);
    mss_start(s, -1);
    mss_render(s, again, SEAM_FRAMES + quiet);
    CHECK(memcmp(once, again, (SEAM_FRAMES + quiet) * 4) == 0);

    for (int rewind = 0; rewind < 2; ++rewind) { /* a player that starts the clip again itself, 20 ms late */
        const size_t late = SEAM_RATE / 50 / MSS_BLOCK * MSS_BLOCK;

        s = stereo(body, sizeof body);
        mss_start(s, 1);
        mss_render(s, again, SEAM_FRAMES + MSS_BLOCK);
        CHECK(mss_finished(s));
        if (rewind) {
            mss_rewind(s);
        }
        mss_render(s, again + (SEAM_FRAMES + MSS_BLOCK) * 2, late);
        mss_start(s, 1);
        mss_render(s, again + (SEAM_FRAMES + MSS_BLOCK + late) * 2, quiet - MSS_BLOCK - late);
        CHECK(memcmp(once, again, (SEAM_FRAMES + quiet) * 4) == 0);
    }
}

/* Nothing rings at the end: every pass is the same, sample by sample, from the first note on. */
static void test_passes_are_identical(void)
{
    static const unsigned char body[] = {
        0x00, 0xB0, 7, 90, 0x00, 0x90, 60, 100, 0x00, 0x99, 42, 100, 0x0C, 0x80, 60, 0,
        0x60, 0xB0, 120, 0, 0x54, 0xFF, 0x2F, 0x00, /* all sound off at 108, the end at 192 */
    };
    mss_synth *s = stereo(body, sizeof body);
    int silent = 1;

    mss_start(s, -1);
    mss_render(s, once, SEAM_FRAMES);
    mss_render(s, again, SEAM_FRAMES);
    for (size_t i = SEAM_FRAMES * 2 - 64; i < SEAM_FRAMES * 2; ++i) {
        silent = silent && once[i] == 0;
    }
    CHECK(silent);
    CHECK(memcmp(once, again, SEAM_FRAMES * 4) == 0);
}

static void test_tone_priority(void)
{
    mss_config cfg = {RATE, 1, 2};
    mss_synth *s = mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem);
    mss_event on = {0, EV_NOTE_ON, 0, 60, 100};
    int tones = 0;

    mss_play_tone(s, 72, 5000, 1); /* the quietest voice, so loudness alone would pick it */
    mss_render(s, pcm, 64);
    for (int i = 0; i < 4; ++i) {
        on.a = (uint8_t)(50 + i);
        engine_dispatch(s, &on); /* more song notes than free voices */
        mss_render(s, pcm, 64);
    }
    for (int i = 0; i < s->nvoices; ++i) {
        if (s->voices[i].active && s->voices[i].ch == MSS_TONE_CH) {
            ++tones;
        }
    }
    CHECK(tones == 1);
}

int main(void)
{
    test_loop_count();
    test_loop_resets_channels();
    test_tail_rings_through_the_seam();
    test_passes_are_identical();
    test_tone_priority();
    if (failures) {
        fprintf(stderr, "%d check(s) failed\n", failures);
        return 1;
    }
    puts("test_loop: ok");
    return 0;
}
