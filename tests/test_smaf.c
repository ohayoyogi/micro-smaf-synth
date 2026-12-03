/* SPDX-License-Identifier: MIT */
#include "mss/mss.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int failures;

#define CHECK(cond)                                                          \
    do {                                                                     \
        if (!(cond)) {                                                       \
            fprintf(stderr, "test_smaf.c:%d: check failed: %s\n", __LINE__, #cond); \
            ++failures;                                                      \
        }                                                                    \
    } while (0)

#define RATE 22050

static _Alignas(8) unsigned char fast_mem[16384];
static _Alignas(8) unsigned char bulk_mem[1 << 16];

static mss_synth *make(void)
{
    mss_config cfg = {RATE, 1, 16};

    return mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem);
}

/* ---- a small SMAF builder (written from the specification) ---- */

typedef struct {
    uint8_t d[8192];
    size_t n;
} buf;

static const char *seed_dir; /* when set, the files built here are also written there as fuzzing seeds */

static void seed_write(const char *name, const buf *b)
{
    char path[512];
    FILE *f;

    if (!seed_dir) {
        return;
    }
    snprintf(path, sizeof path, "%s/%s", seed_dir, name);
    f = fopen(path, "wb");
    if (f) {
        fwrite(b->d, 1, b->n, f);
        fclose(f);
    }
}

static void put8(buf *b, int v) { b->d[b->n++] = (uint8_t)v; }
static void put32(buf *b, uint32_t v) { put8(b, v >> 24); put8(b, v >> 16); put8(b, v >> 8); put8(b, v); }
static void putid(buf *b, const char *id) { memcpy(b->d + b->n, id, 4); b->n += 4; }
static void patch32(buf *b, size_t at, uint32_t v)
{
    b->d[at] = (uint8_t)(v >> 24); b->d[at + 1] = (uint8_t)(v >> 16);
    b->d[at + 2] = (uint8_t)(v >> 8); b->d[at + 3] = (uint8_t)v;
}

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

static void file_begin(buf *b)
{
    b->n = 0;
    putid(b, "MMMD");
    put32(b, 0);
    putid(b, "CNTI");
    put32(b, 5);
    put8(b, 0); put8(b, 0x34); put8(b, 0); put8(b, 0); put8(b, 0);
}

static void file_end(buf *b)
{
    put8(b, 0); put8(b, 0);
    patch32(b, 4, (uint32_t)(b->n - 8));
    uint16_t c = crc16(b->d, b->n - 2);

    b->d[b->n - 2] = (uint8_t)(c >> 8);
    b->d[b->n - 1] = (uint8_t)c;
}

/* Starts a Score Track; returns the offset of its size field. */
static size_t track_begin(buf *b, int num, int fmt, int tbd, int tbg)
{
    size_t at;

    putid(b, "MTR\0");
    b->d[b->n - 1] = (uint8_t)num;
    at = b->n;
    put32(b, 0);
    put8(b, fmt); put8(b, 0); put8(b, tbd); put8(b, tbg);
    return at;
}

static void track_end(buf *b, size_t at) { patch32(b, at, (uint32_t)(b->n - at - 4)); }

static void vlq(buf *b, uint32_t v)
{
    uint8_t t[4];
    int n = 0;

    t[n++] = v & 0x7F;
    while ((v >>= 7) != 0) {
        t[n++] = (uint8_t)(0x80 | (v & 0x7F));
    }
    while (n > 0) {
        put8(b, t[--n]);
    }
}

/* Handy Phone Standard duration: 1 byte up to 127, otherwise 2 bytes of v - 128. */
static void dur_h(buf *b, uint32_t v)
{
    if (v < 128) {
        put8(b, v);
    } else {
        v -= 128;
        put8(b, 0x80 | (v >> 7));
        put8(b, v & 0x7F);
    }
}

/* NOP after `d` units, then End of Sequence (four zero bytes). */
static void handy_end(buf *b, uint32_t d)
{
    dur_h(b, d); put8(b, 0xFF); put8(b, 0x00);
    put8(b, 0); put8(b, 0); put8(b, 0); put8(b, 0);
}

/* Mobile Standard track with 16 zero channel-status bytes, then a sequence chunk. */
static size_t mobile_begin(buf *b, int num, int fmt, int tbd, int tbg)
{
    size_t at = track_begin(b, num, fmt, tbd, tbg);

    memset(b->d + b->n, 0, 16);
    b->n += 16;
    return at;
}

static size_t chunk_begin(buf *b, const char *id)
{
    size_t at;

    putid(b, id);
    at = b->n;
    put32(b, 0);
    return at;
}

static void chunk_end(buf *b, size_t at) { patch32(b, at, (uint32_t)(b->n - at - 4)); }

/* ---- helpers ---- */

