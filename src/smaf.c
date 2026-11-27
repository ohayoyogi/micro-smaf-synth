/* SPDX-License-Identifier: MIT */
/*
 * SMAF (.mmf) Score Tracks to a time-ordered event stream.
 * Written from the SMAF specification (version 3.05) only. Voice data in Mobile Standard Setup Data
 * chunks and Exclusive messages is read by embedded.c; a Program Change after Bank Select MSB 124
 * picks such a voice, everything else uses the built-in patches. Pitch bend and RPN 0 are passed on;
 * modulation is parsed and dropped.
 */
#include "internal.h"

#include <string.h>

#define MAX_TRK 4
#define MAX_PEND 128
#define NO_CH 0xFFu
#define NO_TIME UINT64_MAX

enum { R_NONE, R_NOTE, R_CC, R_PROG, R_BANK_H, R_OCT, R_EOS, R_EXCL, R_BEND, R_WAVE, R_PCMCTL };

#define XBUF 48

typedef struct {
    uint8_t kind, ch, a, b;
    uint32_t gate; /* in units of TimeBase_G; R_EXCL: the byte count */
    const uint8_t *x; /* R_EXCL: the message body */
} rawev;

typedef struct {
    uint8_t eng;      /* engine channel; NO_CH when the channel is not played */
    uint8_t melody;   /* handy phone: engine channel while the bank is not a drum bank */
    uint8_t drum_req; /* handy phone: the last Bank Select named the drum bank 0x80 */
    uint8_t drum_key; /* handy phone: drum sound chosen by the last Program Change in the drum bank */
    int8_t oct;       /* handy phone: octave shift */
    uint8_t vel;      /* Mobile Standard: velocity of the last note with a velocity */
    uint8_t msb, lsb; /* Mobile Standard: Bank Select, applied at the next Program Change */
    uint8_t bank;     /* handy phone: the last Bank Select value */
} chan_state;

typedef struct {
    const uint8_t *p, *end;
    unsigned bit; /* Huffman: next bit of *p, 0 is the most significant */
    int huff;
    uint32_t left; /* Huffman: decoded bytes not yet produced */
    uint8_t un[4]; /* pushed-back bytes */
    int nun;
    uint32_t pos; /* bytes consumed from the decoded body */
    uint16_t node[255][2];
    uint16_t root;

    const uint8_t *seq, *seq_end;
    int mobile;
    int atr; /* a PCM Audio Track (Handy Phone Standard) */
    uint32_t dms, gms;
    int has_st, has_sp;
    uint32_t st_addr, sp_addr;
    uint64_t st_ms, sp_ms;

    uint64_t t_ms; /* start time of ev */
    uint64_t last_off_ms;
    uint64_t end_ms;
    int explicit_end;
    int done;
    rawev ev;
    uint8_t xb[XBUF];
    chan_state ch[16];
} trk;

typedef struct {
    uint64_t off_ms;
    uint8_t ch, key;
} pend;

typedef struct {
    struct mss_synth *s;
    uint64_t rate;
    uint64_t start_ms;
    uint64_t stop_ms;
    pend pe[MAX_PEND];
    int npe;
} ctx;

static uint32_t be16(const uint8_t *p) { return ((uint32_t)p[0] << 8) | p[1]; }
static uint32_t be32(const uint8_t *p) { return (be16(p) << 16) | be16(p + 2); }

static uint16_t crc16(const uint8_t *p, size_t n)
{
    uint16_t r = 0xFFFFu;

    while (n--) {
        r ^= (uint16_t)(*p++ << 8);
        for (int i = 0; i < 8; ++i) {
            r = (r & 0x8000u) ? (uint16_t)((r << 1) ^ 0x1021u) : (uint16_t)(r << 1);
        }
    }
    return (uint16_t)~r;
}

static uint32_t timebase_ms(int v)
{
    switch (v) {
    case 0x00: return 1;
    case 0x01: return 2;
    case 0x02: return 4;
    case 0x03: return 5;
    case 0x10: return 10;
    case 0x11: return 20;
    case 0x12: return 40;
    case 0x13: return 50;
    default: return 0;
    }
}

/* ---- byte source: plain or Huffman coded ---- */

static int get_bit(trk *t)
{
    int b;

    if (t->p >= t->end) {
        return -1;
    }
    b = (*t->p >> (7u - t->bit)) & 1;
    if (++t->bit == 8) {
        t->bit = 0;
        t->p++;
    }
    return b;
}

static int get_bits8(trk *t)
{
    int v = 0;

    for (int i = 0; i < 8; ++i) {
        int b = get_bit(t);

        if (b < 0) {
            return -1;
        }
        v = (v << 1) | b;
    }
    return v;
}

