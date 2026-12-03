/* SPDX-License-Identifier: MIT */
#include "internal.h"

#include <string.h>

/* mss_gm_bank_size is a variable, not a constant expression, so the struct is filled on first use.
 * mss_create is the first caller and runs before any other thread has the synthesiser. */
const mss_profile *mss_default_profile(void)
{
    static mss_profile p;

    if (p.wave == NULL) {
        p.wave = mss_wave;
        p.atk_us = mss_atk_us;
        p.dec_us = mss_dec_us;
        p.sl_level = mss_sl_level;
        p.vel_gain = mss_vel_gain;
        p.drum_vel_gain = mss_drum_vel_gain;
        p.ksl_att = mss_ksl_att;
        p.gm_bank = mss_gm_bank;
        p.gm_bank_size = mss_gm_bank_size;
        p.am_gain = mss_am_gain;
        memcpy(p.lfo_hz_q8, mss_tune_lfo_hz_q8, sizeof p.lfo_hz_q8);
        memcpy(p.dt_q20, mss_tune_dt_q20, sizeof p.dt_q20);
        p.pitch_q16 = mss_tune_pitch_q16;
        p.emb_gain_q14 = mss_tune_emb_gain_q14;
        p.output_gain_q15 = mss_tune_output_gain_q15;
        p.ksr_base = mss_tune_ksr_base;
        p.ksr_span = mss_tune_ksr_span;
        p.drum_gain_q12 = mss_tune_drum_gain_q12;
        p.drum_pcm = mss_drum_pcm_data;
        p.drum_idx = mss_drum_pcm_idx;
        p.drum_rate_hz = mss_drum_pcm_rate_hz;
        p.drum_key_gain_q10 = mss_drum_key_gain_q10;
        p.drum_clip = MSS_DRUM_CLIP_NONE;
        p.pm_shift = mss_tune_pm_shift;
        p.fb_shift = mss_tune_fb_shift;
        p.held_note = mss_tune_held_note;
        p.pm_scale_q8 = mss_tune_pm_scale_q8;
        p.old_master = mss_tune_old_master;
        p.old_drum_headroom_q8 = mss_tune_old_drum_headroom_q8;
        p.old_drum_ceiling_q15 = mss_tune_old_drum_ceiling_q15;
    }
    return &p;
}