static int render_ms(mss_synth *s, int ms, int *crossings)
{
    static int16_t tmp[512];
    long left = (long)ms * RATE / 1000;
    int peak = 0, prev = 0;

    if (crossings) {
        *crossings = 0;
    }
    while (left > 0) {
        size_t n = left > 512 ? 512 : (size_t)left;

        mss_render(s, tmp, n);
        for (size_t i = 0; i < n; ++i) {
            int v = tmp[i];

            if (abs(v) > peak) {
                peak = abs(v);
            }
            if (crossings && ((v > 0) != (prev > 0)) && v != 0) {
                ++*crossings;
            }
            prev = v;
        }
        left -= (long)n;
    }
    return peak;
}

/* Mobile Standard, Format 2: a note on channel 0 for 500 ms, End of Sequence at 600 ms. */
static void mobile_note(buf *b, int fmt_plain)
{
    size_t t, q;

    file_begin(b);
    t = mobile_begin(b, 5, fmt_plain, 0, 0);
    q = chunk_begin(b, "Mtsq");
    vlq(b, 0); put8(b, 0x90); put8(b, 60); put8(b, 100); vlq(b, 500);
    vlq(b, 600); put8(b, 0xFF); put8(b, 0x2F); put8(b, 0);
    chunk_end(b, q);
    track_end(b, t);
    file_end(b);
}

static void stream_file(buf *b)
{
    size_t t, q;

    file_begin(b);
    t = mobile_begin(b, 5, 2, 0, 0);
    q = chunk_begin(b, "Mtsp");
    putid(b, "Mwa\1");
    put32(b, 3 + 100);
    put8(b, 0x20); put8(b, 0x1F); put8(b, 0x40); /* ADPCM, 8000 Hz */
    for (int i = 0; i < 100; ++i) {
        put8(b, (i & 8) ? 0xFF : 0x77);
    }
    chunk_end(b, q);
    q = chunk_begin(b, "Mtsq");
    vlq(b, 0); put8(b, 0x90); put8(b, 0); put8(b, 100); vlq(b, 200);
    vlq(b, 300); put8(b, 0xFF); put8(b, 0x2F); put8(b, 0);
    chunk_end(b, q);
    track_end(b, t);
    file_end(b);
}

static void test_mobile_basic(void)
{
    buf b;
    mss_synth *s = make();

    mobile_note(&b, 2);
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(mss_duration_ms(s) == 600);
    mss_start(s, 1);
    CHECK(render_ms(s, 300, NULL) > 1000);
    render_ms(s, 600, NULL);
    CHECK(mss_finished(s) == 1);
}

/* Two notes of one key on channel 0: the first lasts 300 ms; the second starts at second_on for 400 ms. */
static void same_key_pair(buf *b, int second_on)
{
    size_t t, q;

    file_begin(b);
    t = mobile_begin(b, 5, 2, 0, 0);
    q = chunk_begin(b, "Mtsq");
    vlq(b, 0); put8(b, 0x90); put8(b, 60); put8(b, 100); vlq(b, 300);
    vlq(b, (uint32_t)second_on); put8(b, 0x90); put8(b, 60); put8(b, 100); vlq(b, 400);
    vlq(b, 800 - (uint32_t)second_on); put8(b, 0xFF); put8(b, 0x2F); put8(b, 0);
    chunk_end(b, q);
    track_end(b, t);
    file_end(b);
}

/* With held_note set, a note-on for a key that is still sounding is ignored, but one that starts as the
 * previous note ends plays. */
static void test_same_key_overlap(void)
{
    static mss_profile held;
    buf b;
    mss_synth *s = make();
    int overlapped, adjacent, alone;

    held = *mss_default_profile();
    held.held_note = 1;
    CHECK(mss_set_profile(s, &held) == MSS_OK);

    same_key_pair(&b, 100);
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    mss_start(s, 1);
    render_ms(s, 450, NULL);
    overlapped = render_ms(s, 100, NULL);

    same_key_pair(&b, 300);
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    mss_rewind(s);
    mss_start(s, 1);
    render_ms(s, 450, NULL);
    adjacent = render_ms(s, 100, NULL);

    same_key_pair(&b, 700); /* the second note starts after the window: only the first one is heard in it */
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    mss_rewind(s);
    mss_start(s, 1);
    render_ms(s, 450, NULL);
    alone = render_ms(s, 100, NULL);

    CHECK(abs(overlapped - alone) <= 4 + alone / 10); /* the overlapping note-on changed nothing */
    CHECK(adjacent > alone * 2 + 100); /* the one at the end of the first note did */
}


/* A bare sine in every program, so that sign changes count the pitch and nothing else. */
static void sine_programs(mss_synth *s)
{
    mss_patch p;

    memset(&p, 0, sizeof p);
    p.n_ops = 2;
    p.alg = 1;
    p.op[0] = (mss_op){.multi = 1, .ar = 15, .rr = 8};
    p.op[1] = (mss_op){.multi = 1, .ar = 15, .rr = 8, .wave = 23};   /* wave 23 is silent */
    for (int i = 0; i < MSS_PATCH_PROGRAMS; ++i) {
        CHECK(mss_set_patch(s, 0, i, &p, sizeof p) == MSS_OK);
    }
}

