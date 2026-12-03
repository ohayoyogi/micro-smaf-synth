/* SPDX-License-Identifier: MIT */
/*
 * The PCM Audio Track of a SMAF file: 4-bit ADPCM waves played on up to four audio channels.
 * The wave type fields are from the SMAF specification (version 3.05). The ADPCM is the widely published
 * Yamaha 4-bit scheme (step table 230 230 230 230 307 409 512 614 over 256, step range 127..24576, low nibble first);
 * the playback level is a design value (docs/provenance.md).
 */
#include "internal.h"

#include <string.h>

#define PCM_LEVEL 24576 /* Q15 */

MSS_DATA const uint16_t mss_adpcm_step_adj[8] = {230, 230, 230, 230, 307, 409, 512, 614};
static const uint16_t rate_hz[5] = {4000, 8000, 11025, 22050, 44100};

void pcm_reset(struct mss_synth *s)
{
    s->npcm = 0;
    s->event_cap = s->event_cap_full;
    s->pcm_tail = (uint8_t *)s->bulk + s->bulk_size;
    pcm_stop(s);
}

int pcm_slot(const struct mss_synth *s, int id)
{
    for (int i = 0; i < s->npcm; ++i) {
        if (s->pcm_id[i] == id) {
            return i;
        }
    }
    return -1;
}

void pcm_add_rate(struct mss_synth *s, int id, uint32_t hz, const uint8_t *data, size_t len)
{
    uint8_t *dst;

    if (s->npcm >= MSS_PCM_WAVES || len == 0 || hz == 0 || pcm_slot(s, id) >= 0) {
        return;
    }
    if (len > (size_t)(s->pcm_tail - (uint8_t *)s->events) ||
        (size_t)(s->pcm_tail - len - (uint8_t *)s->events) / sizeof(mss_event) < 2) {
        return;
    }
    dst = s->pcm_tail - len;
    memcpy(dst, data, len);
    s->pcm_tail = dst;
    s->event_cap = (size_t)(dst - (uint8_t *)s->events) / sizeof(mss_event);
    s->pcmw[s->npcm].data = dst;
    s->pcmw[s->npcm].nibbles = (uint32_t)len * 2u;
    s->pcmw[s->npcm].inc = (uint32_t)(((uint64_t)hz << 16) / (uint32_t)s->cfg.rate_hz);
    s->pcm_id[s->npcm] = (uint8_t)id;
    ++s->npcm;
}

void pcm_add(struct mss_synth *s, int id, int wt0, int wt1, const uint8_t *data, size_t len)
{
    int fmt = (wt0 >> 4) & 7, freq = wt0 & 7;

    if ((wt0 & 0x80) || fmt != 1 || (wt1 & 0xF0) != 0 || freq > 4) {
        return;
    }
    pcm_add_rate(s, id, rate_hz[freq], data, len);
}

void pcm_stop(struct mss_synth *s)
{
    for (int i = 0; i < MSS_PCM_VOICES; ++i) {
        pcm_voice *v = &s->pcmv[i];

        v->active = 0;
        v->vol = 100;
        v->expr = 127;
        v->pan = 64;
    }
}

/* (v / 127)^2 in Q15 */
static int32_t level(int v)
{
    return (int32_t)(((uint32_t)v * (uint32_t)v * 32768u) / (127u * 127u));
}

static void set_gain(pcm_voice *v)
{
    int32_t g = mul_shr15(mul_shr15(level(v->vol), level(v->expr)), PCM_LEVEL);
    int32_t pl, pr;

    mss_pan_gains(v->pan, &pl, &pr);
    v->gl = mul_shr15(g, pl);
    v->gr = mul_shr15(g, pr);
}

void pcm_dispatch(struct mss_synth *s, const mss_event *e)
{
    pcm_voice *v = &s->pcmv[e->ch & (MSS_PCM_VOICES - 1)];

    switch (e->type) {
    case EV_WAVE: {
        int slot = (int)e->a - 1;

        if (slot < 0 || slot >= s->npcm) {
            break;
        }
        adpcm_init(&v->adpcm, s->pcmw[slot].data, s->pcmw[slot].nibbles, s->pcmw[slot].inc);
        v->active = 1;
        set_gain(v);
        break;
    }
    case EV_WAVE_OFF:
        v->active = 0;
        break;
    case EV_PCM_CTL:
        if (e->a == 7) {
            v->vol = e->b;
        } else if (e->a == 10) {
            v->pan = e->b;
        } else if (e->a == 11) {
            v->expr = e->b;
        }
        set_gain(v);
        break;
    default:
        break;
    }
}

MSS_HOT void pcm_block(struct mss_synth *s, int32_t l[MSS_BLOCK], int32_t *r)
{
    for (int i = 0; i < MSS_PCM_VOICES; ++i) {
        pcm_voice *v = &s->pcmv[i];

        if (!v->active) {
            continue;
        }
        for (int t = 0; t < MSS_BLOCK; ++t) {
            int32_t y;

            if (!adpcm_step(&v->adpcm, &y)) {
                v->active = 0;
                break;
            }
            if (r != NULL) {
                l[t] += mul_shr15(y, v->gl);
                r[t] += mul_shr15(y, v->gr);
            } else {
                l[t] += mul_shr15(y, (v->gl + v->gr) >> 1);
            }
        }
    }
}
