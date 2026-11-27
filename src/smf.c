/* SPDX-License-Identifier: MIT */
/* Standard MIDI File (format 0 and 1) to a time-ordered event stream. */
#include "internal.h"

#define MAX_TRACKS 32

typedef struct {
    const uint8_t *p;
    const uint8_t *end;
    uint32_t tick; /* absolute tick of the next event */
    uint8_t status;
    int done;
} trk;

typedef struct {
    uint64_t base_frame;
    uint32_t base_tick;
    uint32_t tempo; /* microseconds per quarter note */
    uint32_t ppq;
    uint32_t rate;
} timing;

static uint32_t be16(const uint8_t *p) { return ((uint32_t)p[0] << 8) | p[1]; }
static uint32_t be32(const uint8_t *p) { return (be16(p) << 16) | be16(p + 2); }

static int read_vlq(trk *t, uint32_t *out)
{
    uint32_t v = 0;

    for (int i = 0; i < 4; ++i) {
        uint8_t b;

        if (t->p >= t->end) {
            return -1;
        }
        b = *t->p++;
        v = (v << 7) | (b & 0x7Fu);
        if (!(b & 0x80u)) {
            *out = v;
            return 0;
        }
    }
    return -1;
}

static int read_delta(trk *t)
{
    uint32_t d;

    if (t->p >= t->end) {
        t->done = 1;
        return 0;
    }
    if (read_vlq(t, &d) != 0) {
        return -1;
    }
    t->tick += d;
    return 0;
}

static int frame_at(const timing *tm, uint32_t tick, uint32_t *out)
{
    uint64_t us = ((uint64_t)(tick - tm->base_tick) * tm->tempo) / tm->ppq;
    uint64_t f = tm->base_frame + (us * tm->rate) / 1000000u;

    if (f > 0xFFFFFFFFu) {
        return -1;
    }
    *out = (uint32_t)f;
    return 0;
}

int mss_emit(struct mss_synth *s, uint32_t frame, int type, int ch, int a, int b)
{
    mss_event *e;

    if (s->nevents >= s->event_cap) {
        return MSS_ERR_NOMEM;
    }
    e = &s->events[s->nevents++];
    e->frame = frame;
    e->type = (uint8_t)type;
    e->ch = (uint8_t)ch;
    e->a = (uint8_t)a;
    e->b = (uint8_t)b;
    return MSS_OK;
}

/* Consumes one event of track t, which is due at tick t->tick. */
static int step_track(struct mss_synth *s, trk *t, timing *tm)
{
    uint32_t frame;
    uint8_t b;
    int r;

    if (frame_at(tm, t->tick, &frame) != 0 || t->p >= t->end) {
        return MSS_ERR_FORMAT;
    }
    b = *t->p;
    if (b & 0x80u) {
        t->p++;
        if (b < 0xF0u) {
            t->status = b;
        } else {
            t->status = 0;
            if (b == 0xFFu) {
                uint8_t type;
                uint32_t len;

                if (t->p >= t->end) {
                    return MSS_ERR_FORMAT;
                }
                type = *t->p++;
                if (read_vlq(t, &len) != 0 || len > (uint32_t)(t->end - t->p)) {
                    return MSS_ERR_FORMAT;
                }
                if (type == 0x2F) {
                    t->done = 1;
                } else if (type == 0x51 && len == 3) {
                    uint32_t tempo = ((uint32_t)t->p[0] << 16) | ((uint32_t)t->p[1] << 8) | t->p[2];

                    if (tempo != 0) {
                        tm->base_frame = frame;
                        tm->base_tick = t->tick;
                        tm->tempo = tempo;
                    }
                }
                t->p += len;
            } else if (b == 0xF0u || b == 0xF7u) {
                uint32_t len;

                if (read_vlq(t, &len) != 0 || len > (uint32_t)(t->end - t->p)) {
                    return MSS_ERR_FORMAT;
                }
                t->p += len;
            } else {
                return MSS_ERR_FORMAT; /* system common messages do not occur in a file */
            }
            goto next;
        }
    } else if (t->status == 0) {
        return MSS_ERR_FORMAT; /* running status with nothing to run */
    }

    {
        int st = t->status >> 4;
        int ch = t->status & 15;
        int d1, d2 = 0;
        int two = (st != 0xC && st != 0xD);

        if ((size_t)(t->end - t->p) < (size_t)(two ? 2 : 1)) {
            return MSS_ERR_FORMAT;
        }
        d1 = *t->p++ & 0x7F;
        if (two) {
            d2 = *t->p++ & 0x7F;
        }
        r = MSS_OK;
        switch (st) {
        case 0x8:
            r = mss_emit(s, frame, EV_NOTE_OFF, ch, d1, 0);
            break;
        case 0x9:
            r = d2 ? mss_emit(s, frame, EV_NOTE_ON, ch, d1, d2) : mss_emit(s, frame, EV_NOTE_OFF, ch, d1, 0);
            break;
        case 0xB:
            if (d1 == 0 || d1 == 6 || d1 == 7 || d1 == 10 || d1 == 11 || d1 == 32 || d1 == 64 || d1 == 120 ||
                d1 == 38 || d1 == 100 || d1 == 101 || d1 == 121 || d1 == 123) {
                r = mss_emit(s, frame, EV_CC, ch, d1, d2);
            }
            break;
        case 0xC:
            r = mss_emit(s, frame, EV_PROGRAM, ch, d1, 0);
            break;
        case 0xE:
            r = mss_emit(s, frame, EV_BEND, ch, d1, d2);
            break;
        default:
            break; /* aftertouch is not used */
        }
        if (r != MSS_OK) {
            return r;
        }
    }

next:
    if (t->p >= t->end) {
        t->done = 1;
    } else if (!t->done && read_delta(t) != 0) {
        return MSS_ERR_FORMAT;
    }
    return MSS_OK;
}