static void test_handy_basic(void)
{
    buf b;
    mss_synth *s = make();
    size_t t, q;
    int c0, c1;

    /* A in the Mid High octave (440 Hz) for 400 ms; timebase 10 ms; EOS as four zero bytes. */
    file_begin(&b);
    t = track_begin(&b, 1, 0, 0x10, 0x10);
    put8(&b, 0); put8(&b, 0);
    q = chunk_begin(&b, "Mtsq");
    dur_h(&b, 0); put8(&b, 0x20 | 9); dur_h(&b, 40);
    handy_end(&b, 50);
    chunk_end(&b, q);
    track_end(&b, t);
    file_end(&b);
    sine_programs(s);
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(mss_duration_ms(s) == 500);
    mss_start(s, 1);
    CHECK(render_ms(s, 400, &c0) > 1000);
    /* ~880 sign changes per second for a bare sine */
    CHECK(c0 > 200 && c0 < 600);

    /* Octave shift +1 doubles the frequency. */
    file_begin(&b);
    t = track_begin(&b, 1, 0, 0x10, 0x10);
    put8(&b, 0); put8(&b, 0);
    q = chunk_begin(&b, "Mtsq");
    dur_h(&b, 0); put8(&b, 0x00); put8(&b, 0x32); put8(&b, 0x01); /* ch0 octave shift +1 */
    dur_h(&b, 0); put8(&b, 0x20 | 9); dur_h(&b, 40);
    handy_end(&b, 50);
    chunk_end(&b, q);
    track_end(&b, t);
    file_end(&b);
    s = make();
    sine_programs(s);
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    mss_start(s, 1);
    render_ms(s, 400, &c1);
    CHECK(c1 > c0 * 3 / 2);
}

static void test_durations(void)
{
    buf b;
    mss_synth *s = make();
    size_t t, q;

    /* Handy: a 2-byte duration of 300 units of 4 ms = 1200 ms, then End of Sequence. */
    file_begin(&b);
    t = track_begin(&b, 1, 0, 0x02, 0x02);
    put8(&b, 0); put8(&b, 0);
    q = chunk_begin(&b, "Mtsq");
    dur_h(&b, 0); put8(&b, 0x20 | 1); dur_h(&b, 1);
    handy_end(&b, 300);
    chunk_end(&b, q);
    track_end(&b, t);
    file_end(&b);
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(mss_duration_ms(s) == 1200);
}

static void huff_tree(buf *out, int *bits, int lo, int n)
{
    /* complete binary tree over 256 leaves, pre-order, written MSB first */
    (void)out; (void)bits; (void)lo; (void)n;
}

static void putbit(buf *b, size_t base, int *nbits, int bit)
{
    if ((*nbits & 7) == 0) {
        b->d[base + (size_t)(*nbits >> 3)] = 0;
    }
    if (bit) {
        b->d[base + (size_t)(*nbits >> 3)] |= (uint8_t)(0x80u >> (*nbits & 7));
    }
    ++*nbits;
}

static void put_tree(buf *b, size_t base, int *nbits, int depth, int prefix)
{
    if (depth == 8) {
        putbit(b, base, nbits, 0);
        for (int i = 7; i >= 0; --i) {
            putbit(b, base, nbits, (prefix >> i) & 1);
        }
        return;
    }
    putbit(b, base, nbits, 1);
    put_tree(b, base, nbits, depth + 1, prefix << 1);
    put_tree(b, base, nbits, depth + 1, (prefix << 1) | 1);
}

static void test_huffman(void)
{
    buf plain, huff, body;
    mss_synth *s = make();
    size_t t, q, base;
    int nbits = 0;

    (void)huff_tree;
    mobile_note(&plain, 2);
    /* take the Mtsq body out of the plain file */
    {
        size_t i = 0;

        while (memcmp(plain.d + i, "Mtsq", 4) != 0) {
            ++i;
        }
        body.n = (size_t)((plain.d[i + 4] << 24) | (plain.d[i + 5] << 16) | (plain.d[i + 6] << 8) | plain.d[i + 7]);
        memcpy(body.d, plain.d + i + 8, body.n);
    }
    file_begin(&huff);
    t = mobile_begin(&huff, 5, 1, 0, 0);
    q = chunk_begin(&huff, "Mtsq");
    put32(&huff, (uint32_t)body.n);
    base = huff.n;
    put_tree(&huff, base, &nbits, 0, 0);
    for (size_t i = 0; i < body.n; ++i) {
        for (int k = 7; k >= 0; --k) {
            if (i == 0 && k == 7 && (nbits & 7)) {
                nbits = (nbits + 7) & ~7; /* the coded data starts on a byte boundary */
            }
            putbit(&huff, base, &nbits, (body.d[i] >> k) & 1);
        }
    }
    huff.n = base + (size_t)((nbits + 7) >> 3);
    chunk_end(&huff, q);
    track_end(&huff, t);
    file_end(&huff);
    seed_write("huffman.mmf", &huff);
    CHECK(mss_load_smaf(s, huff.d, huff.n) == MSS_OK);
    CHECK(mss_duration_ms(s) == 600);
    mss_start(s, 1);
    CHECK(render_ms(s, 300, NULL) > 1000);
}

