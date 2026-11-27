/* SPDX-License-Identifier: MIT */
/* Fuzz target: byte 0 selects the loader (bits 0-2: 0 SMAF, 1 SMF, 2 MSVB, 4 tone sequence, others patch;
 * bit 7: repair the SMAF length and CRC first), byte 1 the configuration. */
#include "mss/mss.h"

#include <stddef.h>
#include <stdint.h>
#include <string.h>

static uint16_t crc16(const uint8_t *p, size_t n)
{
    uint16_t crc = 0xFFFF;

    for (size_t i = 0; i < n; ++i) {
        crc ^= (uint16_t)(p[i] << 8);
        for (int k = 0; k < 8; ++k) {
            crc = (uint16_t)((crc & 0x8000) ? (crc << 1) ^ 0x1021 : (crc << 1));
        }
    }
    return (uint16_t)~crc;
}

static _Alignas(8) uint8_t fast_mem[1 << 16];
static _Alignas(8) uint8_t bulk_mem[192 << 10];
static uint8_t scratch[1 << 16];

static void play(mss_synth *s, int rate, int ch)
{
    static int16_t buf[256 * 2];
    long total = 3L * rate;

    mss_start(s, 2);
    mss_play_tone(s, 60, 200, 100);
    for (long done = 0; done < total; done += 256) {
        mss_render(s, buf, 256);
        if (done == total / 3) {
            mss_stop(s);
            mss_rewind(s);
            mss_start(s, -1);
        }
    }
    mss_stop(s);
    (void)ch;
}

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size);

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    static const int rates[] = {22050, 48000};
    static const int voices[] = {1, 16, 32, 8};
    unsigned target, cfgb;
    mss_config cfg;
    mss_synth *s;
    size_t bulk_n;
    int fix;

    if (size < 2) {
        return 0;
    }
    target = data[0] & 7u;
    fix = (data[0] >> 7) & 1;
    cfgb = data[1];
    data += 2;
    size -= 2;
    cfg.rate_hz = rates[cfgb & 1];
    cfg.channels = 1 + (int)((cfgb >> 1) & 1);
    cfg.fm_voices = voices[(cfgb >> 2) & 3];
    bulk_n = ((cfgb >> 4) & 1) ? sizeof bulk_mem : (16u << 10);
    s = mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, bulk_n);
    if (!s) {
        return 0;
    }
    if (size > sizeof scratch) {
        size = sizeof scratch;
    }
    memcpy(scratch, data, size);
    switch (target) {
    case 0:
        if (fix && size >= 12 && !memcmp(scratch, "MMMD", 4)) {
            uint32_t len = (uint32_t)size - 8;

            scratch[4] = (uint8_t)(len >> 24);
            scratch[5] = (uint8_t)(len >> 16);
            scratch[6] = (uint8_t)(len >> 8);
            scratch[7] = (uint8_t)len;
            uint16_t c = crc16(scratch, size - 2);
            scratch[size - 2] = (uint8_t)(c >> 8);
            scratch[size - 1] = (uint8_t)c;
        }
        if (mss_load_smaf(s, scratch, size) == MSS_OK) {
            play(s, cfg.rate_hz, cfg.channels);
        }
        break;
    case 1:
        if (mss_load_midi(s, scratch, size) == MSS_OK) {
            play(s, cfg.rate_hz, cfg.channels);
        }
        break;
    case 2:
        if (mss_load_voices(s, scratch, size) == MSS_OK) {
            mss_play_tone(s, 60, 200, 100);
            play(s, cfg.rate_hz, cfg.channels);
        }
        break;
    case 4:
        if (mss_load_tone_seq(s, scratch, size) == MSS_OK) {
            play(s, cfg.rate_hz, cfg.channels);
        }
        break;
    default: {
        mss_patch p;
        uint8_t out[256];

        if (mss_patch_decode(scratch, size, &p) >= 0) {
            (void)mss_patch_encode(&p, out, sizeof out);
        }
        break;
    }
    }
    return 0;
}
