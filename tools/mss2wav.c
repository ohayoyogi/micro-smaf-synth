/* SPDX-License-Identifier: MIT */
/* Renders a Standard MIDI File or a SMAF file to a 16-bit WAV (mono; stereo with --stereo) file on the host. */
#include "mss/mss.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void put32(FILE *f, uint32_t v)
{
    fputc(v & 255, f); fputc((v >> 8) & 255, f); fputc((v >> 16) & 255, f); fputc((v >> 24) & 255, f);
}

static void put16(FILE *f, uint16_t v)
{
    fputc(v & 255, f); fputc((v >> 8) & 255, f);
}

int main(int argc, char **argv)
{
    mss_config cfg = {22050, 1, 16};
    const char *in = NULL, *out = NULL, *profile_path = NULL;
    mss_profile profile;
    uint8_t *data, *pb = NULL;
    long n;
    FILE *f;
    size_t fast_n, bulk_n;
    void *fast, *bulk;
    mss_synth *s;
    int16_t buf[512];
    int ch = 1;
    uint32_t total = 0;
    long tail;

    for (int i = 1; i < argc; ++i) {
        if (!strcmp(argv[i], "--rate") && i + 1 < argc) {
            cfg.rate_hz = atoi(argv[++i]);
        } else if (!strcmp(argv[i], "--stereo")) {
            cfg.channels = 2;
        } else if (!strcmp(argv[i], "--voices") && i + 1 < argc) {
            cfg.fm_voices = atoi(argv[++i]);
        } else if (!strcmp(argv[i], "--profile") && i + 1 < argc) {
            profile_path = argv[++i];
        } else if (!in) {
            in = argv[i];
        } else if (!out) {
            out = argv[i];
        }
    }
    if (!in || !out) {
        fprintf(stderr, "usage: %s [--rate HZ] [--stereo] [--voices N] [--profile FILE.mspf] in.mid out.wav\n", argv[0]);
        return 2;
    }
    f = fopen(in, "rb");
    if (!f) {
        perror(in);
        return 1;
    }
    fseek(f, 0, SEEK_END);
    n = ftell(f);
    fseek(f, 0, SEEK_SET);
    data = malloc((size_t)n);
    if (!data || fread(data, 1, (size_t)n, f) != (size_t)n) {
        fprintf(stderr, "read failed\n");
        return 1;
    }
    fclose(f);

    if (mss_memory_needed(&cfg, &fast_n, &bulk_n) != MSS_OK) {
        fprintf(stderr, "bad configuration\n");
        return 2;
    }
    bulk_n = (bulk_n + (4u << 20) + 7u) & ~(size_t)7u;
    fast_n = (fast_n + 7u) & ~(size_t)7u;
    fast = aligned_alloc(8, fast_n);
    bulk = aligned_alloc(8, bulk_n);
    s = mss_create(&cfg, fast, fast_n, bulk, bulk_n);
    if (!s) {
        fprintf(stderr, "create failed\n");
        return 1;
    }
    if (profile_path) {
        FILE *pf = fopen(profile_path, "rb");
        long pn;

        if (!pf) {
            perror(profile_path);
            return 1;
        }
        fseek(pf, 0, SEEK_END);
        pn = ftell(pf);
        fseek(pf, 0, SEEK_SET);
        pb = pn > 0 ? aligned_alloc(8, ((size_t)pn + 7u) & ~(size_t)7u) : NULL;
        if (!pb || fread(pb, 1, (size_t)pn, pf) != (size_t)pn ||
            mss_profile_parse(pb, (size_t)pn, &profile) != MSS_OK || mss_set_profile(s, &profile) != MSS_OK) {
            fprintf(stderr, "%s: not a readable profile\n", profile_path);
            fclose(pf);
            free(pb);
            free(data);
            free(fast);
            free(bulk);
            return 1;
        }
        fclose(pf);
    }
    if ((n >= 4 && !memcmp(data, "MMMD", 4) ? mss_load_smaf(s, data, (size_t)n)
                                           : mss_load_midi(s, data, (size_t)n)) != MSS_OK) {
        fprintf(stderr, "%s: not a readable Standard MIDI File or SMAF file\n", in);
        return 1;
    }
    f = fopen(out, "wb");
    if (!f) {
        perror(out);
        return 1;
    }
    fwrite("RIFF", 1, 4, f); put32(f, 0); fwrite("WAVEfmt ", 1, 8, f);
    put32(f, 16); put16(f, 1); put16(f, (uint16_t)cfg.channels);
    put32(f, (uint32_t)cfg.rate_hz); put32(f, (uint32_t)cfg.rate_hz * 2u * (uint32_t)cfg.channels); put16(f, (uint16_t)(2 * cfg.channels)); put16(f, 16);
    fwrite("data", 1, 4, f); put32(f, 0);

    mss_start(s, 1);
    ch = cfg.channels;
    tail = 2L * cfg.rate_hz; /* room for the release tails after the clip ends */
    for (;;) {
        mss_render(s, buf, 256);
        for (int i = 0; i < 256 * ch; ++i) {
            put16(f, (uint16_t)buf[i]);
        }
        total += 256;
        if (mss_finished(s) && (tail -= 256) <= 0) {
            break;
        }
    }
    fseek(f, 4, SEEK_SET);
    put32(f, 36 + total * 2u * (uint32_t)ch);
    fseek(f, 40, SEEK_SET);
    put32(f, total * 2u * (uint32_t)ch);
    fclose(f);
    fprintf(stderr, "%s: %.1f s\n", out, (double)total / cfg.rate_hz);
    free(pb);
    free(data);
    free(fast);
    free(bulk);
    return 0;
}