static void test_start_stop(void)
{
    buf b;
    mss_synth *s = make();
    size_t t, q, m, a1, a2, a3, base;

    /* three notes at 0, 100 and 200 ms (1 ms units); play from the second to the third */
    file_begin(&b);
    t = mobile_begin(&b, 5, 2, 0, 0);
    m = chunk_begin(&b, "MspI");
    put8(&b, 's'); put8(&b, 't'); put8(&b, ':');
    q = b.n;
    put32(&b, 0);
    put8(&b, ','); put8(&b, 's'); put8(&b, 'p'); put8(&b, ':');
    a3 = b.n;
    put32(&b, 0);
    chunk_end(&b, m);
    q = q; /* the offsets are patched below */
    {
        size_t st_at = q, sp_at = a3;

        m = chunk_begin(&b, "Mtsq");
        base = b.n;
        a1 = b.n - base; vlq(&b, 0); put8(&b, 0x90); put8(&b, 60); put8(&b, 100); vlq(&b, 30);
        a2 = b.n - base; vlq(&b, 100); put8(&b, 0x90); put8(&b, 62); put8(&b, 100); vlq(&b, 50);
        a3 = b.n - base; vlq(&b, 100); put8(&b, 0x90); put8(&b, 64); put8(&b, 100); vlq(&b, 30);
        vlq(&b, 100); put8(&b, 0xFF); put8(&b, 0x2F); put8(&b, 0);
        chunk_end(&b, m);
        patch32(&b, st_at, (uint32_t)a2);
        patch32(&b, sp_at, (uint32_t)a3);
    }
    (void)a1;
    track_end(&b, t);
    file_end(&b);
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(mss_duration_ms(s) == 100);
    mss_start(s, 1);
    CHECK(render_ms(s, 60, NULL) > 1000);
}

static void test_handy_drum(void)
{
    buf b;
    mss_synth *s = make();
    size_t t, q;

    /* Bank Select 0x80 (control 0x1), then Program Change 38 (a snare), then a note */
    file_begin(&b);
    t = track_begin(&b, 1, 0, 0x10, 0x10);
    put8(&b, 0); put8(&b, 0);
    q = chunk_begin(&b, "Mtsq");
    dur_h(&b, 0); put8(&b, 0x00); put8(&b, 0x31); put8(&b, 0x80);
    dur_h(&b, 0); put8(&b, 0x00); put8(&b, 0x30); put8(&b, 38);
    dur_h(&b, 0); put8(&b, 0x20 | 9); dur_h(&b, 20);
    handy_end(&b, 30);
    chunk_end(&b, q);
    track_end(&b, t);
    file_end(&b);
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    mss_start(s, 1);
    CHECK(render_ms(s, 100, NULL) > 500);
}

static void test_malformed(void)
{
    buf b;
    mss_synth *s = make();

    mobile_note(&b, 2);
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(mss_load_smaf(s, b.d, 10) == MSS_ERR_FORMAT);
    CHECK(mss_load_smaf(s, b.d, b.n - 1) == MSS_ERR_FORMAT);
    b.d[b.n - 4] ^= 1; /* damage the body: the CRC no longer matches */
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_ERR_FORMAT);
    b.d[b.n - 4] ^= 1;
    b.d[0] = 'X';
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_ERR_FORMAT);
    CHECK(mss_duration_ms(s) == -1);

    /* a file with no Score Track */
    file_begin(&b);
    file_end(&b);
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_ERR_FORMAT);
}


/* A VM5 FM voice (algorithm 0, two operators) in the header form 43 79 07 7F 01 msb lsb pc key 00. */
static void put_voice(buf *b, int msb, int lsb, int pc, int key)
{
    static const uint8_t v[] = {
        0x43, 0x79, 0x07, 0x7F, 0x01, 0, 0, 0, 0, 0x00,
        0x00, 0x09, 0x00,                                /* DrumKey, PANPOT 1 / BO 1 (no shift), ALG 0 */
        0x00, 0xF4, 0xF0, 0x18, 0x00, 0x10, 0x00,        /* op0: RR 15 DR 4 AR 15 SL 0 TL 6 MULTI 1 */
        0x00, 0xF4, 0xF0, 0x08, 0x00, 0x20, 0x08};       /* op1: TL 2, MULTI 2, WS 1 */
    uint8_t m[sizeof v + 1];

    memcpy(m, v, sizeof v);
    m[5] = (uint8_t)msb; m[6] = (uint8_t)lsb; m[7] = (uint8_t)pc; m[8] = (uint8_t)key;
    m[sizeof v] = 0xF7;
    vlq(b, sizeof m);
    memcpy(b->d + b->n, m, sizeof m);
    b->n += sizeof m;
}

static int vmsb = 124, vpc = 5, vkey = 0;

