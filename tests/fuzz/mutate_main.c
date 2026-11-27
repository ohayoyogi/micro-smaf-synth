/* SPDX-License-Identifier: MIT */
/* A mutation driver for fuzz_load.c that needs no libFuzzer.
 *
 * usage: mutate_main [-n COUNT] [-s SEED] [-t TARGET] [-m MAX_MS] [-r] FILE...
 *   FILE ending in .mmf is a SMAF seed, .mid an SMF seed; built-in MSVB, patch, SMF and tone sequence seeds
 *   are always added. -t limits the run to one loader (0 SMAF, 1 SMF, 2 MSVB, 3 patch, 4 tone sequence);
 *   -r replays the files as they are (each holds the two selector bytes of LLVMFuzzerTestOneInput, then the input) instead of mutating.
 * A single input that takes longer than MAX_MS (default 1000) counts as a failure.
 */
#define _POSIX_C_SOURCE 199309L
#include "mss/mss.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size);

#define MAX_SEEDS 64
#define MAX_LEN 40000

typedef struct {
    int target;
    size_t n;
    uint8_t *d;
} seed;

static seed seeds[MAX_SEEDS];
static int nseeds;
static uint64_t rng = 1;

static uint32_t rnd(void)
{
    rng ^= rng << 13;
    rng ^= rng >> 7;
    rng ^= rng << 17;
    return (uint32_t)(rng >> 16);
}

static double now_ms(void)
{
    struct timespec t;

    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec * 1000.0 + (double)t.tv_nsec / 1e6;
}

static void add_seed(int target, const uint8_t *d, size_t n)
{
    if (nseeds < MAX_SEEDS && n > 0 && n <= MAX_LEN) {
        seeds[nseeds].target = target;
        seeds[nseeds].n = n;
        seeds[nseeds].d = malloc(n);
        memcpy(seeds[nseeds].d, d, n);
        ++nseeds;
    }
}

static int add_file(const char *path)
{
    FILE *f = fopen(path, "rb");
    static uint8_t buf[MAX_LEN];
    size_t n, len = strlen(path);

    if (!f) {
        perror(path);
        return 1;
    }
    n = fread(buf, 1, sizeof buf, f);
    fclose(f);
    add_seed(len > 4 && !strcmp(path + len - 4, ".mid") ? 1 : 0, buf, n);
    return 0;
}

static void builtin_seeds(void)
{
    mss_patch p;
    uint8_t bank[8 + 3 * (2 + MSS_PATCH_BYTES_MAX)];
    uint8_t one[MSS_PATCH_BYTES_MAX];
    size_t n = 8;
    int len;

    memset(&p, 0, sizeof p);
    p.n_ops = 4;
    p.alg = 2;
    p.fb = 3;
    for (int i = 0; i < 4; ++i) {
        p.op[i] = (mss_op){1, (uint8_t)(10 + i), 15, 5, 0, 7, 3, 0, 0, (uint8_t)i, 0, 0, 0};
    }
    memcpy(bank, "MSVB\1\0\3\0", 8);
    for (int k = 0; k < 3; ++k) {
        p.n_ops = (uint8_t)(k == 1 ? 2 : 4);
        p.alg = (uint8_t)(k == 1 ? 1 : 2 + k);
        bank[n++] = (uint8_t)(k == 2 ? 3 : 0);
        bank[n++] = (uint8_t)(k * 9);
        len = mss_patch_encode(&p, bank + n, MSS_PATCH_BYTES_MAX);
        n += (size_t)(len > 0 ? len : 0);
    }
    add_seed(2, bank, n);
    len = mss_patch_encode(&p, one, sizeof one);
    if (len > 0) {
        add_seed(3, one, (size_t)len);
    }
    {
        static const uint8_t smf0[] = {'M', 'T', 'h', 'd', 0, 0, 0, 6, 0, 0, 0, 1, 0, 96, 'M', 'T', 'r', 'k', 0, 0, 0, 27,
                                       0, 0xC0, 5, 0, 0x90, 60, 100, 0, 0x99, 38, 120, 48, 0x80, 60, 0, 0, 0x89, 38, 0,
                                       0x60, 0xB0, 7, 90, 0, 0xFF, 0x2F, 0};
        static const uint8_t smf1[] = {'M', 'T', 'h', 'd', 0, 0, 0, 6, 0, 1, 0, 2, 1, 0xE0, 'M', 'T', 'r', 'k', 0, 0, 0, 11,
                                       0, 0xFF, 0x51, 3, 7, 0xA1, 0x20, 0, 0xFF, 0x2F, 0, 'M', 'T', 'r', 'k', 0, 0, 0, 22,
                                       0, 0xE0, 0, 0x50, 0, 0x91, 64, 90, 0x81, 0x40, 0x81, 64, 0, 0, 0xB1, 64, 127, 0, 0xFF,
                                       0x2F, 0};
        add_seed(1, smf0, sizeof smf0);
        add_seed(1, smf1, sizeof smf1);
    }
    {
        /* tone sequences: header, blocks, nested PLAY_BLOCK, REPEAT, SET_VOLUME and silence */
        static const int8_t tone0[] = {-2, 1, -3, 40, -4, 32, -5, 0, 60, 8, 62, 8, -1, 4, -6, 0, -5, 1, -7, 0,
                                       -9, 3, 67, 2, -6, 1, -8, 70, -7, 1, -7, 0, 72, 16};
        static const int8_t tone1[] = {-2, 1, -9, 4, 69, 1, -8, 0, -1, 2, -8, 100, 81, 127};

        add_seed(4, (const uint8_t *)tone0, sizeof tone0);
        add_seed(4, (const uint8_t *)tone1, sizeof tone1);
    }
}

