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

static const uint16_t step_adj[8] = {230, 230, 230, 230, 307, 409, 512, 614};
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
    uint32_t phase = (uint32_t)v->pan * 8454144u; /* pi/2 * pan / 127 as a quarter of a turn: pan * (1 << 30) / 127 */
    int32_t g = mul_shr15(mul_shr15(level(v->vol), level(v->expr)), PCM_LEVEL);

    v->gl = mul_shr15(g, (mss_sine(phase + (1u << 30)) * 46341) >> 15); /* sqrt(2) cos */
    v->gr = mul_shr15(g, (mss_sine(phase) * 46341) >> 15);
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
        v->data = s->pcmw[slot].data;
        v->nibbles = s->pcmw[slot].nibbles;
        v->inc = s->pcmw[slot].inc;
        v->pos = 0;
        v->x = 0;
        v->step = 127;
        v->prev = v->cur = 0;
        v->ph = 65536;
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

static int32_t next_sample(pcm_voice *v)
{
    uint32_t i = v->pos++;
    int nib = (v->data[i >> 1] >> ((i & 1u) ? 4 : 0)) & 15;
    int mag = nib & 7;
    int32_t diff = (((2 * mag + 1) * v->step) >> 3);

    v->x += (nib & 8) ? -diff : diff;
    if (v->x > 32767) {
        v->x = 32767;
    } else if (v->x < -32768) {
        v->x = -32768;
    }
    v->step = (v->step * step_adj[mag]) >> 8;
    if (v->step < 127) {
        v->step = 127;
    } else if (v->step > 24576) {
        v->step = 24576;
    }
    return v->x;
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

            while (v->ph >= 65536u && v->active) {
                v->ph -= 65536u;
                v->prev = v->cur;
                if (v->pos < v->nibbles) {
                    v->cur = next_sample(v);
                } else {
                    v->cur = 0; /* one more step back to silence, then stop */
                    if (v->pos++ > v->nibbles) {
                        v->active = 0;
                    }
                }
            }
            if (!v->active) {
                break;
            }
            y = v->prev + (((v->cur - v->prev) * (int32_t)(v->ph >> 2)) >> 14);
            v->ph += v->inc;
            if (r != NULL) {
                l[t] += mul_shr15(y, v->gl);
                r[t] += mul_shr15(y, v->gr);
            } else {
                l[t] += mul_shr15(y, (v->gl + v->gr) >> 1);
            }
        }
    }
}