static void emb_file(buf *b, int msb, int in_setup)
{
    size_t t, q;

    file_begin(b);
    t = mobile_begin(b, 5, 2, 0, 0);
    if (in_setup) {
        q = chunk_begin(b, "Mtsu");
        put8(b, 0xF0);
        put_voice(b, vmsb, 3, vpc, vkey);
        chunk_end(b, q);
    }
    q = chunk_begin(b, "Mtsq");
    if (!in_setup) {
        vlq(b, 0); put8(b, 0xF0);
        put_voice(b, vmsb, 3, vpc, vkey);
    }
    vlq(b, 0); put8(b, 0xB0); put8(b, 0); put8(b, msb);
    vlq(b, 0); put8(b, 0xB0); put8(b, 32); put8(b, 3);
    vlq(b, 0); put8(b, 0xC0); put8(b, vmsb == 125 ? 0 : 5);
    vlq(b, 0); put8(b, 0x90); put8(b, 60); put8(b, 100); vlq(b, 300);
    vlq(b, 400); put8(b, 0xFF); put8(b, 0x2F); put8(b, 0);
    chunk_end(b, q);
    track_end(b, t);
    file_end(b);
}

static int render_all(mss_synth *s, int16_t *out, size_t n)
{
    mss_start(s, 1);
    return mss_render(s, out, n) == (size_t)n;
}

static void test_embedded_voice(void)
{
    static int16_t a[8820], c[8820], d[8820], e[8820];
    buf b;
    mss_synth *s = make();
    mss_patch p;

    /* the same voice, set through the API and played as program 5 */
    memset(&p, 0, sizeof p);
    p.n_ops = 2;
    p.trim = 0;
    p.op[0] = (mss_op){.rr = 15, .dr = 4, .ar = 15, .tl = 6, .multi = 1};
    p.op[1] = (mss_op){.rr = 15, .dr = 4, .ar = 15, .tl = 2, .multi = 2, .wave = 1};
    emb_file(&b, 124, 1);
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, a, 8820));
    s = make();
    emb_file(&b, 0, 1);
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, c, 8820));
    CHECK(memcmp(a, c, sizeof a) != 0); /* MSB 0 keeps the built-in program */
    s = make();
    emb_file(&b, 124, 0);
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, d, 8820));
    CHECK(memcmp(a, d, sizeof a) == 0); /* an in-sequence Exclusive gives the same voice */

    s = make();
    CHECK(mss_set_patch(s, 0, 5, &p, sizeof p) == MSS_OK);
    emb_file(&b, 0, 0);
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, e, 8820));
    {
        int worst = 0;

        /* an embedded voice is as loud as a patch with trim 0, times the profile's gain for embedded voices */
        const double emb = 16384.0 / mss_default_profile()->emb_gain_q14;

        for (int i = 0; i < 8820; ++i) {
            int d2 = (int)(e[i] * emb) - a[i];

            worst = d2 < 0 ? (-d2 > worst ? -d2 : worst) : (d2 > worst ? d2 : worst);
        }
        CHECK(worst <= 3);
    }

    /* an unregistered LSB falls back */
    emb_file(&b, 124, 1);
    for (size_t i = 0; i + 3 < (size_t)b.n; ++i) {
        if (b.d[i] == 0xB0 && b.d[i + 1] == 32) {
            b.d[i + 2] = 9;
        }
    }
    {
        uint16_t crc = crc16(b.d, b.n - 2);

        b.d[b.n - 2] = (uint8_t)(crc >> 8);
        b.d[b.n - 1] = (uint8_t)crc;
    }
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, d, 8820));
    CHECK(memcmp(c, d, sizeof c) == 0);

    /* a drum-bank voice (MSB 125) is picked by the note number, whatever the program */
    vmsb = 125; vpc = 0; vkey = 60;
    emb_file(&b, 125, 1);
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, d, 8820));
    CHECK(memcmp(a, d, sizeof a) == 0);
    vkey = 61; /* no voice for note 60: the built-in program 0 plays */
    emb_file(&b, 125, 1);
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, d, 8820));
    CHECK(memcmp(a, d, sizeof a) != 0);
    vmsb = 124; vpc = 5; vkey = 0;
}


/* A MA-2 voice and the PCM Audio Track of a Handy Phone Standard file. */
static const uint8_t ma2_voice[] = {0x43, 0x03, 0x00, 0x82, 0x3A, 0x60, 0x01, 0x01, 0x78, 0xB7, 0x10, 0xA2,
                                    0x11, 0x70, 0xF0, 0x00, 0xA0, 0x00, 0xF7};