/* The table is a pre-order walk: a 1 bit opens a node, a 0 bit is a leaf followed by its 8-bit code. */
static int read_table(trk *t)
{
    uint8_t stack[255];
    int sp = 0, nn = 0;

    for (;;) {
        uint16_t ref, *slot;
        int b = get_bit(t);

        if (b < 0) {
            return -1;
        }
        if (b) {
            if (nn >= 255) {
                return -1;
            }
            t->node[nn][0] = t->node[nn][1] = 0xFFFFu;
            ref = (uint16_t)nn++;
        } else {
            int c = get_bits8(t);

            if (c < 0) {
                return -1;
            }
            ref = (uint16_t)(0x8000u | (unsigned)c);
        }
        if (nn == 0) {
            return -1; /* the first item must open a node */
        }
        if (sp == 0) {
            t->root = ref;
            stack[sp++] = (uint8_t)ref;
            continue;
        }
        slot = t->node[stack[sp - 1]];
        if (slot[0] == 0xFFFFu) {
            slot[0] = ref;
        } else {
            slot[1] = ref;
        }
        if (!(ref & 0x8000u)) {
            if (sp >= 255) {
                return -1;
            }
            stack[sp++] = (uint8_t)ref;
            continue;
        }
        while (sp > 0 && t->node[stack[sp - 1]][1] != 0xFFFFu) {
            --sp;
        }
        if (sp == 0) {
            return 0;
        }
    }
}

static int raw_get(trk *t)
{
    if (t->huff) {
        uint16_t ref = t->root;

        if (t->left == 0) {
            return -1;
        }
        while (!(ref & 0x8000u)) {
            int b = get_bit(t);

            if (b < 0) {
                return -1;
            }
            ref = t->node[ref][b];
        }
        t->left--;
        return (int)(ref & 0xFFu);
    }
    return t->p < t->end ? *t->p++ : -1;
}

static int tk_get(trk *t)
{
    int c;

    if (t->nun > 0) {
        c = t->un[--t->nun];
    } else {
        c = raw_get(t);
        if (c < 0) {
            return -1;
        }
    }
    t->pos++;
    return c;
}

static void tk_unget(trk *t, int c)
{
    t->un[t->nun++] = (uint8_t)c;
    t->pos--;
}

/* Positions the byte source at the start of the Mtsq body. */
static int tk_rewind(trk *t)
{
    t->p = t->seq;
    t->end = t->seq_end;
    t->bit = 0;
    t->nun = 0;
    t->pos = 0;
    t->t_ms = 0;
    t->last_off_ms = 0;
    t->end_ms = 0;
    t->explicit_end = 0;
    t->done = 0;
    t->ev.kind = R_NONE;
    if (t->huff) {
        if (t->end - t->p < 4) {
            return -1;
        }
        t->left = be32(t->p);
        t->p += 4;
        t->root = 0xFFFFu;
        if (read_table(t) != 0) {
            return -1;
        }
        if (t->bit != 0) { /* the coded data starts on a byte boundary */
            t->bit = 0;
            t->p++;
        }
    }
    return 0;
}

/* ---- events ---- */

/* Duration and gate time of Handy Phone Standard: 1 or 2 bytes, the 2-byte form adds 128. */
static int read_dur_handy(trk *t, uint32_t *out)
{
    int a = tk_get(t), b;

    if (a < 0) {
        return -1;
    }
    if (!(a & 0x80)) {
        *out = (uint32_t)a;
        return 0;
    }
    b = tk_get(t);
    if (b < 0) {
        return -1;
    }
    *out = ((((uint32_t)a & 0x7Fu) << 7) | ((uint32_t)b & 0x7Fu)) + 128u;
    return 0;
}

/* Mobile Standard: 1 to 4 bytes of 7 bits, the top bit set on all but the last. */
static int read_vlq(trk *t, uint32_t *out)
{
    uint32_t v = 0;

    for (int i = 0; i < 4; ++i) {
        int c = tk_get(t);

        if (c < 0) {
            return -1;
        }
        v = (v << 7) | ((uint32_t)c & 0x7Fu);
        if (!(c & 0x80)) {
            *out = v;
            return 0;
        }
    }
    return -1;
}

static int skip_bytes(trk *t, uint32_t n)
{
    while (n--) {
        if (tk_get(t) < 0) {
            return -1;
        }
    }
    return 0;
}

static const uint8_t expr_short[14] = {0x00, 0x1F, 0x27, 0x2F, 0x37, 0x3F, 0x47,
                                       0x4F, 0x57, 0x5F, 0x67, 0x6F, 0x77, 0x7F};

