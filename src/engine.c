/* SPDX-License-Identifier: MIT */
/* FM voices, channel state, voice allocation and block rendering. */
#include "internal.h"

#include <string.h>

#define TONE_PROGRAM 80

/* ---- setup ---- */

uint16_t mss_coef_q15(uint32_t block_us, uint32_t tau)
{
    uint64_t x, k;

    if (tau == 0) {
        return 0;
    }
    x = ((uint64_t)block_us << 15) / tau;
    k = (2u * x << 15) / (65536u + x); /* 2x / (2 + x), a close match to 1 - exp(-x) */
    return (uint16_t)(k > 32767u ? 32767u : k);
}

/* The same coefficient in Q20, at most 2^20 (the whole envelope in one block); fall() handles values above 2^17. */
static uint32_t coef_q20(uint32_t block_us, uint32_t tau)
{
    uint64_t x, k;

    if (tau == 0) {
        return 0;
    }
    x = ((uint64_t)block_us << 20) / tau;
    k = (2u * x << 20) / ((2u << 20) + x);
    return (uint32_t)(k > (1u << 20) ? (1u << 20) : (k ? k : 1u));
}

void engine_init(struct mss_synth *s)
{
    uint32_t block_us = (uint32_t)(((uint64_t)MSS_BLOCK * 1000000u) / (uint32_t)s->cfg.rate_hz);

    for (int i = 0; i < 32; ++i) {
        s->k_dec[i] = coef_q20(block_us, s->prof->dec_us[i]);
        if (s->prof->atk_us[i]) {
            uint64_t step = ((uint64_t)block_us << 19) / s->prof->atk_us[i]; /* the ramp's share per block, Q19 */

            s->k_atk[i] = (uint32_t)(step > 32768u * 16u ? 32768u * 16u : (step ? step : 1u));
        } else {
            s->k_atk[i] = 0;
        }
    }
    for (int n = 0; n < 128; ++n) {
        s->inc_tbl[n] = (uint32_t)((((uint64_t)mss_note_hz_q8[n] * s->prof->pitch_q16) << 8) / (uint32_t)s->cfg.rate_hz);
    }
    for (int i = 0; i < 4; ++i) {
        s->lfo_inc[i] = (uint32_t)(((uint64_t)s->prof->lfo_hz_q8[i] * MSS_BLOCK << 24) / (uint32_t)s->cfg.rate_hz);
    }
    s->master_gain = 32767;
    s->limiter_gain = 32768;
    s->blk_pos = MSS_BLOCK;
    engine_reset(s);
}

static uint16_t channel_gain(const channel *c)
{
    uint32_t v = ((uint32_t)c->volume * c->volume * 32768u) / (127u * 127u);
    uint32_t e = ((uint32_t)c->expression * c->expression * 32768u) / (127u * 127u);
    uint32_t g = (v * e) >> 15;
    return (uint16_t)(g > 32767u ? 32767u : g);
}

/*
 * The master volume (the Exclusive 43 79 vv 7F 00 mm, vv = 06 in the old class and 07 in the others) scales FM and
 * drums by (mm / 100)^2, so 100 leaves the level as the profile has it. Until the Exclusive has arrived the master is
 * 100, and in the old class (when the profile gives it laws of its own, old_master) it is old_master.
 */
#define MASTER_UNITY 100

/* The old class plays by laws of its own when the profile says so. */
int engine_old_laws(const struct mss_synth *s)
{
    return s->old_fmt && s->prof->old_master != 0;
}

static uint32_t master_value(const struct mss_synth *s)
{
    if (s->master_set) {
        return s->master_v;
    }
    return engine_old_laws(s) ? s->prof->old_master : MASTER_UNITY;
}

/* Q12 FM gain from the master volume. */
uint32_t engine_fm_master_gain(const struct mss_synth *s)
{
    uint32_t m = master_value(s);

    return (m * m * 4096u + 5000u) / 10000u;
}

/*
 * Velocity gain of a drum hit, Q15, with the master volume in it.
 * Other classes: the velocity curve of the profile times the master factor.
 * Old class: the gain is linear in the velocity and saturates, min(1, headroom * v * m^2) with v = velocity / 127
 * and m = master / 127, times a ceiling that is a fraction of the profile's gain at velocity 100.
 */
uint32_t engine_drum_vel_gain(const struct mss_synth *s, int vel)
{
    uint32_t m = master_value(s);

    if (!engine_old_laws(s)) {
        return (uint32_t)(((uint64_t)s->prof->drum_vel_gain[vel & 127] * m * m) / (MASTER_UNITY * MASTER_UNITY));
    }
    {
        uint64_t x = (((uint64_t)s->prof->old_drum_headroom_q8 * (uint32_t)(vel & 127) * m * m) << 7) / (127ull * 127ull * 127ull);
        uint64_t ceiling = ((uint64_t)s->prof->drum_vel_gain[100] * s->prof->old_drum_ceiling_q15) >> 15;

        return (uint32_t)((ceiling * (x > 32768u ? 32768u : x)) >> 15);
    }
}