static void handy_note_file(buf *b, int setup, int select, int in_seq)
{
    size_t t, q;

    file_begin(b);
    t = track_begin(b, 1, 0, 0x10, 0x10);
    put8(b, 0); put8(b, 0);
    if (setup) {
        q = chunk_begin(b, "Mtsu");
        put8(b, 0xFF); put8(b, 0xF0); put8(b, sizeof ma2_voice);
        for (size_t i = 0; i < sizeof ma2_voice; ++i) {
            put8(b, ma2_voice[i]);
        }
        chunk_end(b, q);
    }
    q = chunk_begin(b, "Mtsq");
    if (in_seq) {
        dur_h(b, 0); put8(b, 0xFF); put8(b, 0xF0); put8(b, sizeof ma2_voice);
        for (size_t i = 0; i < sizeof ma2_voice; ++i) {
            put8(b, ma2_voice[i]);
        }
    }
    if (select) {
        dur_h(b, 0); put8(b, 0x00); put8(b, 0x31); put8(b, 0x82); /* bank 0x82 */
        dur_h(b, 0); put8(b, 0x00); put8(b, 0x30); put8(b, 0x3A); /* program 0x3A */
    }
    dur_h(b, 0); put8(b, 0x20 | 9); dur_h(b, 40);
    handy_end(b, 50);
    chunk_end(b, q);
    track_end(b, t);
    file_end(b);
}

static void atr_file(buf *b, int wave_id, int fmt_byte)
{
    size_t t, q;

    file_begin(b);
    putid(b, "ATR\0");
    t = b->n;
    put32(b, 0);
    put8(b, 0); put8(b, 0); put8(b, fmt_byte); put8(b, 0); put8(b, 0x10); put8(b, 0x10);
    q = chunk_begin(b, "Atsq");
    dur_h(b, 0); put8(b, 0x00 | wave_id); dur_h(b, 20); /* channel 0, 200 ms */
    handy_end(b, 30);
    chunk_end(b, q);
    putid(b, "Awa\1");
    put32(b, 200);
    for (int i = 0; i < 200; ++i) {
        put8(b, (i & 8) ? 0xFF : 0x77); /* a square-ish wave that swings both ways */
    }
    track_end(b, t);
    file_end(b);
}

static void test_handy_ma2_and_atr(void)
{
    static int16_t a[8820], c[8820], d[8820];
    buf b;
    mss_synth *s;
    long e;

    /* the voice is picked by bank and program from Setup Data or from the sequence, with the same result */
    handy_note_file(&b, 0, 1, 0);
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, a, 8820));
    handy_note_file(&b, 1, 1, 0);
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, c, 8820));
    CHECK(memcmp(a, c, sizeof a) != 0);
    handy_note_file(&b, 0, 1, 1);
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, d, 8820));
    CHECK(memcmp(c, d, sizeof c) == 0);
    handy_note_file(&b, 1, 0, 0); /* defined but not selected */
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, d, 8820));
    CHECK(memcmp(a, d, sizeof a) == 0 || memcmp(c, d, sizeof c) != 0);

    /* an ADPCM wave sounds for its gate time and then stops */
    atr_file(&b, 1, 0x11);
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(mss_duration_ms(s) >= 200);
    mss_start(s, 1);
    e = 0;
    for (int i = 0; i < 4410; ++i) {
        int16_t x;

        mss_render(s, &x, 1);
        e += x < 0 ? -x : x;
    }
    CHECK(e > 4410L * 50);
    for (int i = 0; i < 2205; ++i) { /* 200 ms to 300 ms */
        int16_t x;

        mss_render(s, &x, 1);
        CHECK(x == 0 || i < 1);
    }
    atr_file(&b, 2, 0x11); /* no such wave */
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    mss_start(s, 1);
    for (int i = 0; i < 4410; ++i) {
        int16_t x;

        mss_render(s, &x, 1);
        CHECK(x == 0);
    }
    atr_file(&b, 1, 0x01); /* offset-binary PCM is not played */
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    mss_start(s, 1);
    for (int i = 0; i < 4410; ++i) {
        int16_t x;

        mss_render(s, &x, 1);
        CHECK(x == 0);
    }

    /* mss_rewind stops an active PCM Audio Track wave */
    atr_file(&b, 1, 0x11);
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    mss_start(s, 1);
    CHECK(render_ms(s, 50, NULL) > 100);
    mss_stop(s);
    mss_rewind(s);
    {
        int16_t drain[16];

        mss_render(s, drain, 16); /* control commands take effect on the next block */
    }
    CHECK(render_ms(s, 50, NULL) == 0);
}

static void ma2_am_file(buf *b, int lfo, int op1_b4)
{
    /* 2-op alg 0: op0 muted (TL 63), op1 carrier (TL 0, EGT=1, AR=15, DR=0, RR=8, MULTI=1, WS=0). */
    uint8_t msg[] = {
        0x43, 0x03, 0x00, 0x82, 0x3A,
        (uint8_t)(lfo << 6), 0x01,
        0x14, 0x80, 0xF0, 0xFC, 0x00,
        0x14, 0x80, 0xF0, 0x00, (uint8_t)op1_b4,
        0xF7
    };
    size_t t, q;

    file_begin(b);
    t = track_begin(b, 1, 0, 0x10, 0x10);
    put8(b, 0); put8(b, 0);
    q = chunk_begin(b, "Mtsu");
    put8(b, 0xFF); put8(b, 0xF0); put8(b, sizeof msg);
    for (size_t i = 0; i < sizeof msg; ++i) {
        put8(b, msg[i]);
    }
    chunk_end(b, q);
    q = chunk_begin(b, "Mtsq");
    dur_h(b, 0); put8(b, 0x00); put8(b, 0x31); put8(b, 0x82);
    dur_h(b, 0); put8(b, 0x00); put8(b, 0x30); put8(b, 0x3A);
    dur_h(b, 0); put8(b, 0x20 | 9); dur_h(b, 100);
    handy_end(b, 110);
    chunk_end(b, q);
    track_end(b, t);
    file_end(b);
}