static int decode_handy(trk *t, rawev *e)
{
    int b0 = tk_get(t), b1, v;

    if (b0 < 0) {
        return -1;
    }
    if (b0 == 0xFF) {
        b1 = tk_get(t);
        if (b1 < 0) {
            return -1;
        }
        if (b1 == 0xF0) { /* Exclusive: a size byte, then that many bytes */
            uint32_t n;

            v = tk_get(t);
            if (v < 0) {
                return -1;
            }
            n = (uint32_t)v;
            if (n > XBUF) {
                return skip_bytes(t, n) != 0 ? -1 : 0;
            }
            for (uint32_t i = 0; i < n; ++i) {
                int c = tk_get(t);

                if (c < 0) {
                    return -1;
                }
                t->xb[i] = (uint8_t)c;
            }
            e->kind = R_EXCL;
            e->x = t->xb;
            e->gate = n;
        }
        return 0;
    }
    if (b0 != 0) {
        int n = b0 & 15;

        if (n < 1 || n > 12) {
            return -1;
        }
        e->kind = R_NOTE;
        e->ch = (uint8_t)(b0 >> 6);
        e->a = (uint8_t)(36 + 12 * ((b0 >> 4) & 3) + n);
        e->b = 127;
        if (read_dur_handy(t, &e->gate) != 0) {
            return -1;
        }
        if (e->gate == 0) {
            e->gate = 1;
        }
        return 0;
    }
    b1 = tk_get(t);
    if (b1 < 0) {
        return -1;
    }
    e->ch = (uint8_t)(b1 >> 6);
    switch ((b1 >> 4) & 3) {
    case 0: /* Expression, short form */
        v = b1 & 15;
        if (v >= 1 && v <= 14) {
            e->kind = R_CC;
            e->a = 11;
            e->b = expr_short[v - 1];
        }
        break;
    case 1: /* Pitch Bend, short form */
    case 2: /* Modulation, short form */
        break;
    default:
        v = tk_get(t);
        if (v < 0) {
            return -1;
        }
        switch (b1 & 15) {
        case 0x0: e->kind = R_PROG; e->a = (uint8_t)(v & 0x7F); break;
        case 0x1: e->kind = R_BANK_H; e->a = (uint8_t)v; break;
        case 0x2:
            e->kind = R_OCT;
            if (v >= 0x81 && v <= 0x84) {
                e->a = (uint8_t)(-(v - 0x80));
            } else {
                e->a = (uint8_t)((v >= 0 && v <= 4) ? v : 0);
            }
            break;
        case 0x7: e->kind = R_CC; e->a = 7; e->b = (uint8_t)(v & 0x7F); break;
        case 0xA: e->kind = R_CC; e->a = 10; e->b = (uint8_t)(v & 0x7F); break;
        case 0xB: e->kind = R_CC; e->a = 11; e->b = (uint8_t)(v & 0x7F); break;
        default: break;
        }
        break;
    }
    return 0;
}

/* PCM Audio Track events: Wave Message, Volume, Pan, Expression; Pitch Bend and Modulation are dropped. */
static int decode_atr(trk *t, rawev *e)
{
    int b0 = tk_get(t), b1, v;

    if (b0 < 0) {
        return -1;
    }
    if (b0 == 0xFF) {
        b1 = tk_get(t);
        if (b1 < 0) {
            return -1;
        }
        if (b1 == 0xF0) {
            v = tk_get(t);
            if (v < 0 || skip_bytes(t, (uint32_t)v) != 0) {
                return -1;
            }
        }
        return 0;
    }
    if (b0 != 0) {
        e->kind = R_WAVE;
        e->ch = (uint8_t)(b0 >> 6);
        e->a = (uint8_t)(b0 & 63);
        if (read_dur_handy(t, &e->gate) != 0) {
            return -1;
        }
        if (e->gate == 0) {
            e->gate = 1;
        }
        return 0;
    }
    b1 = tk_get(t);
    if (b1 < 0) {
        return -1;
    }
    e->ch = (uint8_t)(b1 >> 6);
    switch ((b1 >> 4) & 3) {
    case 0:
        v = b1 & 15;
        if (v >= 1 && v <= 14) {
            e->kind = R_PCMCTL;
            e->a = 11;
            e->b = expr_short[v - 1];
        }
        break;
    case 1:
    case 2:
        break;
    default:
        v = tk_get(t);
        if (v < 0) {
            return -1;
        }
        if ((b1 & 15) == 7 || (b1 & 15) == 10 || (b1 & 15) == 11) {
            e->kind = R_PCMCTL;
            e->a = (uint8_t)(b1 & 15);
            e->b = (uint8_t)(v & 0x7F);
        }
        break;
    }
    return 0;
}