static size_t mutate(uint8_t *out, const seed *a)
{
    size_t n = a->n;
    int rounds = 1 + (int)(rnd() % 6);

    memcpy(out, a->d, n);
    while (rounds--) {
        size_t i = rnd() % n;

        switch (rnd() % 7) {
        case 0:
            out[i] ^= (uint8_t)(1u << (rnd() & 7));
            break;
        case 1:
            out[i] = (uint8_t)rnd();
            break;
        case 2:
            if (n + 1 < MAX_LEN) {
                memmove(out + i + 1, out + i, n - i);
                out[i] = (uint8_t)rnd();
                ++n;
            }
            break;
        case 3:
            if (n > 8) {
                memmove(out + i, out + i + 1, n - i - 1);
                --n;
            }
            break;
        case 4: /* a chunk length or similar: overwrite four bytes with an extreme value */
            if (n > 4 && i + 4 <= n) {
                static const uint32_t v[] = {0, 1, 0xFF, 0x7FFF, 0xFFFF, 0x7FFFFFFF, 0xFFFFFFFF, 0x10000, 0x80000000u};
                uint32_t x = v[rnd() % (sizeof v / sizeof v[0])];

                out[i] = (uint8_t)(x >> 24);
                out[i + 1] = (uint8_t)(x >> 16);
                out[i + 2] = (uint8_t)(x >> 8);
                out[i + 3] = (uint8_t)x;
            }
            break;
        case 5: { /* splice the tail of another seed of the same target */
            const seed *b = &seeds[rnd() % (unsigned)nseeds];

            if (b->target == a->target && b->n > 4) {
                size_t j = rnd() % b->n, m = b->n - j;

                if (i + m < MAX_LEN) {
                    memcpy(out + i, b->d + j, m);
                    n = i + m;
                }
            }
            break;
        }
        default:
            if (n > 16) {
                size_t m = 1 + rnd() % 8;

                if (i + m <= n) {
                    memset(out + i, (int)(rnd() & 1 ? 0xFF : 0), m);
                }
            }
            break;
        }
    }
    return n;
}

int main(int argc, char **argv)
{
    long count = 1000, slow = 0;
    int only = -1, replay = 0;
    double max_ms = 1000, worst = 0, t0, t_all;
    static uint8_t in[MAX_LEN + 2], body[MAX_LEN];
    int first = argc;

    for (int i = 1; i < argc; ++i) {
        if (!strcmp(argv[i], "-n") && i + 1 < argc) {
            count = atol(argv[++i]);
        } else if (!strcmp(argv[i], "-s") && i + 1 < argc) {
            rng = (uint64_t)atol(argv[++i]) * 2654435761u + 1;
        } else if (!strcmp(argv[i], "-t") && i + 1 < argc) {
            only = atoi(argv[++i]);
        } else if (!strcmp(argv[i], "-m") && i + 1 < argc) {
            max_ms = atof(argv[++i]);
        } else if (!strcmp(argv[i], "-r")) {
            replay = 1;
        } else {
            first = i;
            break;
        }
    }
    if (replay) {
        for (int i = first; i < argc; ++i) {
            FILE *f = fopen(argv[i], "rb");
            size_t n;

            if (!f) {
                perror(argv[i]);
                return 1;
            }
            n = fread(in, 1, sizeof in, f);
            fclose(f);
            t0 = now_ms();
            LLVMFuzzerTestOneInput(in, n);
            if (now_ms() - t0 > max_ms) {
                fprintf(stderr, "%s: slow (%.0f ms)\n", argv[i], now_ms() - t0);
                ++slow;
            }
        }
        return slow ? 1 : 0;
    }
    for (int i = first; i < argc; ++i) {
        if (add_file(argv[i])) {
            return 1;
        }
    }
    builtin_seeds();
    t_all = now_ms();
    for (long it = 0; it < count; ++it) {
        const seed *a;
        size_t n;
        uint8_t sel;

        do {
            a = &seeds[rnd() % (unsigned)nseeds];
        } while (only >= 0 && a->target != only);
        n = mutate(body, a);
        sel = (uint8_t)a->target;
        if (a->target == 0 && (rnd() & 1)) {
            sel |= 0x80;
        }
        in[0] = sel;
        in[1] = (uint8_t)rnd();
        memcpy(in + 2, body, n);
        t0 = now_ms();
        LLVMFuzzerTestOneInput(in, n + 2);
        t0 = now_ms() - t0;
        if (t0 > worst) {
            worst = t0;
        }
        if (t0 > max_ms) {
            char name[64];
            FILE *f;

            snprintf(name, sizeof name, "slow-%ld.bin", it);
            f = fopen(name, "wb");
            if (f) {
                fwrite(in, 1, n + 2, f);
                fclose(f);
            }
            fprintf(stderr, "iteration %ld: %.0f ms (saved %s)\n", it, t0, name);
            ++slow;
        }
    }
    printf("mutate_main: %ld runs, %d seeds, worst %.0f ms, total %.1f s\n", count, nseeds, worst, (now_ms() - t_all) / 1000.0);
    return slow ? 1 : 0;
}
