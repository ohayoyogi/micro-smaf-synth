/* SPDX-License-Identifier: MIT */
/*
 * MMAPI tone sequences (JSR-135 ToneControl) to a time-ordered event stream.
 *
 * The sequence is a list of signed byte pairs: VERSION 1, then at most a TEMPO and a RESOLUTION, then
 * block definitions and sequence events (notes, silences, SET_VOLUME, REPEAT, PLAY_BLOCK). Notes play on
 * MIDI channel 0 with program 80, the patch mss_play_tone() uses, at velocity 127 and channel volume 127
 * for SET_VOLUME 100, so a sequence sounds like a run of mss_play_tone() calls.
 */
#include "internal.h"

#define TONE_VERSION (-2)
#define TONE_TEMPO (-3)
#define TONE_RESOLUTION (-4)
#define TONE_BLOCK_START (-5)
#define TONE_BLOCK_END (-6)
#define TONE_PLAY_BLOCK (-7)
#define TONE_SET_VOLUME (-8)
#define TONE_REPEAT (-9)
#define TONE_SILENCE (-1)

#define TONE_BLOCKS 128
#define TONE_MAX_DEPTH 8            /* nested PLAY_BLOCK levels */
#define TONE_MAX_STEPS (1u << 20)   /* notes, silences and other events processed, repeats and blocks expanded */
#define TONE_SEQ_PROGRAM 80         /* engine.c: TONE_PROGRAM */

typedef struct {
    struct mss_synth *s;
    const uint8_t *d;
    size_t n;
    uint32_t lo[TONE_BLOCKS], hi[TONE_BLOCKS]; /* byte offsets of a block's events, BLOCK_END excluded */
    uint8_t defined[TONE_BLOCKS];
    uint8_t active[TONE_BLOCKS];
    int depth;
    uint32_t steps;
    uint64_t t;   /* elapsed time in resolution units */
    uint64_t num; /* frames per resolution unit = num / den */
    uint64_t den;
} tone_ctx;

static int sb(const tone_ctx *c, size_t i)
{
    return (int)(int8_t)c->d[i];
}

/* The frame at time t, rounded to the nearest frame from the start, so that rounding does not accumulate. */
static int frame_at(const tone_ctx *c, uint32_t *out)
{
    uint64_t f = (2u * c->t * c->num + c->den) / (2u * c->den);

    if (f > 0xFFFFFFFFu) {
        return MSS_ERR_FORMAT;
    }
    *out = (uint32_t)f;
    return MSS_OK;
}

static int count_step(tone_ctx *c)
{
    return ++c->steps > TONE_MAX_STEPS ? MSS_ERR_NOMEM : MSS_OK;
}

/* One note (note >= 0) or silence (note < 0) of `dur` resolution units. */
static int tone_event(tone_ctx *c, int note, int dur)
{
    uint32_t f;
    int r;

    if ((r = count_step(c)) != MSS_OK) {
        return r;
    }
    if (note >= 0) {
        if ((r = frame_at(c, &f)) != MSS_OK || (r = mss_emit(c->s, f, EV_NOTE_ON, 0, note, 127)) != MSS_OK) {
            return r;
        }
    }
    c->t += (uint64_t)dur;
    if (note >= 0) {
        if ((r = frame_at(c, &f)) != MSS_OK || (r = mss_emit(c->s, f, EV_NOTE_OFF, 0, note, 0)) != MSS_OK) {
            return r;
        }
    } else if ((r = frame_at(c, &f)) != MSS_OK) {
        return r; /* the end time must still fit */
    }
    return MSS_OK;
}

static int is_tone(int cmd, int val)
{
    return (cmd >= 0 || cmd == TONE_SILENCE) && val >= 1;
}

static int run_block(tone_ctx *c, int id);

/*
 * Checks the sequence event at *i, inside block `cur` (-1 at the top level), and advances *i past it.
 * When play is nonzero the event is also emitted; otherwise only checked (a block being defined).
 */
static int step(tone_ctx *c, size_t *i, int cur, int play)
{
    int cmd, val, r;

    if (*i + 2 > c->n) {
        return MSS_ERR_FORMAT;
    }
    cmd = sb(c, *i);
    val = sb(c, *i + 1);
    *i += 2;
    if (cmd >= 0 || cmd == TONE_SILENCE) {
        if (val < 1) {
            return MSS_ERR_FORMAT;
        }
        return play ? tone_event(c, cmd, val) : MSS_OK;
    }
    switch (cmd) {
    case TONE_SET_VOLUME:
        if (val < 0 || val > 100) {
            return MSS_ERR_FORMAT;
        }
        if (!play) {
            return MSS_OK;
        }
        if ((r = count_step(c)) != MSS_OK) {
            return r;
        }
        {
            uint32_t f;

            if ((r = frame_at(c, &f)) != MSS_OK) {
                return r;
            }
            return mss_emit(c->s, f, EV_CC, 0, 7, (val * 127 + 50) / 100);
        }
    case TONE_REPEAT: {
        int note, dur;

        if (val < 2 || *i + 2 > c->n) {
            return MSS_ERR_FORMAT;
        }
        note = sb(c, *i);
        dur = sb(c, *i + 1);
        if (!is_tone(note, dur)) {
            return MSS_ERR_FORMAT;
        }
        *i += 2;
        for (int k = 0; play && k < val; ++k) {
            if ((r = tone_event(c, note, dur)) != MSS_OK) {
                return r;
            }
        }
        return MSS_OK;
    }
    case TONE_PLAY_BLOCK:
        if (val < 0 || !c->defined[val] || val == cur) {
            return MSS_ERR_FORMAT;
        }
        return play ? run_block(c, val) : MSS_OK;
    default:
        return MSS_ERR_FORMAT; /* a header event in the body, a stray BLOCK_START or BLOCK_END, or an unknown code */
    }
}

