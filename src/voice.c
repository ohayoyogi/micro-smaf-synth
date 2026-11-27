/* SPDX-License-Identifier: MIT */
/* Voice patch serialization and the voice bank loader (docs/voice-format.md). */
#include "internal.h"

#include <string.h>

#define OP_BYTES 6

int mss_patch_encode(const mss_patch *p, uint8_t *out, size_t cap)
{
    size_t n;

    if (p == NULL || out == NULL || !engine_patch_valid(p)) {
        return MSS_ERR_ARG;
    }
    n = 4u + OP_BYTES * (size_t)p->n_ops;
    if (cap < n) {
        return MSS_ERR_ARG;
    }
    out[0] = p->n_ops;
    out[1] = p->alg;
    out[2] = (uint8_t)(p->fb | (p->lfo << 3) | (p->fb2 << 5));
    out[3] = (uint8_t)p->trim;
    for (int i = 0; i < p->n_ops; ++i) {
        const mss_op *o = &p->op[i];
        uint8_t *b = out + 4 + OP_BYTES * i;

        b[0] = (uint8_t)(o->wave | (o->ksr << 5) | (o->vib << 6));
        b[1] = (uint8_t)(o->tl | (o->ksl << 6));
        b[2] = (uint8_t)((o->ar << 4) | o->dr);
        b[3] = (uint8_t)((o->sr << 4) | o->rr);
        b[4] = (uint8_t)((o->sl << 4) | o->multi);
        b[5] = (uint8_t)(o->dt | (o->am << 3));
    }
    return (int)n;
}

int mss_patch_decode(const uint8_t *in, size_t len, mss_patch *out)
{
    mss_patch p;
    size_t n;

    if (in == NULL || out == NULL || len < 4) {
        return MSS_ERR_ARG;
    }
    memset(&p, 0, sizeof p);
    p.n_ops = in[0];
    p.alg = in[1];
    p.fb = in[2] & 7u;
    p.lfo = (in[2] >> 3) & 3u;
    p.fb2 = (in[2] >> 5) & 7u;
    p.trim = (int8_t)in[3];
    if (p.n_ops != 2 && p.n_ops != 4) {
        return MSS_ERR_FORMAT;
    }
    n = 4u + OP_BYTES * (size_t)p.n_ops;
    if (len < n) {
        return MSS_ERR_FORMAT;
    }
    for (int i = 0; i < p.n_ops; ++i) {
        const uint8_t *b = in + 4 + OP_BYTES * i;
        mss_op *o = &p.op[i];

        o->wave = b[0] & 31u;
        o->ksr = (b[0] >> 5) & 1u;
        o->vib = (b[0] >> 6) & 1u;
        o->tl = b[1] & 63u;
        o->ksl = b[1] >> 6;
        o->ar = b[2] >> 4;
        o->dr = b[2] & 15u;
        o->sr = b[3] >> 4;
        o->rr = b[3] & 15u;
        o->sl = b[4] >> 4;
        o->multi = b[4] & 15u;
        o->dt = b[5] & 7u;
        o->am = (b[5] >> 3) & 7u;
    }
    if (!engine_patch_valid(&p)) {
        return MSS_ERR_FORMAT;
    }
    *out = p;
    return (int)n;
}

int mss_load_voices(mss_synth *s, const uint8_t *bank, size_t len)
{
    size_t pos = 8;
    unsigned count;

    if (s == NULL || bank == NULL) {
        return MSS_ERR_ARG;
    }
    if (len < 8 || memcmp(bank, "MSVB", 4) != 0 || bank[4] != 1) {
        return MSS_ERR_FORMAT;
    }
    count = (unsigned)bank[6] | ((unsigned)bank[7] << 8);
    for (unsigned i = 0; i < count; ++i) {
        mss_patch p;
        int n, r;

        if (len - pos < 2) {
            return MSS_ERR_FORMAT;
        }
        n = mss_patch_decode(bank + pos + 2, len - pos - 2, &p);
        if (n < 0) {
            return n;
        }
        if (bank[pos] == 0) {
            if (bank[pos + 1] >= MSS_PATCH_PROGRAMS) {
                return MSS_ERR_FORMAT;
            }
            r = mss_set_patch(s, 0, bank[pos + 1], &p, sizeof p);
            if (r != MSS_OK) {
                return r;
            }
        }
        pos += 2u + (size_t)n;
    }
    return MSS_OK;
}
