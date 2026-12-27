/* SPDX-License-Identifier: MIT */
/* Compare every scalar and all referenced data, including every ADPCM layer.
 * The pointers themselves and the struct padding are not part of the profile. */
#include "mss/mss.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(expr) do { if (!(expr)) { fprintf(stderr, "profile mismatch: %s\n", #expr); return 1; } } while (0)
#define VALUE(field) CHECK(a->field == b->field)
#define ARRAY(field, count) CHECK(memcmp(a->field, b->field, (count) * sizeof a->field[0]) == 0)

static int compare(const mss_profile *a, const mss_profile *b)
{
    ARRAY(wave, 32);
    ARRAY(atk_us, 32);
    ARRAY(dec_us, 32);
    ARRAY(sl_level, 16);
    ARRAY(vel_gain, 128);
    ARRAY(drum_vel_gain, 128);
    ARRAY(ksl_att, 3);
    ARRAY(am_gain, 5);
    ARRAY(lfo_hz_q8, 4);
    ARRAY(dt_q20, 4);
    VALUE(pitch_q16);
    VALUE(emb_gain_q14);
    VALUE(output_gain_q15);
    VALUE(drum_gain_q12);
    VALUE(ksr_base);
    VALUE(ksr_span);
    VALUE(pm_shift);
    VALUE(fb_shift);
    VALUE(held_note);
    VALUE(pm_scale_q8);
    VALUE(old_master);
    VALUE(old_drum_headroom_q8);
    VALUE(old_drum_ceiling_q15);
    CHECK(b->gm_bank != NULL);
    VALUE(gm_bank_size);
    ARRAY(gm_bank, a->gm_bank_size);
    /* A missing drum block would silently fall back to the built-in kit. */
    CHECK(a->drum_pcm != b->drum_pcm);
    VALUE(drum_clip);
    ARRAY(drum_rate_hz, 47);
    ARRAY(drum_key_gain_q10, 47);
    ARRAY(drum_idx, 47);
    for (int key = 0; key < 47; ++key) {
        for (int layer = 0; layer < 3; ++layer) {
            size_t offset = b->drum_idx[key][layer][0];
            size_t nibbles = b->drum_idx[key][layer][1];
            if (nibbles) {
                CHECK(memcmp(a->drum_pcm + offset, b->drum_pcm + offset, (nibbles + 1) / 2) == 0);
            }
        }
    }
    return 0;
}

int main(int argc, char **argv)
{
    mss_profile profile;
    int result = 1;
    CHECK(argc == 2);
    FILE *file = fopen(argv[1], "rb");
    CHECK(file != NULL);
    CHECK(fseek(file, 0, SEEK_END) == 0);
    long size = ftell(file);
    CHECK(size > 0);
    rewind(file);
    void *blob = malloc((size_t)size);
    CHECK(blob != NULL);
    if (fread(blob, 1, (size_t)size, file) == (size_t)size &&
        mss_profile_parse(blob, (size_t)size, &profile) == MSS_OK) {
        result = compare(mss_default_profile(), &profile);
    } else {
        fprintf(stderr, "Cannot read profile %s\n", argv[1]);
    }
    free(blob);
    fclose(file);
    return result;
}
