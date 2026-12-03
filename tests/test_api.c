/* SPDX-License-Identifier: MIT */
#include "mss/mss.h"

#include <stdio.h>
#include <string.h>

static int failures;

#define CHECK(cond)                                                          \
    do {                                                                     \
        if (!(cond)) {                                                       \
            std_fail(#cond, __LINE__);                                       \
        }                                                                    \
    } while (0)

static void std_fail(const char *what, int line)
{
    fprintf(stderr, "test_api.c:%d: check failed: %s\n", line, what);
    ++failures;
}

static _Alignas(8) unsigned char fast_mem[8192];
static _Alignas(8) unsigned char bulk_mem[16384];

static const mss_config cfg = {22050, 1, 16};

static mss_synth *make(void)
{
    size_t fast, bulk;

    CHECK(mss_memory_needed(&cfg, &fast, &bulk) == MSS_OK);
    return mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem);
}

static void test_create(void)
{
    size_t fast, bulk;
    mss_config bad = cfg;

    CHECK(make() != NULL);

    CHECK(mss_memory_needed(&cfg, &fast, &bulk) == MSS_OK);
    CHECK(mss_create(&cfg, fast_mem, fast - 8, bulk_mem, sizeof bulk_mem) == NULL);
    CHECK(mss_create(&cfg, fast_mem + 1, sizeof fast_mem - 8, bulk_mem, sizeof bulk_mem) == NULL);
    CHECK(mss_create(&cfg, NULL, sizeof fast_mem, bulk_mem, sizeof bulk_mem) == NULL);
    CHECK(mss_create(NULL, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem) == NULL);

    bad.channels = 3;
    CHECK(mss_create(&bad, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem) == NULL);
    bad = cfg;
    bad.fm_voices = MSS_MAX_FM_VOICES + 1;
    CHECK(mss_create(&bad, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem) == NULL);
    bad = cfg;
    bad.rate_hz = 0;
    CHECK(mss_create(&bad, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem) == NULL);
}

static void test_render_silence(void)
{
    mss_synth *s = make();
    int16_t buf[256];

    memset(buf, 0x55, sizeof buf);
    CHECK(s != NULL);
    CHECK(mss_render(s, buf, 256) == 256);
    for (int i = 0; i < 256; ++i) {
        CHECK(buf[i] == 0);
    }
    CHECK(mss_render(s, NULL, 256) == 0);
}

static void test_stereo_writes_both_channels(void)
{
    static _Alignas(8) unsigned char fast2[8192];
    mss_config c2 = {22050, 2, 8};
    static _Alignas(8) unsigned char bulk2[16384];
    mss_synth *s = mss_create(&c2, fast2, sizeof fast2, bulk2, sizeof bulk2);
    int16_t buf[64];

    memset(buf, 0x55, sizeof buf);
    CHECK(s != NULL);
    CHECK(mss_render(s, buf, 32) == 32);
    for (int i = 0; i < 64; ++i) {
        CHECK(buf[i] == 0);
    }
}

static void test_loaders(void)
{
    mss_synth *s = make();
    const uint8_t data[16] = {0};
    mss_patch p;

    CHECK((mss_caps() & (MSS_CAP_MIDI | MSS_CAP_SMAF | MSS_CAP_TONE_SEQ | MSS_CAP_PATCH | MSS_CAP_PITCH_BEND)) ==
          (MSS_CAP_MIDI | MSS_CAP_SMAF | MSS_CAP_TONE_SEQ | MSS_CAP_PATCH | MSS_CAP_PITCH_BEND));
    CHECK(mss_load_midi(s, data, sizeof data) == MSS_ERR_FORMAT);
    CHECK(mss_load_midi(s, data, 0) == MSS_ERR_FORMAT);
    CHECK(mss_load_midi(NULL, data, sizeof data) == MSS_ERR_ARG);
    CHECK(mss_load_smaf(s, data, sizeof data) == MSS_ERR_FORMAT);
    CHECK(mss_load_tone_seq(s, data, sizeof data) == MSS_ERR_FORMAT);
    CHECK(mss_caps() & MSS_CAP_TONE_SEQ);

    memset(&p, 0, sizeof p);
    p.n_ops = 2;
    p.op[0].ar = p.op[1].ar = 15;
    p.op[0].tl = p.op[1].tl = 6;
    p.op[0].multi = p.op[1].multi = 1;
    CHECK(mss_set_patch(s, 0, 5, &p, sizeof p) == MSS_OK);
    CHECK(mss_set_patch(s, 1, 5, &p, sizeof p) == MSS_ERR_UNSUPPORTED);
    CHECK(mss_set_patch(s, 0, 128, &p, sizeof p) == MSS_ERR_ARG);
    CHECK(mss_set_patch(s, 0, 5, &p, sizeof p - 1) == MSS_ERR_ARG);
    p.n_ops = 3;
    CHECK(mss_set_patch(s, 0, 5, &p, sizeof p) == MSS_ERR_ARG);
    p.n_ops = 2;
    p.alg = 2;
    CHECK(mss_set_patch(s, 0, 5, &p, sizeof p) == MSS_ERR_ARG);
}