static void test_ma2_lfo_am(void)
{
    static int16_t dry[RATE], am_slow[RATE], am_fast[RATE];
    buf b;
    mss_synth *s;
    int64_t e_dry = 0, e_am = 0;

    ma2_am_file(&b, 1, 0x00); /* AM disabled */
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, dry, RATE));

    ma2_am_file(&b, 1, 0x38); /* AM enabled, DAM = 3, LFO = 1 */
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, am_slow, RATE));

    ma2_am_file(&b, 3, 0x38); /* AM enabled, DAM = 3, LFO = 3 */
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, am_fast, RATE));

    for (int i = 0; i < RATE; ++i) {
        e_dry += (int64_t)dry[i] * dry[i];
        e_am += (int64_t)am_slow[i] * am_slow[i];
    }
    CHECK(e_dry > 0);
    CHECK(e_am < e_dry * 7 / 10); /* deep AM noticeably lowers mean squared level */
    CHECK(memcmp(am_slow, am_fast, sizeof am_slow) != 0); /* LFO rate changes modulation */
}

static void put_voice_4305(buf *b, int lsb, int pc)
{
    static const uint8_t v[] = {
        0x43, 0x05, 0x01, 0, 0,
        0x00, 0x09, 0x00,
        0x00, 0xF4, 0xF0, 0x18, 0x00, 0x10, 0x00,
        0x00, 0xF4, 0xF0, 0x08, 0x00, 0x20, 0x08
    };
    uint8_t m[sizeof v + 1];

    memcpy(m, v, sizeof v);
    m[3] = (uint8_t)lsb;
    m[4] = (uint8_t)pc;
    m[sizeof v] = 0xF7;
    vlq(b, sizeof m);
    memcpy(b->d + b->n, m, sizeof m);
    b->n += sizeof m;
}

static void put_voice_multi(buf *b, int msb, int lsb, int pc, int op1_multi)
{
    uint8_t m[] = {
        0x43, 0x79, 0x07, 0x7F, 0x01, (uint8_t)msb, (uint8_t)lsb, (uint8_t)pc, 0, 0x00,
        0x00, 0x09, 0x00,
        0x00, 0xF0, 0xF0, 0xFC, 0x00, 0x10, 0x00,
        0x00, 0xF0, 0xF0, 0x00, 0x00, (uint8_t)(op1_multi << 4), 0x00,
        0xF7
    };

    vlq(b, sizeof m);
    memcpy(b->d + b->n, m, sizeof m);
    b->n += sizeof m;
}

static void test_emb_4305_and_redefine(void)
{
    static int16_t a[8820], c[8820], both[13230];
    buf b;
    mss_synth *s;
    size_t t, q;

    /* 43 05 01 lsb pc registers under MSB 0 and is selected by Bank Select MSB 0. */
    emb_file(&b, 124, 1);
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, a, 8820));

    file_begin(&b);
    t = mobile_begin(&b, 5, 2, 0, 0);
    q = chunk_begin(&b, "Mtsu");
    put8(&b, 0xF0);
    put_voice_4305(&b, 3, 5);
    chunk_end(&b, q);
    q = chunk_begin(&b, "Mtsq");
    vlq(&b, 0); put8(&b, 0xB0); put8(&b, 0); put8(&b, 0);
    vlq(&b, 0); put8(&b, 0xB0); put8(&b, 32); put8(&b, 3);
    vlq(&b, 0); put8(&b, 0xC0); put8(&b, 5);
    vlq(&b, 0); put8(&b, 0x90); put8(&b, 60); put8(&b, 100); vlq(&b, 300);
    vlq(&b, 400); put8(&b, 0xFF); put8(&b, 0x2F); put8(&b, 0);
    chunk_end(&b, q);
    track_end(&b, t);
    file_end(&b);
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, c, 8820));
    CHECK(memcmp(a, c, sizeof a) == 0);

    /* Redefining (124, 3, 5) mid-sequence must not overwrite the voice compiled for earlier notes. */
    file_begin(&b);
    t = mobile_begin(&b, 5, 2, 0, 0);
    q = chunk_begin(&b, "Mtsq");
    vlq(&b, 0); put8(&b, 0xF0); put_voice_multi(&b, 124, 3, 5, 1);
    vlq(&b, 0); put8(&b, 0xB0); put8(&b, 0); put8(&b, 124);
    vlq(&b, 0); put8(&b, 0xB0); put8(&b, 32); put8(&b, 3);
    vlq(&b, 0); put8(&b, 0xC0); put8(&b, 5);
    vlq(&b, 0); put8(&b, 0x90); put8(&b, 60); put8(&b, 100); vlq(&b, 200);
    vlq(&b, 250); put8(&b, 0xFF); put8(&b, 0x2F); put8(&b, 0);
    chunk_end(&b, q);
    track_end(&b, t);
    file_end(&b);
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, a, 4410));

    file_begin(&b);
    t = mobile_begin(&b, 5, 2, 0, 0);
    q = chunk_begin(&b, "Mtsq");
    vlq(&b, 0); put8(&b, 0xF0); put_voice_multi(&b, 124, 3, 5, 1);
    vlq(&b, 0); put8(&b, 0xB0); put8(&b, 0); put8(&b, 124);
    vlq(&b, 0); put8(&b, 0xB0); put8(&b, 32); put8(&b, 3);
    vlq(&b, 0); put8(&b, 0xC0); put8(&b, 5);
    vlq(&b, 0); put8(&b, 0x90); put8(&b, 60); put8(&b, 100); vlq(&b, 200);
    vlq(&b, 300); put8(&b, 0xF0); put_voice_multi(&b, 124, 3, 5, 4);
    vlq(&b, 0); put8(&b, 0xC0); put8(&b, 5);
    vlq(&b, 0); put8(&b, 0x90); put8(&b, 60); put8(&b, 100); vlq(&b, 200);
    vlq(&b, 300); put8(&b, 0xFF); put8(&b, 0x2F); put8(&b, 0);
    chunk_end(&b, q);
    track_end(&b, t);
    file_end(&b);
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, both, 13230));
    CHECK(memcmp(a, both, 4410 * sizeof(int16_t)) == 0);
    {
        int z1 = 0, z2 = 0;

        for (int i = 1; i < 4410; ++i) {
            if (both[i - 1] < 0 && both[i] >= 0) {
                ++z1;
            }
            if (both[6615 + i - 1] < 0 && both[6615 + i] >= 0) {
                ++z2;
            }
        }
        CHECK(z1 > 30 && z2 > z1 * 3); /* second note uses MULTI=4 (4x pitch) */
    }
}

