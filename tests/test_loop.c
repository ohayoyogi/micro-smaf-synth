/* SPDX-License-Identifier: MIT */
#include "../src/internal.h"

#include <stdio.h>
#include <stdlib.h>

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
    render_ms(s, 300);
    CHECK(mss_finished(s));

    mss_start(s, -1);
    render_ms(s, 5000);
    CHECK(!mss_finished(s));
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
    s->cursor = s->nevents - 1; /* the End event: the next block wraps */
    s->frame = s->events[s->cursor].frame;
    s->blk_pos = MSS_BLOCK;
    mss_render(s, pcm, MSS_BLOCK);
    CHECK(s->chan[0].volume == 100); /* back to the default until the clip sets it again */
    render_ms(s, 50);
    CHECK(s->chan[0].volume == 20);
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
    test_tone_priority();
    if (failures) {
        fprintf(stderr, "%d check(s) failed\n", failures);
        return 1;
    }
    puts("test_loop: ok");
    return 0;
}