void engine_reset_channels(struct mss_synth *s)
{
    s->master_set = 0;
    s->master_v = 0;
    for (int i = 0; i < MSS_CHANNELS; ++i) {
        channel *c = &s->chan[i];

        c->program = 0;
        c->emb = 0;
        c->drum_lsb = 0;
        c->volume = 100;
        c->expression = 127;
        c->sustain = 0;
        c->pan = 64;
        c->gain = channel_gain(c);
        c->bend = 0;
        c->bend_range = 200;
        c->rpn_msb = c->rpn_lsb = 127;
    }
    s->chan[MSS_TONE_CH].program = TONE_PROGRAM;
    s->chan[MSS_TONE_CH].volume = 127;
    s->chan[MSS_TONE_CH].gain = channel_gain(&s->chan[MSS_TONE_CH]);
}

/*
 * The clip starts over: the channels go back to their defaults, and what still rings from the pass before keeps the
 * level, the pan and the pitch it had, whatever the clip sets up at its start.
 */
void engine_new_pass(struct mss_synth *s)
{
    for (int i = 0; i < s->nvoices; ++i) {
        voice *v = &s->voices[i];

        if (v->active && !v->tail && v->ch != MSS_TONE_CH) {
            v->tail = 1;
            v->tail_gain = s->chan[v->ch].gain;
            v->tail_pan = s->chan[v->ch].pan;
        }
    }
    for (int i = 0; i < MSS_DRUMS; ++i) {
        drum_voice *d = &s->drums[i];

        if (d->active && !d->tail) {
            d->tail = 1;
            d->tail_gain = s->chan[9].gain;
        }
    }
    engine_reset_channels(s);
}

void engine_reset(struct mss_synth *s)
{
    for (int i = 0; i < s->nvoices; ++i) {
        s->voices[i].active = 0;
    }
    drum_reset(s);
    pcm_stop(s);
    s->limiter_gain = 32768;
    engine_reset_channels(s);
}

/* ---- patches ---- */

int engine_patch_valid(const mss_patch *p)
{
    if (p == NULL || (p->n_ops != 2 && p->n_ops != 4) || p->fb > 7 || p->fb2 > 7 || p->lfo > 3 || p->trim > 0 || p->trim < -96) {
        return 0;
    }
    if (p->alg > (p->n_ops == 2 ? 1 : 5)) {
        return 0;
    }
    for (int i = 0; i < p->n_ops; ++i) {
        const mss_op *o = &p->op[i];

        if (o->multi > 15 || o->tl > 63 || o->ar > 15 || o->dr > 15 || o->sr > 15 || o->rr > 15 ||
            o->sl > 15 || o->ksl > 3 || o->ksr > 1 || o->wave > 31 || o->dt > 7 || o->vib > 1 ||
            o->am > 4) {
            return 0;
        }
    }
    return 1;
}

static mss_op op_of(int ar, int dr, int sr, int rr, int sl, int tl, int multi)
{
    mss_op o;

    memset(&o, 0, sizeof o);
    o.ar = (uint8_t)ar;
    o.dr = (uint8_t)dr;
    o.sr = (uint8_t)sr;
    o.rr = (uint8_t)rr;
    o.sl = (uint8_t)sl;
    o.tl = (uint8_t)tl;
    o.multi = (uint8_t)multi;
    return o;
}

/* A plain family-by-family patch so that a clip is audible without a patch set. */
void engine_default_patch(mss_patch *p, int program)
{
    int family = (program >> 3) & 15;

    memset(p, 0, sizeof *p);
    p->n_ops = 2;
    switch (family) {
    case 0: case 1: case 3: /* piano, chromatic percussion, guitar */
        p->alg = 0;
        p->fb = 0;
        p->op[0] = op_of(15, 8, 4, 6, 8, 38, 2);
        p->op[1] = op_of(15, 5, 2, 7, 4, 0, 1);
        break;
    case 2: /* organ */
        p->alg = 1;
        p->op[0] = op_of(14, 0, 0, 8, 0, 6, 1);
        p->op[1] = op_of(14, 0, 0, 8, 0, 3, 2);
        break;
    case 4: /* bass */
        p->alg = 0;
        p->fb = 3;
        p->op[0] = op_of(15, 9, 5, 8, 6, 35, 1);
        p->op[1] = op_of(15, 6, 3, 8, 3, 0, 1);
        break;
    case 5: case 6: case 11: case 12: /* strings, ensemble, synth pad */
        p->alg = 0;
        p->fb = 1;
        p->op[0] = op_of(8, 4, 0, 5, 3, 41, 1);
        p->op[1] = op_of(7, 4, 0, 5, 1, 1, 1);
        break;
    case 7: case 8: case 9: case 10: /* brass, reed, pipe, synth lead */
        p->alg = 0;
        p->fb = 4;
        p->op[0] = op_of(12, 5, 0, 7, 3, 36, 1);
        p->op[1] = op_of(12, 4, 0, 7, 1, 0, 1);
        break;
    default: /* the rest */
        p->alg = 0;
        p->fb = 2;
        p->op[0] = op_of(13, 6, 3, 7, 5, 39, 2);
        p->op[1] = op_of(14, 5, 2, 7, 3, 0, 1);
        break;
    }
}