static void test_smaf_reload_resets_state(void)
{
    static int16_t ref[4410], got[4410];
    buf a, b;
    mss_synth *s;
    size_t t, q;

    mobile_note(&b, 2);
    s = make();
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(render_all(s, ref, 4410));

    file_begin(&a);
    t = mobile_begin(&a, 5, 2, 0, 0);
    q = chunk_begin(&a, "Mtsq");
    vlq(&a, 0); put8(&a, 0xB0); put8(&a, 7); put8(&a, 0);
    vlq(&a, 0); put8(&a, 0x90); put8(&a, 60); put8(&a, 100); vlq(&a, 500);
    vlq(&a, 600); put8(&a, 0xFF); put8(&a, 0x2F); put8(&a, 0);
    chunk_end(&a, q);
    track_end(&a, t);
    file_end(&a);

    s = make();
    CHECK(mss_load_smaf(s, a.d, a.n) == MSS_OK);
    mss_start(s, 1);
    render_ms(s, 200, NULL);
    mss_stop(s);
    render_ms(s, 20, NULL);
    CHECK(mss_load_smaf(s, b.d, b.n) == MSS_OK);
    CHECK(mss_position_ms(s) == 0);
    CHECK(render_all(s, got, 4410));
    CHECK(memcmp(ref, got, sizeof ref) == 0);
}

static void write_seeds(void)
{
    static buf b;
    static const struct { const char *name; int kind, a, c; } list[] = {
        {"mobile_plain.mmf", 0, 0, 0}, {"emb_124_setup.mmf", 1, 124, 1}, {"emb_124_seq.mmf", 1, 124, 0},
        {"emb_125_setup.mmf", 1, 125, 1}, {"handy_setup.mmf", 2, 1, 0}, {"handy_seq.mmf", 2, 0, 1}, {"atr.mmf", 3, 1, 0x11}, {"stream.mmf", 4, 0, 0},
    };

    for (size_t i = 0; i < sizeof list / sizeof list[0]; ++i) {
        b.n = 0;
        switch (list[i].kind) {
        case 0: mobile_note(&b, 2); break;
        case 1: emb_file(&b, list[i].a, list[i].c); break;
        case 2: handy_note_file(&b, list[i].a, 1, list[i].c); break;
        case 4: stream_file(&b); break;
        default: atr_file(&b, list[i].a, list[i].c); break;
        }
        seed_write(list[i].name, &b);
    }
}

int main(int argc, char **argv)
{
    if (argc > 1) {
        seed_dir = argv[1];
    }
    test_handy_ma2_and_atr();
    test_ma2_lfo_am();
    test_embedded_voice();
    test_emb_4305_and_redefine();
    test_smaf_reload_resets_state();
    test_mobile_basic();
    test_same_key_overlap();
    test_handy_basic();
    test_durations();
    test_huffman();
    test_start_stop();
    test_handy_drum();
    test_malformed();
    if (seed_dir) {
        write_seeds();
    }
    if (failures) {
        fprintf(stderr, "%d check(s) failed\n", failures);
        return 1;
    }
    puts("test_smaf: ok");
    return 0;
}