static uint32_t le32(const uint8_t *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static uint16_t le16(const uint8_t *p)
{
    return (uint16_t)(p[0] | p[1] << 8);
}

int mss_profile_parse(const void *blob, size_t len, mss_profile *out)
{
    const uint8_t *b = (const uint8_t *)blob;
    uint32_t bank, pad, dpos, dlen, ext = 0;

    if (blob == NULL || out == NULL || ((uintptr_t)blob & 3u) != 0) {
        return MSS_ERR_ARG;
    }
    if (len < MSS_PROFILE_BLOB_MIN || memcmp(b, "MSPF", 4) != 0 || (b[4] != 3 && b[4] != 4) || le32(b + 8) != len) {
        return MSS_ERR_FORMAT;
    }
    ext = b[4] == 4 ? MSS_PROFILE_EXT : 0;
    if (len < MSS_PROFILE_BLOB_MIN + ext) {
        return MSS_ERR_FORMAT;
    }
    len -= ext; /* the drum block ends before the extension */
    bank = le32(b + 34328);
    if (bank > len - MSS_PROFILE_BLOB_MIN || b[33973] == 0 || b[33976] < 8 || b[33976] > 24 || b[33977] < 1 || b[33977] > 16 || le32(b + 33964) == 0) {
        return MSS_ERR_FORMAT;
    }
    out->wave = (const int16_t (*)[512])(b + 12);
    out->atk_us = (const uint32_t *)(b + 32780);
    out->dec_us = (const uint32_t *)(b + 32908);
    out->sl_level = (const uint16_t *)(b + 33036);
    out->vel_gain = (const uint16_t *)(b + 33068);
    out->drum_vel_gain = (const uint16_t *)(b + 33324);
    out->ksl_att = (const uint8_t (*)[128])(b + 33580);
    pad = (4u - (bank & 3u)) & 3u;
    if (bank + pad > len - MSS_PROFILE_BLOB_MIN) {
        return MSS_ERR_FORMAT;
    }
    dpos = 34332u + bank + pad;
    dlen = le32(b + dpos);
    if (dlen != len - dpos - 4u || (dlen != 0 && dlen < MSS_DRUM_BLOCK_MIN)) {
        return MSS_ERR_FORMAT;
    }
    out->drum_pcm = mss_drum_pcm_data;
    out->drum_idx = mss_drum_pcm_idx;
    out->drum_rate_hz = mss_drum_pcm_rate_hz;
    out->drum_key_gain_q10 = mss_drum_key_gain_q10;
    out->drum_clip = MSS_DRUM_CLIP_NONE;
    if (dlen != 0) {
        const uint8_t *d = b + dpos + 4;
        uint32_t data = dlen - MSS_DRUM_BLOCK_MIN;

        out->drum_clip = le32(d);
        out->drum_rate_hz = (const uint16_t *)(d + 4);
        out->drum_key_gain_q10 = (const uint16_t *)(d + 100);
        out->drum_idx = (const uint32_t (*)[3][2])(d + 196);
        out->drum_pcm = d + MSS_DRUM_BLOCK_MIN;
        if (out->drum_clip == 0 || out->drum_clip > MSS_DRUM_CLIP_NONE) {
            return MSS_ERR_FORMAT;
        }
        for (int k = 0; k < 47; ++k) {
            for (int l = 0; l < 3; ++l) {
                uint32_t off = le32(d + 196 + 24 * k + 8 * l), nib = le32(d + 196 + 24 * k + 8 * l + 4);

                if (le16(d + 100 + 2 * k) > 60000 || (nib != 0 && (le16(d + 4 + 2 * k) == 0 || off > data || (nib + 1) / 2 > data - off))) {
                    return MSS_ERR_FORMAT;
                }
            }
        }
    }
    out->gm_bank = bank != 0 ? b + 34332 : NULL;
    out->gm_bank_size = bank;
    out->pitch_q16 = le32(b + 33964);
    out->emb_gain_q14 = le16(b + 33968);
    out->output_gain_q15 = le16(b + 33970);
    out->ksr_base = b[33972];
    out->ksr_span = b[33973];
    out->drum_gain_q12 = le16(b + 33974);
    out->pm_shift = b[33976];
    out->fb_shift = b[33977];
    out->held_note = b[33978];
    for (int i = 0; i < 4; ++i) {
        out->lfo_hz_q8[i] = le16(b + 33980 + 2 * i);
        out->dt_q20[i] = le16(b + 33988 + 2 * i);
    }
    out->am_gain = (const uint16_t (*)[33])(b + 33996);
    out->pm_scale_q8 = mss_tune_pm_scale_q8;
    out->old_master = mss_tune_old_master;
    out->old_drum_headroom_q8 = mss_tune_old_drum_headroom_q8;
    out->old_drum_ceiling_q15 = mss_tune_old_drum_ceiling_q15;
    if (ext != 0) {
        const uint8_t *x = b + len;

        out->pm_scale_q8 = le16(x);
        out->old_drum_headroom_q8 = le16(x + 2);
        out->old_drum_ceiling_q15 = le16(x + 4);
        out->old_master = x[6];
        if (out->pm_scale_q8 < 64 || out->pm_scale_q8 > 1024 || out->old_master > 127 || out->old_drum_ceiling_q15 > 32768 ||
            (out->old_master != 0 && (out->old_drum_headroom_q8 == 0 || out->old_drum_ceiling_q15 == 0))) {
            return MSS_ERR_FORMAT;
        }
    }
    return MSS_OK;
}