static int cc_wanted(int c)
{
    return c == 0 || c == 6 || c == 38 || c == 100 || c == 101 || c == 7 || c == 10 || c == 11 || c == 32 || c == 64 || c == 120 || c == 121 ||
           c == 123;
}

static int decode_mobile(trk *t, rawev *e)
{
    int b0 = tk_get(t), d1, d2;
    uint32_t n;

    if (b0 < 0) {
        return -1;
    }
    switch (b0 >> 4) {
    case 0x8:
    case 0x9:
        e->ch = (uint8_t)(b0 & 15);
        d1 = tk_get(t);
        if (d1 < 0) {
            return -1;
        }
        if ((b0 >> 4) == 0x9) {
            d2 = tk_get(t);
            if (d2 < 0) {
                return -1;
            }
            t->ch[e->ch].vel = (uint8_t)(d2 & 0x7F);
        }
        e->kind = R_NOTE;
        e->a = (uint8_t)(d1 & 0x7F);
        e->b = t->ch[e->ch].vel;
        if (read_vlq(t, &e->gate) != 0) {
            return -1;
        }
        if (e->gate == 0) {
            e->gate = 1;
        }
        return 0;
    case 0xB:
        e->ch = (uint8_t)(b0 & 15);
        d1 = tk_get(t);
        d2 = tk_get(t);
        if (d1 < 0 || d2 < 0) {
            return -1;
        }
        if (d1 == 121) {
            t->ch[e->ch].vel = 64;
        }
        if (cc_wanted(d1 & 0x7F)) {
            e->kind = R_CC;
            e->a = (uint8_t)(d1 & 0x7F);
            e->b = (uint8_t)(d2 & 0x7F);
        }
        return 0;
    case 0xC:
        e->ch = (uint8_t)(b0 & 15);
        d1 = tk_get(t);
        if (d1 < 0) {
            return -1;
        }
        e->kind = R_PROG;
        e->a = (uint8_t)(d1 & 0x7F);
        return 0;
    case 0xE: /* pitch bend */
        e->ch = (uint8_t)(b0 & 15);
        d1 = tk_get(t);
        d2 = tk_get(t);
        if (d1 < 0 || d2 < 0) {
            return -1;
        }
        e->kind = R_BEND;
        e->a = (uint8_t)(d1 & 0x7F);
        e->b = (uint8_t)(d2 & 0x7F);
        return 0;
    case 0xA: /* reserved */
        return skip_bytes(t, 2);
    case 0xD: /* reserved */
        return skip_bytes(t, 1);
    default: /* 0xF */
        if (b0 == 0xF0) {
            if (read_vlq(t, &n) != 0) {
                return -1;
            }
            if (n > XBUF) {
                return skip_bytes(t, n) != 0 ? -1 : 0;
            }
            for (uint32_t i = 0; i < n; ++i) {
                int c = tk_get(t);

                if (c < 0) {
                    return -1;
                }
                t->xb[i] = (uint8_t)c;
            }
            e->kind = R_EXCL;
            e->x = t->xb;
            e->gate = n;
            return 0;
        }
        if (b0 == 0xFF) {
            d1 = tk_get(t);
            if (d1 == 0x2F) {
                if (tk_get(t) < 0) { /* the length byte */
                    return -1;
                }
                e->kind = R_EOS;
                return 0;
            }
            return d1 < 0 ? -1 : 0; /* NOP */
        }
        return -1;
    }
}

/* Reads the next Duration and Event pair into t->ev and moves t->t_ms to the event's time. */
static int step_track(trk *t)
{
    uint32_t dur, pair = t->pos;
    int c = tk_get(t);

    t->ev.kind = R_NONE;
    if (c < 0) {
        t->done = 1; /* the chunk ends without an End of Sequence */
        t->end_ms = t->t_ms;
        return MSS_OK;
    }
    tk_unget(t, c);
    if (t->mobile ? read_vlq(t, &dur) != 0 : read_dur_handy(t, &dur) != 0) {
        return MSS_ERR_FORMAT;
    }
    t->t_ms += (uint64_t)dur * t->dms;
    if (t->has_st && pair == t->st_addr) {
        t->st_ms = t->t_ms;
    }
    if (t->has_sp && pair == t->sp_addr) {
        t->sp_ms = t->t_ms;
    }
    if (!t->mobile && dur == 0) {
        /* Duration 0 followed by three zero bytes is the End of Sequence. */
        int a = tk_get(t), b = tk_get(t), d = tk_get(t);

        if (a == 0 && b == 0 && d == 0) {
            t->ev.kind = R_EOS;
            return MSS_OK;
        }
        if (d >= 0) {
            tk_unget(t, d);
        }
        if (b >= 0) {
            tk_unget(t, b);
        }
        if (a >= 0) {
            tk_unget(t, a);
        }
    }
    if ((t->mobile ? decode_mobile(t, &t->ev) : t->atr ? decode_atr(t, &t->ev) : decode_handy(t, &t->ev)) != 0) {
        return MSS_ERR_FORMAT;
    }
    if (t->ev.kind == R_NOTE || t->ev.kind == R_WAVE) {
        uint64_t off = t->t_ms + (uint64_t)t->ev.gate * t->gms;

        if (off > t->last_off_ms) {
            t->last_off_ms = off;
        }
    }
    return MSS_OK;
}