static int is_carrier(const mss_patch *p, int i)
{
    if (p->n_ops == 2) {
        return p->alg == 1 || i == 1;
    }
    switch (p->alg) {
    case 0: return 1;
    case 1: case 2: return i == 3;
    case 3: return i == 1 || i == 3;
    case 4: return i == 0 || i == 3;
    default: return i != 1;
    }
}

/* ---- voices ---- */

static uint32_t isqrt32(uint32_t x)
{
    uint32_t r = 0, bit = 1u << 30;

    while (bit > x) {
        bit >>= 2;
    }
    while (bit != 0) {
        if (x >= r + bit) {
            x -= r + bit;
            r = (r >> 1) + bit;
        } else {
            r >>= 1;
        }
        bit >>= 2;
    }
    return r;
}

/* The velocity gain of an FM note: the curve of the profile; in the old class its square root (a curve that is a
 * square becomes linear). */
static uint16_t level_gain(const struct mss_synth *s, int level)
{
    uint32_t g = s->prof->vel_gain[level];

    return engine_old_laws(s) ? (uint16_t)isqrt32(g << 15) : (uint16_t)g;
}

static int voice_loudness(const voice *v)
{
    int m = 0;

    for (int i = 0; i < v->patch->n_ops; ++i) {
        if (is_carrier(v->patch, i) && v->op[i].env > m) {
            m = v->op[i].env;
        }
    }
    return (m * v->vel_gain) >> 15;
}

static voice *alloc_voice(struct mss_synth *s)
{
    voice *best = NULL;
    int best_key = 0;

    for (int i = 0; i < s->nvoices; ++i) {
        if (!s->voices[i].active) {
            return &s->voices[i];
        }
    }
    /* Steal the quietest voice; released ones first. */
    for (int i = 0; i < s->nvoices; ++i) {
        voice *v = &s->voices[i];
        /* a tone from mss_play_tone() outranks any song voice, a held voice outranks a released one */
        int key = voice_loudness(v) + (v->released ? 0 : 65536) + (v->ch == MSS_TONE_CH ? 1 << 20 : 0);

        if (best == NULL || key < best_key) {
            best = v;
            best_key = key;
        }
    }
    return best;
}

/* Rate index with key-rate scaling: a rate with KSR set is raised by one step for every ksr_span notes above ksr_base. */
static int rate_index(const mss_profile *prof, int rate, int ksr, int note)
{
    int r = rate + (ksr && note > prof->ksr_base ? (note - prof->ksr_base) / prof->ksr_span : 0);

    if (rate == 0) {
        return 0;
    }
    return r > 31 ? 31 : r;
}

/* 2^(trim/24) in Q15 for trim in -96..0 (0.25 dB steps). */
static uint32_t trim_gain(int trim)
{
    int n = -trim;

    return (uint32_t)mss_trim_frac[n % 24] >> (n / 24);
}

/* Phase increment of an operator at the channel's current pitch bend. */
static uint32_t op_inc(const struct mss_synth *s, const channel *c, int pitch, const mss_op *o)
{
    uint32_t mul2 = o->multi ? (uint32_t)o->multi * 2u : 1u; /* in units of half a multiple */
    uint32_t d = s->prof->dt_q20[o->dt & 3];
    int32_t cents = ((int32_t)c->bend * (int32_t)c->bend_range) / 8192;
    int32_t semi = cents >= 0 ? cents / 100 : -((-cents + 99) / 100);
    int32_t rem = cents - semi * 100;
    int p = pitch + (int)semi;
    uint64_t inc, delta;

    p = p < 0 ? 0 : (p > 127 ? 127 : p);
    inc = ((uint64_t)s->inc_tbl[p] * mss_bend_frac[rem]) >> 15;
    inc = (inc * mul2) >> 1;
    delta = (inc * d) >> 20;
    if (o->dt >= 5) {
        inc -= delta;
    } else {
        inc += delta;
    }
    return (uint32_t)inc;
}

