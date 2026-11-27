/* SPDX-License-Identifier: MIT */
/*
 * FM voices carried in SMAF Exclusive messages (Setup Data chunk and in-sequence).
 *
 * The message layouts and the VM5 voice bit fields follow the MIT-licensed go-smaf
 * (github.com/but80/go-smaf, Copyright (c) 2018 but80, voice/vm35fm.go and chunk/mmmg_exvo.go).
 * See docs/provenance.md. Only FM voices in the VM5 layout are read.
 */
#include "internal.h"

#include <string.h>

#define EMB_TRIM 0 /* the level is set by EMB_GAIN_Q14 in engine.c */

void emb_reset(struct mss_synth *s)
{
    s->nemb = 0;
}

int emb_find(const struct mss_synth *s, int msb, int lsb, int pc)
{
    for (int i = 0; i < s->nemb; ++i) {
        const emb_voice *v = &s->emb[i];

        if (v->msb == msb && v->lsb == lsb && v->pc == pc) {
            return i;
        }
    }
    return -1;
}

/* A VM5 FM voice: three global bytes, then seven bytes per operator. */
static int vm5_patch(const uint8_t *d, size_t n, mss_patch *p, int *bo, int *drumkey)
{
    int alg, nops;

    if (n < 3) {
        return -1;
    }
    alg = d[2] & 7;
    nops = alg < 2 ? 2 : 4;
    if (n < 3u + 7u * (unsigned)nops) {
        return -1;
    }
    memset(p, 0, sizeof *p);
    *drumkey = d[0] & 0x7F;
    *bo = d[1] & 3;
    p->n_ops = (uint8_t)nops;
    p->alg = (uint8_t)(alg < 2 ? alg : alg - 2);
    p->trim = EMB_TRIM;
    p->lfo = d[2] >> 6;
    for (int i = 0; i < nops; ++i) {
        const uint8_t *q = d + 3 + 7 * i;
        mss_op *o = &p->op[i];

        o->sr = q[0] >> 4;
        o->ksr = q[0] & 1;
        o->rr = (q[0] & 8) ? 0 : q[1] >> 4; /* XOF: key-off does not release */
        o->dr = q[1] & 15;
        o->ar = q[2] >> 4;
        o->sl = q[2] & 15;
        o->tl = q[3] >> 2;
        o->ksl = q[3] & 3;
        o->am = (q[4] & 0x10) ? 1 + ((q[4] >> 5) & 3) : 0; /* EAM gates DAM */
        o->vib = q[4] & 1;
        o->multi = q[5] >> 4;
        o->dt = q[5] & 7;
        o->wave = q[6] >> 3;
        if (i == 0) {
            p->fb = q[6] & 7;
        } else if (i == 2) {
            p->fb2 = q[6] & 7;
        }
    }
    return 0;
}

/* A MA-2 FM voice (Handy Phone Standard): LFO/feedback/algorithm, a constant byte, then five bytes per operator. */
static int vma_patch(const uint8_t *d, size_t n, mss_patch *p)
{
    int alg, nops;

    if (n < 2) {
        return -1;
    }
    alg = d[0] & 7;
    nops = alg < 2 ? 2 : 4;
    if (n < 2u + 5u * (unsigned)nops) {
        return -1;
    }
    memset(p, 0, sizeof *p);
    p->n_ops = (uint8_t)nops;
    p->alg = (uint8_t)(alg < 2 ? alg : alg - 2);
    p->fb = (d[0] >> 3) & 7;
    for (int i = 0; i < nops; ++i) {
        const uint8_t *q = d + 2 + 5 * i;
        mss_op *o = &p->op[i];

        o->multi = q[0] >> 4;
        o->vib = (q[0] >> 3) & 1;
        o->rr = q[1] >> 4;
        o->sr = (q[0] & 4) ? 0 : o->rr; /* EGT: hold the level while the key is down */
        o->ksr = q[0] & 1;
        o->dr = q[1] & 15;
        o->ar = q[2] >> 4;
        o->sl = q[2] & 15;
        o->tl = q[3] >> 2;
        o->ksl = q[3] & 3;
        o->wave = q[4] & 7;
    }
    return 0;
}