/* ---- merging ---- */

static int to_frame(const ctx *c, uint64_t ms, uint32_t *out)
{
    uint64_t f = ((ms > c->start_ms ? ms - c->start_ms : 0) * c->rate) / 1000u;

    if (f > 0xFFFFFFFFu) {
        return MSS_ERR_FORMAT;
    }
    *out = (uint32_t)f;
    return MSS_OK;
}

static int put(ctx *c, uint64_t ms, int type, int ch, int a, int b)
{
    uint32_t f;
    int r = to_frame(c, ms, &f);

    return r != MSS_OK ? r : mss_emit(c->s, f, type, ch, a, b);
}

static int flush_offs(ctx *c, uint64_t upto_ms)
{
    int n = 0, r = MSS_OK;

    while (n < c->npe && c->pe[n].off_ms <= upto_ms && r == MSS_OK) {
        r = c->pe[n].ch >= 0x80 ? put(c, c->pe[n].off_ms, EV_WAVE_OFF, c->pe[n].ch & 3, 0, 0)
                                : put(c, c->pe[n].off_ms, EV_NOTE_OFF, c->pe[n].ch, c->pe[n].key, 0);
        ++n;
    }
    memmove(c->pe, c->pe + n, (size_t)(c->npe - n) * sizeof c->pe[0]);
    c->npe -= n;
    return r;
}

static int add_pend(ctx *c, uint64_t off_ms, int ch, int key)
{
    int i = c->npe;

    if (i >= MAX_PEND) {
        return -1;
    }
    while (i > 0 && c->pe[i - 1].off_ms > off_ms) {
        c->pe[i] = c->pe[i - 1];
        --i;
    }
    c->pe[i].off_ms = off_ms;
    c->pe[i].ch = (uint8_t)ch;
    c->pe[i].key = (uint8_t)key;
    ++c->npe;
    return 0;
}