static void test_start_without_clip_finishes(void)
{
    mss_synth *s = make();
    int16_t buf[64];

    CHECK(mss_finished(s) == 0);
    CHECK(mss_start(s, 1) == MSS_OK);
    CHECK(mss_finished(s) == 0); /* applied at the next block, not at once */
    mss_render(s, buf, 64);
    CHECK(mss_finished(s) == 1);
    CHECK(mss_start(s, 1) == MSS_OK);
    CHECK(mss_finished(s) == 0); /* cleared by start */
}

static void test_start_arguments(void)
{
    mss_synth *s = make();

    CHECK(mss_start(s, 0) == MSS_ERR_ARG);
    CHECK(mss_start(s, -2) == MSS_ERR_ARG);
    CHECK(mss_start(s, -1) == MSS_OK);
    CHECK(mss_start(NULL, 1) == MSS_ERR_ARG);
}

static void test_ring_full(void)
{
    mss_synth *s = make();
    int16_t buf[16];
    int accepted = 0;

    for (int i = 0; i < 100; ++i) {
        int r = mss_stop(s);

        if (r == MSS_OK) {
            ++accepted;
        } else {
            CHECK(r == MSS_ERR_BUSY);
            break;
        }
    }
    CHECK(accepted == 32);
    mss_render(s, buf, 16);
    CHECK(mss_stop(s) == MSS_OK); /* the render drained the ring */
}

static void test_position_unknown_duration(void)
{
    mss_synth *s = make();

    CHECK(mss_duration_ms(s) == -1);
    CHECK(mss_position_ms(s) == 0);
}

/* A profile whose waveforms are all silent makes every note silent; the default one does not. */
static void test_profile(void)
{
    static int16_t silent[32][512];
    mss_profile p = *mss_default_profile();
    mss_synth *s = make();
    int16_t buf[1024];
    long loud = 0;

    CHECK(s != NULL);
    CHECK(mss_set_profile(NULL, &p) == MSS_ERR_ARG);
    CHECK(mss_set_profile(s, NULL) == MSS_ERR_ARG);
    p.wave = NULL;
    CHECK(mss_set_profile(s, &p) == MSS_ERR_ARG);
    p = *mss_default_profile();
    CHECK(mss_set_profile(s, &p) == MSS_OK);
    CHECK(mss_play_tone(s, 69, 300, 100) == MSS_OK);
    for (int i = 0; i < 4; ++i) {
        mss_render(s, buf, 256);
        for (int k = 0; k < 256; ++k) {
            loud += buf[k] > 100 || buf[k] < -100;
        }
    }
    CHECK(loud > 100);

    s = make();
    p.wave = (const int16_t (*)[512])silent;
    CHECK(mss_set_profile(s, &p) == MSS_OK);
    CHECK(mss_play_tone(s, 69, 300, 100) == MSS_OK);
    for (int i = 0; i < 4; ++i) {
        mss_render(s, buf, 256);
        for (int k = 0; k < 256; ++k) {
            CHECK(buf[k] == 0);
        }
    }
}

