/* SPDX-License-Identifier: MIT */
/* Render-cost benchmark: plays each embedded clip once at 22.05 kHz, mono, 16 voices, as fast as
 * the core allows, and reports the cost in percent of real time over USB serial. */
#include "mss/mss.h"
#include "songs.h"

#include "hardware/clocks.h"
#include "pico/stdlib.h"

#include <stdio.h>
#include <string.h>

#ifndef FW_SYS_KHZ
#define FW_SYS_KHZ 0
#endif

#define RATE 22050
#define CHUNK 256
#define VOICES 16

static uint8_t fast_mem[16384] __attribute__((aligned(8)));
static uint8_t bulk_mem[192 * 1024] __attribute__((aligned(8)));
static int16_t pcm[CHUNK];

static int is_smaf(const unsigned char *d, size_t n)
{
    return n >= 4 && memcmp(d, "MMMD", 4) == 0;
}

static void run(const struct mss_song *song)
{
    mss_config cfg = {RATE, 1, VOICES};
    mss_synth *s = mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem);
    uint64_t t0, t1, worst = 0, frames = 0;
    int r;

    if (s == NULL) {
        printf("%s: mss_create failed\n", song->name);
        return;
    }
    t0 = time_us_64();
    r = is_smaf(song->data, song->size) ? mss_load_smaf(s, song->data, song->size)
                                        : mss_load_midi(s, song->data, song->size);
    t1 = time_us_64();
    if (r != MSS_OK) {
        printf("%s: load failed (%d)\n", song->name, r);
        return;
    }
    printf("%s: load %llu us, %ld ms of music\n", song->name, (unsigned long long)(t1 - t0),
           mss_duration_ms(s));
    mss_start(s, 1);
    t0 = time_us_64();
    do {
        uint64_t b0 = time_us_64(), b1;

        mss_render(s, pcm, CHUNK);
        b1 = time_us_64();
        if (b1 - b0 > worst) {
            worst = b1 - b0;
        }
        frames += CHUNK;
    } while (!mss_finished(s));
    t1 = time_us_64();
    {
        double real_us = (double)frames * 1e6 / RATE;
        double chunk_us = (double)CHUNK * 1e6 / RATE;

        printf("  render %llu us for %.0f us of audio: %.2f %% of real time; worst %d-frame call %llu us (%.1f %%)\n",
               (unsigned long long)(t1 - t0), real_us, 100.0 * (double)(t1 - t0) / real_us, CHUNK,
               (unsigned long long)worst, 100.0 * (double)worst / chunk_us);
    }
}

int main(void)
{
    if (FW_SYS_KHZ != 0) {
        set_sys_clock_khz(FW_SYS_KHZ, true);
    }
    stdio_init_all();
    for (;;) {
        size_t fast_n, bulk_n;
        mss_config cfg = {RATE, 1, VOICES};

        while (!stdio_usb_connected()) {
            sleep_ms(100);
        }
        sleep_ms(500);
        mss_memory_needed(&cfg, &fast_n, &bulk_n);
        printf("\nmicro-smaf-synth bench: sys clock %lu kHz, %d Hz mono, %d voices, state %u B + %u B\n",
               (unsigned long)(clock_get_hz(clk_sys) / 1000), RATE, VOICES, (unsigned)fast_n,
               (unsigned)bulk_n);
        for (int i = 0; i < mss_song_count; ++i) {
            run(&mss_songs[i]);
        }
        printf("press any key to run again\n");
        (void)getchar();
    }
}