int smf_compile(struct mss_synth *s, const uint8_t *data, size_t len)
{
    trk tracks[MAX_TRACKS];
    timing tm;
    uint32_t ntrks, fmt, div, end_tick = 0, end_frame;
    const uint8_t *p, *end = data + len;
    int n = 0, r;

    s->old_fmt = 0;
    s->nevents = 0;
    s->end_frame = 0;
    s->loaded = 0;
    emb_reset(s);
    pcm_reset(s);
    if (len < 14 || data[0] != 'M' || data[1] != 'T' || data[2] != 'h' || data[3] != 'd' ||
        be32(data + 4) < 6) {
        return MSS_ERR_FORMAT;
    }
    fmt = be16(data + 8);
    ntrks = be16(data + 10);
    div = be16(data + 12);
    if (fmt > 1 || ntrks == 0 || ntrks > MAX_TRACKS || div == 0 || (div & 0x8000u)) {
        return MSS_ERR_FORMAT;
    }
    tm.base_frame = 0;
    tm.base_tick = 0;
    tm.tempo = 500000;
    tm.ppq = div;
    tm.rate = (uint32_t)s->cfg.rate_hz;

    if (be32(data + 4) > len - 8) {
        return MSS_ERR_FORMAT;
    }
    p = data + 8 + be32(data + 4);
    while (n < (int)ntrks) {
        uint32_t clen;
        trk *t = &tracks[n];

        if ((size_t)(end - p) < 8) {
            return MSS_ERR_FORMAT;
        }
        clen = be32(p + 4);
        if (p[0] != 'M' || p[1] != 'T' || p[2] != 'r' || p[3] != 'k') {
            if (clen > (size_t)(end - p) - 8) { /* an unknown chunk */
                return MSS_ERR_FORMAT;
            }
            p += 8 + (size_t)clen;
            continue;
        }
        p += 8;
        t->p = p;
        t->end = ((size_t)(end - p) < clen) ? end : p + clen;
        t->tick = 0;
        t->status = 0;
        t->done = 0;
        p = t->end;
        if (t->p >= t->end) {
            t->done = 1;
        } else if (read_delta(t) != 0) {
            return MSS_ERR_FORMAT;
        }
        ++n;
    }

    for (;;) {
        trk *best = NULL;

        for (int i = 0; i < n; ++i) {
            if (!tracks[i].done && (best == NULL || tracks[i].tick < best->tick)) {
                best = &tracks[i];
            }
        }
        if (best == NULL) {
            break;
        }
        if (best->tick > end_tick) {
            end_tick = best->tick;
        }
        r = step_track(s, best, &tm);
        if (r != MSS_OK) {
            s->nevents = 0;
            return r;
        }
    }
    for (int i = 0; i < n; ++i) {
        if (tracks[i].tick > end_tick) {
            end_tick = tracks[i].tick;
        }
    }
    if (frame_at(&tm, end_tick, &end_frame) != 0) {
        s->nevents = 0;
        return MSS_ERR_FORMAT;
    }
    r = mss_emit(s, end_frame, EV_END, 0, 0, 0);
    if (r != MSS_OK) {
        s->nevents = 0;
        return r;
    }
    s->end_frame = end_frame;
    s->loaded = 1;
    return MSS_OK;
}