static int apply(ctx *c, trk *t)
{
    const rawev *e = &t->ev;
    chan_state *cs = &t->ch[e->ch & 15];
    uint64_t at = t->t_ms;
    int eng, key, r = MSS_OK;

    switch (e->kind) {
    case R_NOTE:
        if (at < c->start_ms || cs->eng == NO_CH) {
            break;
        }
        eng = cs->eng;
        key = (!t->mobile && eng == 9) ? cs->drum_key : e->a;
        if (!t->mobile && eng != 9) {
            key += 12 * cs->oct;
        }
        if (key < 0 || key > 127) {
            break;
        }
        if (t->mobile && eng == 9 && key < 35 && pcm_slot(c->s, key + 1) >= 0) {
            /* a note below the drum range plays the Stream PCM wave of number key + 1 (the assignment is implementation-defined) */
            for (int i = 0; i < c->npe; ++i) {
                if (c->pe[i].ch == 0x80) {
                    memmove(c->pe + i, c->pe + i + 1, (size_t)(c->npe - i - 1) * sizeof c->pe[0]);
                    --c->npe;
                    break;
                }
            }
            if (add_pend(c, at + (uint64_t)e->gate * t->gms, 0x80, 0) == 0) {
                r = put(c, at, EV_WAVE, 0, pcm_slot(c->s, key + 1) + 1, 0);
            }
            break;
        }
        if (t->mobile && eng != 9 && c->s->prof->held_note) {
            /* With held_note set, a note-on for a key whose note has not ended is ignored; one at the tick
             * the previous note ends plays. */
            int held = 0;

            for (int i = 0; i < c->npe; ++i) {
                held |= c->pe[i].ch == eng && c->pe[i].key == key;
            }
            if (held) {
                break;
            }
        }
        for (int i = 0; i < c->npe; ++i) {
            if (c->pe[i].ch == eng && c->pe[i].key == key) {
                memmove(c->pe + i, c->pe + i + 1, (size_t)(c->npe - i - 1) * sizeof c->pe[0]);
                --c->npe;
                r = put(c, at, EV_NOTE_OFF, eng, key, 0);
                break;
            }
        }
        if (r == MSS_OK && add_pend(c, at + (uint64_t)e->gate * t->gms, eng, key) == 0) {
            r = put(c, at, EV_NOTE_ON, eng, key, e->b);
        }
        break;
    case R_WAVE: {
        int slot = pcm_slot(c->s, e->a);

        if (at < c->start_ms || slot < 0) {
            break;
        }
        for (int i = 0; i < c->npe; ++i) {
            if (c->pe[i].ch == (0x80 | e->ch)) { /* the new wave replaces the one still playing */
                memmove(c->pe + i, c->pe + i + 1, (size_t)(c->npe - i - 1) * sizeof c->pe[0]);
                --c->npe;
                break;
            }
        }
        if (add_pend(c, at + (uint64_t)e->gate * t->gms, 0x80 | e->ch, 0) == 0) {
            r = put(c, at, EV_WAVE, e->ch, slot + 1, 0);
        }
        break;
    }
    case R_PCMCTL:
        r = put(c, at, EV_PCM_CTL, e->ch, e->a, e->b);
        break;
    case R_EXCL:
        if (e->gate == 7 && memcmp(e->x, "\x43\x79\x06\x7F\x00", 5) == 0 && e->x[6] == 0xF7) {
            r = put(c, at, EV_MASTER, 0, e->x[5] & 127, 0);
        }
        emb_exclusive(c->s, e->x, e->gate);
        break;
    case R_CC:
        if (t->mobile && e->a == 0) {
            cs->msb = e->b;
        } else if (t->mobile && e->a == 32) {
            cs->lsb = e->b;
        }
        if (cs->eng != NO_CH) {
            r = put(c, at, EV_CC, cs->eng, e->a, e->b);
        }
        break;
    case R_BEND:
        if (t->mobile && cs->eng != NO_CH) {
            r = put(c, at, EV_BEND, cs->eng, e->a, e->b);
        }
        break;
    case R_PROG: {
        int hemb = (!t->mobile && cs->melody != NO_CH) ? emb_find(c->s, MSS_EMB_MA2, cs->bank, e->a) : -1;

        if (!t->mobile && cs->melody != NO_CH) {
            cs->eng = (cs->drum_req && hemb < 0) ? 9 : cs->melody;
            cs->drum_key = e->a;
        }
        if (cs->eng != NO_CH && (t->mobile || cs->eng != 9)) {
            int emb = t->mobile ? (cs->msb == 124 ? emb_find(c->s, 124, cs->lsb, e->a) : -1) : hemb;
            int b = emb + 1;

            if (t->mobile && cs->msb == 125) {
                b = 128 + cs->lsb; /* an embedded drum bank: the voice is picked by note at Note On */
            }
            r = put(c, at, EV_PROGRAM, cs->eng, e->a, b);
        }
        break;
    }
    case R_BANK_H:
        cs->bank = e->a;
        cs->drum_req = e->a == 0x80;
        break;
    case R_OCT:
        cs->oct = (int8_t)e->a;
        break;
    default:
        break;
    }
    return r;
}

static int advance(ctx *c, trk *t)
{
    uint64_t prev_off = t->last_off_ms;
    int r = step_track(t);

    if (r != MSS_OK || t->done) {
        return r;
    }
    if (t->t_ms >= c->stop_ms && t->ev.kind != R_EOS) {
        t->done = 1;
        t->end_ms = c->stop_ms;
        t->last_off_ms = prev_off; /* the event at the Stop Point is not played */
    }
    return MSS_OK;
}

/* ---- file structure ---- */

typedef struct {
    int next_melody; /* handy phone: melody channels handed out so far */
} layout;

/* A Setup Data chunk is a run of Exclusive messages: F0, a variable-length size, the body. */
static void setup_voices(struct mss_synth *s, const uint8_t *p, uint32_t len, int handy)
{
    const uint8_t *end = p + len;

    while (p < end && (handy ? (end - p >= 2 && p[0] == 0xFF && p[1] == 0xF0) : *p == 0xF0)) {
        uint32_t n = 0;

        p += handy ? 2 : 1;
        if (handy) {
            n = p < end ? *p++ : 0; /* one size byte */
        } else {
            for (int i = 0; i < 4 && p < end; ++i) {
                uint8_t b = *p++;

                n = (n << 7) | (b & 0x7Fu);
                if (!(b & 0x80u)) {
                    break;
                }
            }
        }
        if (n > (uint32_t)(end - p)) {
            return;
        }
        emb_exclusive(s, p, n);
        p += n;
    }
}

