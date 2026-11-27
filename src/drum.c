/* SPDX-License-Identifier: MIT */
/* Percussion: sampled hits, 4-bit ADPCM at a rate per key, rendered in blocks of MSS_BLOCK frames. */
#include "internal.h"

#include <string.h>

/* The samples of keys 35 to 81 (tools/gen_default_drums.py, packed by tools/pack_drum_pcm.py): up to three velocity
 * layers per key; a key whose layers are alike has the same offset in all three. A layer of 0 nibbles is no sound. */
const uint8_t mss_drum_pcm_data[] = {
#include "drum_pcm_data.inc"
};
const uint32_t mss_drum_pcm_idx[DRUM_KEYS][3][2] = {
#include "drum_pcm_idx.inc"
};
const uint16_t mss_drum_key_gain_q10[DRUM_KEYS] = {
    1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024,
    1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024,
    1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024, 1024};
const uint16_t mss_drum_pcm_rate_hz[DRUM_KEYS] = {
#include "drum_pcm_rate.inc"
};

void drum_reset(struct mss_synth *s)
{
    for (int i = 0; i < MSS_DRUMS; ++i) {
        s->drums[i].active = 0;
    }
}

static void choke(drum_voice *v)
{
    if (v->active && !v->choked) {
        v->choked = 1;
        v->choke_at = v->n;
    }
}

/* A free voice, or the one that has sounded longest. */
static drum_voice *alloc_drum(struct mss_synth *s)
{
    drum_voice *oldest = &s->drums[0];

    for (int i = 0; i < MSS_DRUMS; ++i) {
        if (!s->drums[i].active) {
            return &s->drums[i];
        }
        if (s->drums[i].n > oldest->n) {
            oldest = &s->drums[i];
        }
    }
    return oldest;
}

void drum_note_on(struct mss_synth *s, int key, int vel)
{
    const uint32_t rate = (uint32_t)s->cfg.rate_hz;
    const int layer = vel < 64 ? 0 : vel < 96 ? 1 : 2;
    const uint32_t nib = (key >= DRUM_FIRST_KEY && key < DRUM_FIRST_KEY + DRUM_KEYS)
                             ? s->prof->drum_idx[key - DRUM_FIRST_KEY][layer][1] : 0;
    drum_voice *v;

    if (nib == 0) {
        return;
    }
    for (int i = 0; i < MSS_DRUMS; ++i) {
        drum_voice *o = &s->drums[i];

        /* a new hit of the same key, and closed or pedal hi-hat against open hi-hat */
        if (o->key == key || ((key == 42 || key == 44) && o->key == 46)) {
            choke(o);
        }
    }
    v = alloc_drum(s);
    memset(v, 0, sizeof *v);
    v->active = 1;
    v->key = (uint8_t)key;
    v->pd = s->prof->drum_pcm + s->prof->drum_idx[key - DRUM_FIRST_KEY][layer][0];
    v->pnib = nib;
    v->pinc = (uint32_t)(((uint64_t)s->prof->drum_rate_hz[key - DRUM_FIRST_KEY] << 16) / rate);
    v->pph = 65536u;
    v->pstep = 127;
    v->vel_gain = s->old_fmt ? engine_drum_vel_gain(s, vel) : s->prof->drum_vel_gain[vel & 127];
    v->end_n = (uint32_t)(((uint64_t)nib * rate) / s->prof->drum_rate_hz[key - DRUM_FIRST_KEY]) + 2;
    v->ramp_n = rate / 500u;
    if (v->ramp_n == 0) {
        v->ramp_n = 1;
    }
}

/* The level at frame f for the final ramp and for a choke, Q15. */
static uint32_t fade_at(const drum_voice *v, uint32_t f)
{
    uint32_t g = 32768u;

    if (f >= v->end_n) {
        return 0;
    }
    if (v->end_n - f < v->ramp_n) {
        g = (uint32_t)(((uint64_t)g * (v->end_n - f)) / v->ramp_n);
    }
    if (v->choked) {
        uint32_t k = f - v->choke_at;

        if (k >= v->ramp_n) {
            return 0;
        }
        g = (uint32_t)(((uint64_t)g * (v->ramp_n - k)) / v->ramp_n);
    }
    return g;
}

static const uint16_t pcm_step_adj[8] = {230, 230, 230, 230, 307, 409, 512, 614};

static int32_t pcm_next(drum_voice *v)
{
    uint32_t i = v->ppos++;
    int nib = (v->pd[i >> 1] >> ((i & 1u) ? 4 : 0)) & 15;
    int mag = nib & 7;
    int32_t diff = ((2 * mag + 1) * v->pstep) >> 3;

    v->px += (nib & 8) ? -diff : diff;
    v->px = v->px > 32767 ? 32767 : v->px < -32768 ? -32768 : v->px;
    v->pstep = (v->pstep * pcm_step_adj[mag]) >> 8;
    v->pstep = v->pstep < 127 ? 127 : v->pstep > 24576 ? 24576 : v->pstep;
    return v->px;
}

MSS_HOT static void render_pcm_drum(drum_voice *v, const mss_profile *prof, int32_t *acc, uint32_t chan_gain)
{
    const int32_t amp = (int32_t)(((uint64_t)(((v->vel_gain >> 1) * chan_gain) >> 14) * prof->drum_gain_q12) >> 13);
    const int32_t kg = (int32_t)prof->drum_key_gain_q10[v->key - DRUM_FIRST_KEY];
    const int32_t clip = prof->drum_clip;
    int32_t f = (int32_t)fade_at(v, v->n);
    const int32_t df = ((int32_t)fade_at(v, v->n + MSS_BLOCK) - f) / MSS_BLOCK;

    for (int t = 0; t < MSS_BLOCK; ++t) {
        int32_t y, x;

        while (v->pph >= 65536u) {
            v->pph -= 65536u;
            v->pprev = v->pcur;
            v->pcur = v->ppos < v->pnib ? pcm_next(v) : 0;
            if (v->ppos >= v->pnib) {
                v->ppos = v->pnib;
            }
        }
        y = v->pprev + (((v->pcur - v->pprev) * (int32_t)(v->pph >> 2)) >> 14);
        v->pph += v->pinc;
        x = (y * kg) >> 10;
        x = x > clip ? clip : x < -clip ? -clip : x;
        x = mul_shr15(x, f);
        f += df;
        acc[t] += mul_shr15(x, amp) * 2;
    }
    v->n += MSS_BLOCK;
    if (v->n >= v->end_n || (v->choked && v->n - v->choke_at >= v->ramp_n)) {
        v->active = 0;
    }
}

MSS_HOT void drum_block(struct mss_synth *s, int32_t acc[MSS_BLOCK])
{
    for (int i = 0; i < MSS_DRUMS; ++i) {
        if (s->drums[i].active) {
            render_pcm_drum(&s->drums[i], s->prof, acc, s->chan[9].gain);
        }
    }
}