static void start_voice(struct mss_synth *s, int ch, int note, int vel, uint32_t tone_frames, int emb)
{
    voice *v;
    const mss_patch *p;
    int pitch = note;

    p = &s->patches[s->chan[ch].program];
    if (emb != 0) {
        p = &s->emb[emb - 1].patch;
        pitch += s->emb[emb - 1].shift;
        pitch = pitch < 0 ? 0 : (pitch > 127 ? 127 : pitch);
    }
    v = alloc_voice(s);
    if (v == NULL) {
        return;
    }
    memset(v, 0, sizeof *v);
    v->patch = p;
    v->active = 1;
    for (int i = 0; i < 4; ++i) {
        v->lfo_g[i] = 32768;
    }
    v->ch = (uint8_t)ch;
    v->note = (uint8_t)note;
    v->pitch = (uint8_t)pitch;
    v->tone_left = tone_frames;
    v->vel_gain = (uint16_t)(((uint32_t)level_gain(s, vel) * trim_gain(p->trim)) >> 15);
    if (emb != 0) {
        v->vel_gain = (uint16_t)(((uint32_t)v->vel_gain * s->prof->emb_gain_q14) >> 14);
    }
    for (int i = 0; i < p->n_ops; ++i) {
        v->cmask |= (uint8_t)(is_carrier(p, i) << i);
    }
    for (int i = 0; i < p->n_ops; ++i) {
        const mss_op *o = &p->op[i];
        op_state *os = &v->op[i];

        os->inc = op_inc(s, &s->chan[ch], pitch, o);
        int tl = o->tl;

        if (o->ksl) {
            tl += s->prof->ksl_att[o->ksl - 1][pitch];
            tl = tl > 63 ? 63 : tl;
        }
        os->gain = mss_tl_gain[tl];
        os->ka = s->k_atk[rate_index(s->prof, o->ar, o->ksr, pitch)];
        os->kd = s->k_dec[rate_index(s->prof, o->dr, o->ksr, pitch)];
        os->ks = s->k_dec[rate_index(s->prof, o->sr, o->ksr, pitch)];
        os->kr = s->k_dec[rate_index(s->prof, o->rr, o->ksr, pitch)];
        os->stage = ST_ATTACK;
    }
}

static void release_voice(voice *v)
{
    v->released = 1;
    v->held = 0;
    for (int i = 0; i < v->patch->n_ops; ++i) {
        if (v->op[i].stage != ST_OFF) {
            v->op[i].stage = ST_RELEASE;
            v->op[i].frac = 0;
        }
    }
}

void engine_release_all(struct mss_synth *s)
{
    for (int i = 0; i < s->nvoices; ++i) {
        if (s->voices[i].active && !s->voices[i].released) {
            release_voice(&s->voices[i]);
        }
    }
}

static void note_on(struct mss_synth *s, int ch, int note, int vel)
{
    int emb = s->chan[ch].emb;

    if (s->chan[ch].drum_lsb != 0) {
        for (int i = s->nemb - 1; i >= 0; --i) {
            const emb_voice *e = &s->emb[i];

            if (e->msb == 125 && e->lsb == s->chan[ch].drum_lsb - 1 && e->drumkey == note) {
                emb = i + 1;
                break;
            }
        }
    }
    if (ch == 9 && emb == 0) {
        drum_note_on(s, note, vel);
        return;
    }
    start_voice(s, ch, note, vel, 0, emb);
}

static void note_off(struct mss_synth *s, int ch, int note)
{
    for (int i = 0; i < s->nvoices; ++i) {
        voice *v = &s->voices[i];

        if (v->active && !v->released && v->ch == ch && v->note == note && v->tone_left == 0) {
            if (s->chan[ch].sustain) {
                v->held = 1;
            } else {
                release_voice(v);
            }
        }
    }
}

static void retune(struct mss_synth *s, int ch)
{
    const channel *c = &s->chan[ch];

    for (int i = 0; i < s->nvoices; ++i) {
        voice *v = &s->voices[i];

        if (v->active && !v->tail && v->ch == ch) {
            for (int k = 0; k < v->patch->n_ops; ++k) {
                v->op[k].inc = op_inc(s, c, v->pitch, &v->patch->op[k]);
            }
        }
    }
}