static int open_track(trk *t, struct mss_synth *s, const uint8_t *b, size_t sz, layout *lay, int atr)
{
    int fmt, seq_type, hdr;
    size_t q;
    const uint8_t *st_info = NULL;
    size_t st_len = 0;

    memset(t, 0, sizeof *t);
    t->seq = NULL;
    if (sz < 6) {
        return MSS_ERR_FORMAT;
    }
    fmt = b[0];
    seq_type = b[1];
    t->atr = atr;
    t->dms = timebase_ms(b[atr ? 4 : 2]);
    t->gms = timebase_ms(b[atr ? 5 : 3]);
    if (fmt > 2 || (atr && fmt != 0)) {
        return 1; /* a format this loader does not know: skip the track */
    }
    if (t->dms == 0 || t->gms == 0) {
        return MSS_ERR_FORMAT;
    }
    t->mobile = fmt != 0;
    t->huff = fmt == 1;
    hdr = fmt == 0 ? 6 : 20;
    if (sz < (size_t)hdr) {
        return MSS_ERR_FORMAT;
    }
    for (int i = 0; i < 16; ++i) {
        chan_state *cs = &t->ch[i];

        cs->vel = fmt == 0 ? 100 : 64;
        cs->eng = NO_CH;
        cs->melody = NO_CH;
        if (fmt != 0) {
            cs->eng = (uint8_t)i;
        } else if (i < 4) {
            if (lay->next_melody < 15) {
                int m = lay->next_melody++;

                cs->melody = cs->eng = (uint8_t)(m < 9 ? m : m + 1);
            }
        }
    }
    for (q = (size_t)hdr; q + 8 <= sz;) {
        uint32_t len = be32(b + q + 4);

        if (len > sz - q - 8) {
            return MSS_ERR_FORMAT;
        }
        if (atr && memcmp(b + q, "Awa", 3) == 0) {
            pcm_add(s, b[q + 3], b[2], b[3], b + q + 8, len);
        } else if (memcmp(b + q, atr ? "Atsq" : "Mtsq", 4) == 0) {
            t->seq = b + q + 8;
            t->seq_end = t->seq + len;
        } else if (memcmp(b + q, "Mtsu", 4) == 0 && !atr) {
            setup_voices(s, b + q + 8, len, fmt == 0);
        } else if (memcmp(b + q, "Mtsp", 4) == 0 && !atr) {
            /* Stream PCM: Mwa chunks of [type 0x20][rate u16][ADPCM], the tag's fourth byte is the wave number */
            for (size_t w = q + 8; w + 8 <= q + 8 + len;) {
                uint32_t wl = be32(b + w + 4);

                if (wl > q + 8 + len - w - 8) {
                    break;
                }
                if (memcmp(b + w, "Mwa", 3) == 0 && wl > 3 && b[w + 8] == 0x20) {
                    pcm_add_rate(s, b[w + 3], (uint32_t)(b[w + 9] << 8 | b[w + 10]), b + w + 11, wl - 3);
                }
                w += 8 + (size_t)wl;
            }
        } else if (memcmp(b + q, atr ? "AspI" : "MspI", 4) == 0) {
            st_info = b + q + 8;
            st_len = len;
        }
        q += 8 + (size_t)len;
    }
    if (t->seq == NULL) {
        return MSS_ERR_FORMAT;
    }
    /* Start and Stop Point: "st:" and "sp:" followed by a 4-byte address in a Stream Sequence */
    if (st_info != NULL && seq_type == 0) {
        size_t i = 0;

        while (i + 7 <= st_len) {
            if (st_info[i] == 's' && (st_info[i + 1] == 't' || st_info[i + 1] == 'p') &&
                st_info[i + 2] == ':') {
                if (st_info[i + 1] == 't') {
                    t->has_st = 1;
                    t->st_addr = be32(st_info + i + 3);
                } else {
                    t->has_sp = 1;
                    t->sp_addr = be32(st_info + i + 3);
                }
                i += 7;
                if (i < st_len && st_info[i] == ',') {
                    ++i;
                }
            } else {
                break; /* phrase lists and sub-sequence lists are not used */
            }
        }
    }
    t->st_ms = t->sp_ms = NO_TIME;
    return tk_rewind(t) == 0 ? MSS_OK : MSS_ERR_FORMAT;
}