static void define(struct mss_synth *s, int msb, int lsb, int pc, int drumkey, int bo, const mss_patch *p)
{
    static const int8_t shift[4] = {12, 0, -12, -24};
    emb_voice *v = NULL;

    for (int i = 0; i < s->nemb; ++i) {
        emb_voice *e = &s->emb[i];

        if (e->msb == msb && e->lsb == lsb && e->pc == pc && e->drumkey == drumkey) {
            v = e;
        }
    }
    if (v == NULL) {
        if (s->nemb >= MSS_EMB_VOICES) {
            return;
        }
        v = &s->emb[s->nemb++];
    }
    v->msb = (uint8_t)msb;
    v->lsb = (uint8_t)lsb;
    v->pc = (uint8_t)pc;
    v->drumkey = (uint8_t)drumkey;
    v->shift = shift[bo];
    v->patch = *p;
}

/* Rewrites a MA-3 voice (36 bytes, some high bits packed into the low bits of the previous byte) into the VM5 layout (31 bytes). */
static void vm3_to_vm5(const uint8_t *d, uint8_t out[31])
{
    uint8_t raw[36];

    memcpy(raw, d, sizeof raw);
    raw[2] |= (uint8_t)((raw[0] << 2) & 0x80);
    raw[3] |= (uint8_t)((raw[0] << 3) & 0x80);
    for (int op = 0; op < 4; ++op) {
        raw[4 + op * 8] |= (uint8_t)((raw[op * 8] << 4) & 0x80);
        raw[5 + op * 8] |= (uint8_t)((raw[op * 8] << 5) & 0x80);
        raw[6 + op * 8] |= (uint8_t)((raw[op * 8] << 6) & 0x80);
        raw[7 + op * 8] |= (uint8_t)((raw[op * 8] << 7) & 0x80);
        raw[10 + op * 8] |= (uint8_t)((raw[8 + op * 8] << 2) & 0x80);
        raw[11 + op * 8] |= (uint8_t)((raw[8 + op * 8] << 3) & 0x80);
    }
    memcpy(out, raw + 1, 3);
    for (int op = 0; op < 4; ++op) {
        memcpy(out + 3 + op * 7, raw + 4 + op * 8, 4);
        memcpy(out + 7 + op * 7, raw + 9 + op * 8, 3);
    }
}

void emb_exclusive(struct mss_synth *s, const uint8_t *x, size_t n)
{
    mss_patch p;
    int bo, dk; /* dk: the voice's own DrumKey byte, unused */

    if (n > 0 && x[n - 1] == 0xF7) {
        --n;
    }
    if (n >= 10 + 3 && x[0] == 0x43 && x[1] == 0x79 && x[2] == 0x07 && x[3] == 0x7F && x[4] == 0x01 &&
        x[9] == 0 /* FM */ && vm5_patch(x + 10, n - 10, &p, &bo, &dk) == 0) {
        define(s, x[5] & 0x7F, x[6] & 0x7F, x[7] & 0x7F, x[8] & 0x7F, bo, &p);
    } else if (n >= 10 + 36 && x[0] == 0x43 && x[1] == 0x79 && x[2] == 0x06 && x[3] == 0x7F && x[4] == 0x01 && x[9] == 0) {
        uint8_t d[31];

        vm3_to_vm5(x + 10, d);
        if (vm5_patch(d, sizeof d, &p, &bo, &dk) == 0) {
            define(s, x[5] & 0x7F, x[6] & 0x7F, x[7] & 0x7F, x[8] & 0x7F, bo, &p);
        }
    } else if (n >= 5 + 2 && x[0] == 0x43 && x[1] == 0x03 && vma_patch(x + 5, n - 5, &p) == 0) {
        define(s, MSS_EMB_MA2, x[3], x[4] & 0x7F, 0, 1, &p); /* the bank byte may carry bit 7 */
    } else if (n >= 5 + 3 && x[0] == 0x43 && x[1] == 0x05 && x[2] == 0x01 &&
               vm5_patch(x + 5, n - 5, &p, &bo, &dk) == 0) {
        define(s, 0, x[3] & 0x7F, x[4] & 0x7F, 0, bo, &p);
    }
}