static void control(struct mss_synth *s, int ch, int ctl, int val)
{
    channel *c = &s->chan[ch];

    switch (ctl) {
    case 6: /* data entry MSB: RPN 0 is the pitch-bend range in semitones */
        if (c->rpn_msb == 0 && c->rpn_lsb == 0) {
            int range = (val > 24 ? 24 : val) * 100 + c->bend_range % 100;

            c->bend_range = (uint16_t)(range > 2400 ? 2400 : range);
            retune(s, ch);
        }
        break;
    case 38: /* data entry LSB: cents */
        if (c->rpn_msb == 0 && c->rpn_lsb == 0 && c->bend_range < 2400) {
            c->bend_range = (uint16_t)(c->bend_range / 100 * 100 + (val > 99 ? 99 : val));
            retune(s, ch);
        }
        break;
    case 100:
        c->rpn_lsb = (uint8_t)val;
        break;
    case 101:
        c->rpn_msb = (uint8_t)val;
        break;
    case 7:
        c->volume = (uint8_t)val;
        c->gain = channel_gain(c);
        break;
    case 10:
        c->pan = (uint8_t)val;
        break;
    case 11:
        c->expression = (uint8_t)val;
        c->gain = channel_gain(c);
        break;
    case 64:
        c->sustain = val >= 64;
        if (!c->sustain) {
            for (int i = 0; i < s->nvoices; ++i) {
                voice *v = &s->voices[i];

                if (v->active && v->ch == ch && v->held) {
                    release_voice(v);
                }
            }
        }
        break;
    case 120: /* all sound off */
        if (ch == 9) {
            drum_reset(s);
        }
        for (int i = 0; i < s->nvoices; ++i) {
            if (s->voices[i].ch == ch) {
                s->voices[i].active = 0;
            }
        }
        break;
    case 121: /* reset all controllers */
        c->volume = 100;
        c->expression = 127;
        c->sustain = 0;
        c->gain = channel_gain(c);
        c->bend = 0;
        c->rpn_msb = c->rpn_lsb = 127;
        retune(s, ch);
        break;
    case 123: /* all notes off */
        for (int i = 0; i < s->nvoices; ++i) {
            voice *v = &s->voices[i];

            if (v->active && !v->released && v->ch == ch) {
                release_voice(v);
            }
        }
        break;
    default:
        break;
    }
}

void engine_dispatch(struct mss_synth *s, const mss_event *e)
{
    int ch = e->ch & 15;

    switch (e->type) {
    case EV_NOTE_ON:
        
        note_on(s, ch, e->a & 127, e->b & 127);
        break;
    case EV_NOTE_OFF:
        note_off(s, ch, e->a & 127);
        break;
    case EV_PROGRAM:
        s->chan[ch].program = e->a & 127;
        s->chan[ch].drum_lsb = e->b >= 128 ? (uint8_t)(e->b - 127) : 0; /* b >= 128: drum bank 125, LSB b - 128 */
        s->chan[ch].emb = e->b <= s->nemb ? e->b : 0;
        break;
    case EV_CC:
        control(s, ch, e->a, e->b & 127);
        break;
    case EV_WAVE:
    case EV_WAVE_OFF:
    case EV_PCM_CTL:
        pcm_dispatch(s, e);
        break;
    case EV_MASTER:
        s->master_set = 1;
        s->master_v = e->a & 127;
        break;
    case EV_BEND:
        s->chan[ch].bend = (int16_t)((((int)(e->b & 127) << 7) | (e->a & 127)) - 8192);
        retune(s, ch);
        break;
    default:
        break;
    }
}

void engine_tone(struct mss_synth *s, int note, int duration_ms, int volume)
{
    uint32_t frames = (uint32_t)(((uint64_t)(uint32_t)duration_ms * (uint32_t)s->cfg.rate_hz) / 1000u);

    start_voice(s, MSS_TONE_CH, note, volume * 127 / 100, frames ? frames : 1u, 0);
}

/* ---- rendering ---- */

/* amt * k / 2^20 with the remainder carried to the next block */
static uint32_t fall(op_state *o, uint32_t amt, uint32_t k)
{
    uint32_t t;

    if (k > (1u << 17)) { /* fast rates: amt * k would overflow 32 bits */
        return (((amt >> 8) * k) >> 12) + (((amt & 0xFFu) * k) >> 20);
    }
    t = amt * k + o->frac;

    o->frac = t & 0xFFFFFu;
    return t >> 20;
}

static void update_envelopes(voice *v, const mss_profile *prof)
{
    const mss_patch *p = v->patch;

    for (int i = 0; i < p->n_ops; ++i) {
        op_state *o = &v->op[i];
        const mss_op *po = &p->op[i];
        uint32_t env = o->env;
        uint32_t d;

        switch (o->stage) {
        case ST_ATTACK:
            d = o->frac + o->ka;
            o->frac = d & 15u;
            env += d >> 4;
            if (env >= 32767u) {
                env = 32767u;
                o->frac = 0;
                o->stage = ST_DECAY;
            }
            break;
        case ST_DECAY: {
            uint32_t target = prof->sl_level[po->sl];

            if (env > target) {
                d = fall(o, env - target, o->kd);
                env = (d < env - target) ? env - d : target;
            }
            if (env <= target) {
                env = target;
                o->frac = 0;
                o->stage = ST_SUSTAIN;
            }
            break;
        }
        case ST_SUSTAIN:
            if (o->ks != 0) {
                d = fall(o, env, o->ks);
                env -= d < env ? d : env;
                if (env <= 8u) {
                    env = 0;
                    o->stage = ST_OFF;
                }
            }
            break;
        case ST_RELEASE:
            if (o->kr != 0) { /* RR 0 never releases */
                d = fall(o, env, o->kr);
                env -= d < env ? d : env;
                if (env <= 8u) {
                    env = 0;
                    o->stage = ST_OFF;
                }
            }
            break;
        default:
            break;
        }
        o->env = (uint16_t)env;
    }
}