static int run_block(tone_ctx *c, int id)
{
    size_t i;
    int r;

    if (c->active[id] || c->depth >= TONE_MAX_DEPTH) {
        return MSS_ERR_FORMAT; /* a block that plays itself, possibly through a redefinition */
    }
    if ((r = count_step(c)) != MSS_OK) {
        return r;
    }
    c->active[id] = 1;
    ++c->depth;
    for (i = c->lo[id]; i < c->hi[id];) {
        if ((r = step(c, &i, id, 1)) != MSS_OK) {
            return r;
        }
    }
    --c->depth;
    c->active[id] = 0;
    return MSS_OK;
}

/* Records the block that starts at *i (after BLOCK_START id) and advances *i past its BLOCK_END. */
static int define_block(tone_ctx *c, size_t *i, int id)
{
    size_t lo = *i;

    c->defined[id] = 0; /* a redefinition may not refer to itself either */
    for (;;) {
        int r;

        if (*i + 2 > c->n) {
            return MSS_ERR_FORMAT; /* unterminated */
        }
        if (sb(c, *i) == TONE_BLOCK_END) {
            if (sb(c, *i + 1) != id) {
                return MSS_ERR_FORMAT;
            }
            break;
        }
        if ((r = step(c, i, id, 0)) != MSS_OK) {
            return r;
        }
    }
    c->lo[id] = (uint32_t)lo;
    c->hi[id] = (uint32_t)*i;
    c->defined[id] = 1;
    *i += 2;
    return MSS_OK;
}

static int compile(tone_ctx *c)
{
    struct mss_synth *s = c->s;
    int tempo = 30, res = 64, r;
    size_t i;
    uint32_t end;

    if (c->n < 2 || (c->n & 1u) || c->n > 0xFFFFFFF0u || sb(c, 0) != TONE_VERSION || sb(c, 1) != 1) {
        return MSS_ERR_FORMAT;
    }
    for (i = 2; i < c->n; i += 2) {
        int cmd = sb(c, i), val = sb(c, i + 1);

        if (cmd == TONE_TEMPO) {
            if (val < 5) {
                return MSS_ERR_FORMAT;
            }
            tempo = val;
        } else if (cmd == TONE_RESOLUTION) {
            if (val < 1) {
                return MSS_ERR_FORMAT;
            }
            res = val;
        } else {
            break;
        }
    }
    /* A unit is 1/res of a whole note of 4 beats at tempo*4 bpm: 240 / (res * tempo * 4) s. */
    c->num = 240u * (uint64_t)(uint32_t)s->cfg.rate_hz;
    c->den = (uint64_t)res * (uint64_t)tempo * 4u;

    if ((r = mss_emit(s, 0, EV_PROGRAM, 0, TONE_SEQ_PROGRAM, 0)) != MSS_OK ||
        (r = mss_emit(s, 0, EV_CC, 0, 7, 127)) != MSS_OK) {
        return r;
    }
    while (i < c->n) {
        if (i + 2 > c->n) {
            return MSS_ERR_FORMAT;
        }
        if (sb(c, i) == TONE_BLOCK_START) {
            int id = sb(c, i + 1);

            if (id < 0) {
                return MSS_ERR_FORMAT;
            }
            i += 2;
            if ((r = define_block(c, &i, id)) != MSS_OK) {
                return r;
            }
            continue;
        }
        if ((r = step(c, &i, -1, 1)) != MSS_OK) {
            return r;
        }
    }
    if ((r = frame_at(c, &end)) != MSS_OK || (r = mss_emit(s, end, EV_END, 0, 0, 0)) != MSS_OK) {
        return r;
    }
    s->end_frame = end;
    return MSS_OK;
}

int tone_compile(struct mss_synth *s, const uint8_t *data, size_t len)
{
    tone_ctx c;
    int r;

    s->old_fmt = 0;
    s->nevents = 0;
    s->end_frame = 0;
    s->loaded = 0;
    emb_reset(s);
    pcm_reset(s);

    c.s = s;
    c.d = data;
    c.n = len;
    c.depth = 0;
    c.steps = 0;
    c.t = 0;
    for (int k = 0; k < TONE_BLOCKS; ++k) {
        c.defined[k] = 0;
        c.active[k] = 0;
        c.lo[k] = c.hi[k] = 0;
    }
    r = compile(&c);
    if (r != MSS_OK) {
        s->nevents = 0;
        s->end_frame = 0;
        return r;
    }
    s->loaded = 1;
    return MSS_OK;
}