/* Finds the times of the Start and Stop Points by reading each track through once. */
static int scan_points(ctx *c, trk *tr, int n)
{
    for (int i = 0; i < n; ++i) {
        trk *t = &tr[i];
        int want_st = t->has_st, want_sp = t->has_sp;

        if (!want_st && !want_sp) {
            continue;
        }
        while (!t->done) {
            int r = step_track(t);

            if (r != MSS_OK) {
                return r;
            }
            if (t->ev.kind == R_EOS) {
                break;
            }
        }
        if (tk_rewind(t) != 0) {
            return MSS_ERR_FORMAT;
        }
        if (t->has_st && t->st_ms != NO_TIME && c->start_ms == 0) {
            c->start_ms = t->st_ms;
        }
        if (t->has_sp && t->sp_ms != NO_TIME && c->stop_ms == NO_TIME) {
            c->stop_ms = t->sp_ms;
        }
    }
    if (c->stop_ms != NO_TIME && c->stop_ms <= c->start_ms) {
        c->start_ms = 0;
        c->stop_ms = NO_TIME;
    }
    return MSS_OK;
}

int smaf_compile(struct mss_synth *s, const uint8_t *data, size_t len)
{
    trk tr[MAX_TRK];
    ctx c;
    layout lay = {0};
    const uint8_t *p, *end;
    uint32_t size;
    int n = 0, r = MSS_OK, first = 1;
    uint64_t end_ms = 0;

    s->nevents = 0;
    s->end_frame = 0;
    s->loaded = 0;
    s->old_fmt = 0;
    emb_reset(s);
    pcm_reset(s);
    if (len < 8 + 8 + 2 || memcmp(data, "MMMD", 4) != 0) {
        return MSS_ERR_FORMAT;
    }
    size = be32(data + 4);
    if (size < 2 || size > len - 8) {
        return MSS_ERR_FORMAT;
    }
    end = data + 8 + size - 2;
    if (crc16(data, 8 + size - 2) != be16(end)) {
        return MSS_ERR_FORMAT;
    }
    for (p = data + 8; (size_t)(end - p) >= 8;) {
        uint32_t clen = be32(p + 4);

        if (clen > (size_t)(end - p) - 8) {
            return MSS_ERR_FORMAT;
        }
        if (first && memcmp(p, "CNTI", 4) != 0) {
            return MSS_ERR_FORMAT;
        }
        first = 0;
        if (memcmp(p, "MTR\x05", 4) == 0) {
            s->old_fmt = 1;
        }
        if ((memcmp(p, "MTR", 3) == 0 || memcmp(p, "ATR", 3) == 0) && n < MAX_TRK) {
            r = open_track(&tr[n], s, p + 8, clen, &lay, p[0] == 'A');
            if (r < 0) {
                return r;
            }
            if (r == MSS_OK) {
                ++n;
            }
        }
        p += 8 + (size_t)clen;
    }
    if (n == 0) {
        return MSS_ERR_FORMAT;
    }

    c.s = s;
    c.rate = (uint64_t)s->cfg.rate_hz;
    c.start_ms = 0;
    c.stop_ms = NO_TIME;
    c.npe = 0;
    r = scan_points(&c, tr, n);
    for (int i = 0; i < n && r == MSS_OK; ++i) {
        r = advance(&c, &tr[i]);
    }
    while (r == MSS_OK) {
        trk *best = NULL;

        for (int i = 0; i < n; ++i) {
            if (!tr[i].done && (best == NULL || tr[i].t_ms < best->t_ms)) {
                best = &tr[i];
            }
        }
        if (best == NULL) {
            break;
        }
        r = flush_offs(&c, best->t_ms);
        if (r != MSS_OK) {
            break;
        }
        if (best->ev.kind == R_EOS) {
            best->done = 1;
            best->explicit_end = 1;
            best->end_ms = best->t_ms;
            continue;
        }
        r = apply(&c, best);
        if (r == MSS_OK) {
            r = advance(&c, best);
        }
    }
    if (r == MSS_OK) {
        for (int i = 0; i < n; ++i) {
            uint64_t e = tr[i].end_ms;

            if (!tr[i].explicit_end && tr[i].last_off_ms > e) {
                e = tr[i].last_off_ms;
            }
            if (e > end_ms) {
                end_ms = e;
            }
        }
        r = flush_offs(&c, end_ms);
    }
    if (r == MSS_OK) {
        r = put(&c, end_ms, EV_END, 0, 0, 0);
    }
    if (r == MSS_OK) {
        r = to_frame(&c, end_ms, &s->end_frame);
    }
    if (r != MSS_OK) {
        s->nevents = 0;
        s->end_frame = 0;
        return r;
    }
    s->loaded = 1;
    return MSS_OK;
}