/* A modulator's output (Q15) as a phase offset; the default shift of 19 makes full scale 8 pi, a multiple of 2 pi. */
#define PM(o) ((uint32_t)((int32_t)(o) * pmk) << pmsh)
/* One operator step: waveform w at (phase + offset), scaled by the block's amplitude. The phase
 * variables live in locals so that the compiler keeps them in registers for the block. */
static inline int32_t opw(const int16_t *w, uint32_t x, int32_t a)
{
    int32_t v = w[x >> 23];

    return v * a >> 15;
}
#define OPW(w, ph, a, pm) opw((w), (ph) + (pm), (int32_t)(a))

static void update_lfo(struct mss_synth *s, voice *v)
{
    const mss_patch *p = v->patch;
    uint32_t idx = v->lfo_ph >> 26; /* 0..63 */

    if (idx > 32) {
        idx = 64 - idx;
    }
    for (int i = 0; i < p->n_ops; ++i) {
        v->lfo_g[i] = p->op[i].am ? s->prof->am_gain[p->op[i].am][idx] : 32768u;
    }
    v->lfo_ph += s->lfo_inc[p->lfo];
}

MSS_HOT static void render_voice(voice *v, const mss_profile *prof, int32_t *acc, uint32_t chan_gain)
{
    const mss_patch *p = v->patch;
    int32_t vg = (int32_t)(((uint32_t)v->vel_gain * chan_gain) >> 15);
    uint32_t a0 = ((uint32_t)v->op[0].env * v->op[0].gain) >> 15;
    a0 = (a0 * v->lfo_g[0]) >> 15;
    uint32_t a1 = ((uint32_t)v->op[1].env * v->op[1].gain) >> 15;
    a1 = (a1 * v->lfo_g[1]) >> 15;
    uint32_t a2 = 0, a3 = 0;
    uint32_t p0 = v->op[0].phase, p1 = v->op[1].phase, p2 = v->op[2].phase, p3 = v->op[3].phase;
    const uint32_t i0 = v->op[0].inc, i1 = v->op[1].inc, i2 = v->op[2].inc, i3 = v->op[3].inc;
    const int16_t *w0 = prof->wave[p->op[0].wave], *w1 = prof->wave[p->op[1].wave];
    const int16_t *w2 = w0, *w3 = w0;
    int32_t f0 = v->fb0, f1 = v->fb1;
    int32_t g0 = v->fb2a, g1 = v->fb2b;
    const int32_t fbm2 = p->fb2 ? (1 << p->fb2) : 0;
    const int32_t fbm = p->fb ? (1 << p->fb) : 0; /* the feedback phase is (f0 + f1) * 2^fb / 2^fb_shift of pi */
    const uint32_t pms = prof->pm_shift, fbs = prof->fb_shift;
    const int32_t pmk = prof->pm_scale_q8;
    const uint32_t pmsh = pms - 8u; /* pm_shift is at least 8: the Q8 scale is part of the shift */

    if (p->n_ops == 4) {
        a2 = ((uint32_t)v->op[2].env * v->op[2].gain) >> 15;
        a2 = (a2 * v->lfo_g[2]) >> 15;
        a3 = ((uint32_t)v->op[3].env * v->op[3].gain) >> 15;
        a3 = (a3 * v->lfo_g[3]) >> 15;
        w2 = prof->wave[p->op[2].wave];
        w3 = prof->wave[p->op[3].wave];
    }
#define VG(a) a = (a * (uint32_t)vg) >> 15

#define FB2() ((uint32_t)(((g0 + g1) * fbm2) >> fbs) << 16)
#define STEP2(o2) \
    g1 = g0;      \
    g0 = (o2)
#define FB0() ((uint32_t)(((f0 + f1) * fbm) >> fbs) << 16)
#define STEP0(o0)  \
    f1 = f0;       \
    f0 = (o0);     \
    p0 += i0;      \
    p1 += i1
#define STEP23() \
    p2 += i2;    \
    p3 += i3

    if (p->n_ops == 2) {
        if (p->alg == 0) { /* 0 > 1 */
            VG(a1);
            for (int t = 0; t < MSS_BLOCK; ++t) {
                int32_t o0 = OPW(w0, p0, a0, FB0());
                int32_t o1 = OPW(w1, p1, a1, PM(o0));

                acc[t] += o1;
                STEP0(o0);
            }
        } else { /* 0 + 1 */
            VG(a1);
            for (int t = 0; t < MSS_BLOCK; ++t) {
                int32_t o0 = OPW(w0, p0, a0, FB0());
                int32_t o1 = OPW(w1, p1, a1, 0u);

                acc[t] += ((o0 * vg) >> 15) + o1;
                STEP0(o0);
            }
        }
    } else {
        switch (p->alg) {
        case 0: /* all four are carriers */
            VG(a1);
            VG(a3);
            for (int t = 0; t < MSS_BLOCK; ++t) {
                int32_t o0 = OPW(w0, p0, a0, FB0());
                int32_t o1 = OPW(w1, p1, a1, 0u);
                int32_t o2 = OPW(w2, p2, a2, FB2());
                int32_t o3 = OPW(w3, p3, a3, 0u);

                acc[t] += ((o0 * vg) >> 15) + o1 + ((o2 * vg) >> 15) + o3;
                STEP0(o0);
                STEP2(o2);
                STEP23();
            }
            break;
        case 1: /* (0 + (1 > 2)) > 3 */
            VG(a3);
            for (int t = 0; t < MSS_BLOCK; ++t) {
                int32_t o0 = OPW(w0, p0, a0, FB0());
                int32_t o1 = OPW(w1, p1, a1, 0u);
                int32_t o2 = OPW(w2, p2, a2, PM(o1));
                int32_t o3 = OPW(w3, p3, a3, PM(o2) + PM(o0));

                acc[t] += o3;
                STEP0(o0);
                STEP23();
            }
            break;
        case 2: /* 0 > 1 > 2 > 3 */
            VG(a3);
            for (int t = 0; t < MSS_BLOCK; ++t) {
                int32_t o0 = OPW(w0, p0, a0, FB0());
                int32_t o1 = OPW(w1, p1, a1, PM(o0));
                int32_t o2 = OPW(w2, p2, a2, PM(o1));
                int32_t o3 = OPW(w3, p3, a3, PM(o2));

                acc[t] += o3;
                STEP0(o0);
                STEP23();
            }
            break;
        case 3: /* (0 > 1) + (2 > 3) */
            VG(a1);
            VG(a3);
            for (int t = 0; t < MSS_BLOCK; ++t) {
                int32_t o0 = OPW(w0, p0, a0, FB0());
                int32_t o1 = OPW(w1, p1, a1, PM(o0));
                int32_t o2 = OPW(w2, p2, a2, FB2());
                int32_t o3 = OPW(w3, p3, a3, PM(o2));

                acc[t] += o1 + o3;
                STEP0(o0);
                STEP2(o2);
                STEP23();
            }
            break;
        case 4: /* 0 + (1 > 2 > 3) */
            VG(a3);
            for (int t = 0; t < MSS_BLOCK; ++t) {
                int32_t o0 = OPW(w0, p0, a0, FB0());
                int32_t o1 = OPW(w1, p1, a1, 0u);
                int32_t o2 = OPW(w2, p2, a2, PM(o1));
                int32_t o3 = OPW(w3, p3, a3, PM(o2));

                acc[t] += ((o0 * vg) >> 15) + o3;
                STEP0(o0);
                STEP23();
            }
            break;
        default: /* 0 + (1 > 2) + 3 */
            VG(a2);
            VG(a3);
            for (int t = 0; t < MSS_BLOCK; ++t) {
                int32_t o0 = OPW(w0, p0, a0, FB0());
                int32_t o1 = OPW(w1, p1, a1, 0u);
                int32_t o2 = OPW(w2, p2, a2, PM(o1));
                int32_t o3 = OPW(w3, p3, a3, 0u);

                acc[t] += ((o0 * vg) >> 15) + o2 + o3;
                STEP0(o0);
                STEP23();
            }
            break;
        }
    }
#undef STEP2
#undef FB2
#undef STEP23
#undef STEP0
#undef FB0
#undef VG
    v->op[0].phase = p0;
    v->op[1].phase = p1;
    v->op[2].phase = p2;
    v->op[3].phase = p3;
    v->fb0 = (int16_t)f0;
    v->fb1 = (int16_t)f1;
    v->fb2a = (int16_t)g0;
    v->fb2b = (int16_t)g1;
}