/* A profile packed into a block (the layout of mss_profile_parse) renders as the default one does. */
static void test_profile_blob(void)
{
    static _Alignas(8) unsigned char blob[40000];
    const mss_profile *d = mss_default_profile();
    mss_profile p;
    size_t n = 12;
    uint32_t total;
    int16_t a[512], b[512];
    mss_synth *s;
    uint16_t pad2 = 0;
    uint8_t ksr[2];

    memcpy(blob, "MSPF\3\0\0\0", 8);
    memcpy(blob + n, d->wave, 32768); n += 32768;
    memcpy(blob + n, d->atk_us, 128); n += 128;
    memcpy(blob + n, d->dec_us, 128); n += 128;
    memcpy(blob + n, d->sl_level, 32); n += 32;
    memcpy(blob + n, d->vel_gain, 256); n += 256;
    memcpy(blob + n, d->drum_vel_gain, 256); n += 256;
    memcpy(blob + n, d->ksl_att, 384); n += 384;
    memcpy(blob + n, &d->pitch_q16, 4); n += 4;
    memcpy(blob + n, &d->emb_gain_q14, 2); n += 2;
    memcpy(blob + n, &d->output_gain_q15, 2); n += 2;
    ksr[0] = d->ksr_base; ksr[1] = d->ksr_span;
    memcpy(blob + n, ksr, 2); n += 2;
    memcpy(blob + n, &d->drum_gain_q12, 2); n += 2;
    ksr[0] = d->pm_shift; ksr[1] = d->fb_shift;
    memcpy(blob + n, ksr, 2); n += 2;
    ksr[0] = d->held_note; ksr[1] = 0;
    memcpy(blob + n, ksr, 2); n += 2;
    memcpy(blob + n, d->lfo_hz_q8, 8); n += 8;
    memcpy(blob + n, d->dt_q20, 8); n += 8;
    memcpy(blob + n, d->am_gain, 330); n += 330;
    memcpy(blob + n, &pad2, 2); n += 2;
    memcpy(blob + n, &(uint32_t){(uint32_t)d->gm_bank_size}, 4); n += 4;
    memcpy(blob + n, d->gm_bank, d->gm_bank_size); n += d->gm_bank_size;
    while (n & 3u) {
        blob[n++] = 0;
    }
    memcpy(blob + n, &(uint32_t){0}, 4); n += 4;   /* no drum block: the built-in drums */
    total = (uint32_t)n;
    memcpy(blob + 8, &total, 4);

    CHECK(n == MSS_PROFILE_BLOB_MIN + d->gm_bank_size);
    CHECK(mss_profile_parse(blob, n, &p) == MSS_OK);
    CHECK(mss_profile_parse(blob, n - 1, &p) == MSS_ERR_FORMAT);
    CHECK(mss_profile_parse(blob + 1, n, &p) == MSS_ERR_ARG);
    CHECK(mss_profile_parse(NULL, n, &p) == MSS_ERR_ARG);
    blob[0] = 'X';
    CHECK(mss_profile_parse(blob, n, &p) == MSS_ERR_FORMAT);
    blob[0] = 'M';
    CHECK(mss_profile_parse(blob, n, &p) == MSS_OK);

    s = make();
    CHECK(mss_play_tone(s, 60, 200, 100) == MSS_OK);
    mss_render(s, a, 512);
    s = make();
    CHECK(mss_set_profile(s, &p) == MSS_OK);
    CHECK(mss_play_tone(s, 60, 200, 100) == MSS_OK);
    mss_render(s, b, 512);
    CHECK(memcmp(a, b, sizeof a) == 0);

    /* version 4: the last 12 bytes carry pm_scale_q8, the old class's drum headroom and ceiling, and its master */
    {
        static _Alignas(8) unsigned char v4[40100];
        const uint16_t ext[3] = {512, 1024, 18527};
        mss_profile q;

        CHECK(p.pm_scale_q8 == 256 && p.old_master == 0);
        memcpy(v4, blob, n);
        v4[4] = 4;
        memcpy(v4 + n, ext, sizeof ext);
        memset(v4 + n + 6, 0, 6);
        v4[n + 6] = 46;
        total = (uint32_t)(n + 12);
        memcpy(v4 + 8, &total, 4);
        CHECK(mss_profile_parse(v4, n + 12, &q) == MSS_OK);
        CHECK(q.pm_scale_q8 == 512 && q.old_drum_headroom_q8 == 1024 && q.old_drum_ceiling_q15 == 18527 && q.old_master == 46);
        CHECK(mss_profile_parse(v4, n + 11, &q) == MSS_ERR_FORMAT);
        v4[n] = 0; v4[n + 1] = 1;             /* pm_scale_q8 256 */
        CHECK(mss_profile_parse(v4, n + 12, &q) == MSS_OK);
        CHECK(q.pm_scale_q8 == 256);
        v4[n] = 0; v4[n + 1] = 0;             /* a scale of 0 is refused */
        CHECK(mss_profile_parse(v4, n + 12, &q) == MSS_ERR_FORMAT);
        v4[n] = 0; v4[n + 1] = 1; v4[n + 6] = 200;   /* a master above 127 is refused */
        CHECK(mss_profile_parse(v4, n + 12, &q) == MSS_ERR_FORMAT);
    }

    /* a profile that raises the pitch changes the render */
    p.pitch_q16 = 70000;
    s = make();
    CHECK(mss_set_profile(s, &p) == MSS_OK);
    CHECK(mss_play_tone(s, 60, 200, 100) == MSS_OK);
    mss_render(s, b, 512);
    CHECK(memcmp(a, b, sizeof a) != 0);

    /* a drum block: 47 rates, 47 x 3 { offset, nibbles }, then the bytes */
    {
        const size_t at = n - 4;
        uint32_t dlen = MSS_DRUM_BLOCK_MIN + 8, v;
        mss_profile q;

        memset(blob + at + 4, 0, dlen);
        v = 1 << 20;
        memcpy(blob + at + 4, &v, 4);
        for (int k = 0; k < 47; ++k) {
            uint16_t rate = 12000, gain = 1024;

            memcpy(blob + at + 4 + 4 + 2 * k, &rate, 2);
            memcpy(blob + at + 4 + 100 + 2 * k, &gain, 2);
        }
        v = 16;   /* the layers of key 38 play 16 nibbles from byte 0 */
        for (int l = 0; l < 3; ++l) {
            memcpy(blob + at + 4 + 196 + 24 * 3 + 8 * l + 4, &v, 4);
        }
        total = (uint32_t)(at + 4 + dlen);
        memcpy(blob + at, &dlen, 4);
        memcpy(blob + 8, &total, 4);
        CHECK(mss_profile_parse(blob, total, &q) == MSS_OK);
        CHECK(q.drum_rate_hz[0] == 12000 && q.drum_idx[3][2][1] == 16 && q.drum_idx[3][0][0] == 0);
        CHECK(q.drum_key_gain_q10[46] == 1024 && q.drum_clip == (1u << 20));
        CHECK(q.drum_pcm == blob + at + 4 + MSS_DRUM_BLOCK_MIN);
        s = make();
        CHECK(mss_set_profile(s, &q) == MSS_OK);

        v = 17;   /* 17 nibbles need 9 bytes; the block holds 8 */
        memcpy(blob + at + 4 + 196 + 24 * 3 + 4, &v, 4);
        CHECK(mss_profile_parse(blob, total, &q) == MSS_ERR_FORMAT);
        v = 16;
        memcpy(blob + at + 4 + 196 + 24 * 3 + 4, &v, 4);
        memset(blob + at + 4 + 4 + 2 * 3, 0, 2);   /* key 38 sounds but has rate 0 */
        CHECK(mss_profile_parse(blob, total, &q) == MSS_ERR_FORMAT);
        total -= 1;
        memcpy(blob + 8, &total, 4);
        CHECK(mss_profile_parse(blob, total, &q) == MSS_ERR_FORMAT);
    }
}

int main(void)
{
    test_create();
    test_render_silence();
    test_stereo_writes_both_channels();
    test_loaders();
    test_start_without_clip_finishes();
    test_start_arguments();
    test_ring_full();
    test_position_unknown_duration();
    test_profile();
    test_profile_blob();

    if (failures != 0) {
        fprintf(stderr, "%d check(s) failed\n", failures);
        return 1;
    }
    puts("ok");
    return 0;
}