#define LIMITER_THRESHOLD 32000 /* output peak the limiter holds blocks under */
#define LIMITER_RELEASE 164     /* Q15 recovery per block, about 0.5 %: a time constant near 140 ms */

MSS_HOT static void add_panned(int32_t *l, int32_t *r, const int32_t *src, int pan)
{
    int32_t gl, gr;

    mss_pan_gains(pan, &gl, &gr);
    for (int t = 0; t < MSS_BLOCK; ++t) {
        l[t] += mul_shr15(src[t], gl);
        r[t] += mul_shr15(src[t], gr);
    }
}

/* Renders one block. With outr == NULL the output is mono and pan is ignored. */
MSS_HOT void engine_block(struct mss_synth *s, int16_t outl[MSS_BLOCK], int16_t *outr)
{
    int32_t acc[MSS_BLOCK], pl[MSS_BLOCK], pr[MSS_BLOCK], tmp[MSS_BLOCK], wl[MSS_BLOCK], wr[MSS_BLOCK];

    memset(wl, 0, sizeof wl);
    memset(wr, 0, sizeof wr);
    pcm_block(s, wl, outr != NULL ? wr : NULL);
    memset(acc, 0, sizeof acc);
    memset(pl, 0, sizeof pl);
    memset(pr, 0, sizeof pr);
    for (int i = 0; i < s->nvoices; ++i) {
        voice *v = &s->voices[i];
        int alive = 0;

        if (!v->active) {
            continue;
        }
        if (v->tone_left != 0) {
            if (v->tone_left <= MSS_BLOCK) {
                v->tone_left = 0;
                release_voice(v);
            } else {
                v->tone_left -= MSS_BLOCK;
            }
        }
        update_envelopes(v, s->prof);
        update_lfo(s, v);
        for (int k = 0; k < 4; ++k) {
            if (((v->cmask >> k) & 1u) && v->op[k].stage != ST_OFF) {
                alive = 1;
            }
        }
        if (!alive) {
            v->active = 0;
            continue;
        }
        {
            const channel *c = &s->chan[v->ch];
            uint32_t gain = v->tail ? v->tail_gain : c->gain;
            int pan = v->tail ? v->tail_pan : c->pan;

            if (outr != NULL && pan != 64) {
                memset(tmp, 0, sizeof tmp);
                render_voice(v, s->prof, tmp, gain);
                add_panned(pl, pr, tmp, pan);
            } else {
                render_voice(v, s->prof, acc, gain);
            }
        }
    }
    {
        uint32_t fm = engine_fm_master_gain(s);

        for (int t = 0; fm != 4096u && t < MSS_BLOCK; ++t) {
            acc[t] = (acc[t] >> 12) * (int32_t)fm + (((acc[t] & 0xFFF) * (int32_t)fm) >> 12);
            pl[t] = (pl[t] >> 12) * (int32_t)fm + (((pl[t] & 0xFFF) * (int32_t)fm) >> 12);
            pr[t] = (pr[t] >> 12) * (int32_t)fm + (((pr[t] & 0xFFF) * (int32_t)fm) >> 12);
        }
    }
    if (outr != NULL && s->chan[9].pan != 64) {
        memset(tmp, 0, sizeof tmp);
        drum_block(s, tmp);
        add_panned(pl, pr, tmp, s->chan[9].pan);
    } else {
        drum_block(s, acc);
    }
    {
        int32_t xl[MSS_BLOCK], xr[MSS_BLOCK];
        int32_t peak = 0, g, prev = s->limiter_gain;
        int32_t mg = mul_shr15((int32_t)s->master_gain, (int32_t)s->prof->output_gain_q15);

        for (int t = 0; t < MSS_BLOCK; ++t) {
            xl[t] = (mul_shr15(acc[t] + pl[t], mg) >> 2) + mul_shr15(wl[t], mg); /* a quarter of full scale per voice, for polyphony */
            if (xl[t] > peak) {
                peak = xl[t];
            } else if (-xl[t] > peak) {
                peak = -xl[t];
            }
            if (outr != NULL) {
                xr[t] = (mul_shr15(acc[t] + pr[t], mg) >> 2) + mul_shr15(wr[t], mg);
                if (xr[t] > peak) {
                    peak = xr[t];
                } else if (-xr[t] > peak) {
                    peak = -xr[t];
                }
            }
        }
        /* Feed-forward limiter: the gain drops at once to keep the block under the
         * threshold and recovers slowly, ramping across the block. One gain serves both sides. */
        g = prev + (((32768 - prev) * LIMITER_RELEASE) >> 15);
        if (peak > LIMITER_THRESHOLD) {
            int32_t need = ((LIMITER_THRESHOLD << 15) / peak);

            if (need < g) {
                g = need;
            }
        }
        for (int t = 0; t < MSS_BLOCK; ++t) {
            int32_t gt = (g >= prev) ? prev + (g - prev) * (t + 1) / MSS_BLOCK : g;
            int32_t y = mul_shr15(xl[t], gt);

            outl[t] = (int16_t)(y > 32767 ? 32767 : y < -32768 ? -32768 : y);
            if (outr != NULL) {
                y = mul_shr15(xr[t], gt);
                outr[t] = (int16_t)(y > 32767 ? 32767 : y < -32768 ? -32768 : y);
            }
        }
        s->limiter_gain = g;
    }
}
