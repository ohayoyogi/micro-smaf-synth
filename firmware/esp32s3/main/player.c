/* SPDX-License-Identifier: MIT */
/* Plays each embedded clip through an I2S amplifier (MAX98357A or similar), in a loop.
 * 48 kHz stereo, 16 voices, rendered on core 1. A 440 Hz tone comes first to check the wiring.
 * Per clip it reports the worst render time against the time one chunk lasts, over USB serial. */
#include "mss/mss.h"
#include "songs.h"

#include "driver/i2s_std.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#ifndef MSS_RATE
#define MSS_RATE 48000
#endif
#ifndef MSS_PIN_BCLK
#define MSS_PIN_BCLK 4
#endif
#ifndef MSS_PIN_LRC
#define MSS_PIN_LRC 5
#endif
#ifndef MSS_PIN_DIN
#define MSS_PIN_DIN 6
#endif
#define CHUNK 480 /* 10 ms at 48 kHz, a multiple of the engine's 16-frame block */
#define VOICES 16
#define BULK_SIZE (192 * 1024)
#define TAIL_MS 1500

static uint8_t fast_mem[16384] __attribute__((aligned(8)));
static uint8_t *bulk_mem;
static int16_t pcm[CHUNK * 2];
static i2s_chan_handle_t tx;

static int is_smaf(const unsigned char *d, size_t n)
{
    return n >= 4 && memcmp(d, "MMMD", 4) == 0;
}

static void write_all(const void *p, size_t n)
{
    size_t done;

    i2s_channel_write(tx, p, n, &done, portMAX_DELAY);
}

static int i2s_start(void)
{
    i2s_chan_config_t chan = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_AUTO, I2S_ROLE_MASTER);
    i2s_std_config_t std = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(MSS_RATE),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO),
        .gpio_cfg = {.mclk = I2S_GPIO_UNUSED, .bclk = MSS_PIN_BCLK, .ws = MSS_PIN_LRC,
                     .dout = MSS_PIN_DIN, .din = I2S_GPIO_UNUSED},
    };

    chan.dma_desc_num = 6;
    chan.dma_frame_num = CHUNK;
    std.slot_cfg.slot_bit_width = I2S_SLOT_BIT_WIDTH_32BIT;
    if (i2s_new_channel(&chan, &tx, NULL) != ESP_OK || i2s_channel_init_std_mode(tx, &std) != ESP_OK ||
        i2s_channel_enable(tx) != ESP_OK) {
        printf("I2S init failed (BCLK %d, LRC %d, DIN %d)\n", MSS_PIN_BCLK, MSS_PIN_LRC, MSS_PIN_DIN);
        return -1;
    }
    return 0;
}

static void test_tone(void)
{
    double ph = 0;

    printf("440 Hz test tone, 2 s\n");
    for (int n = 0; n < 2 * MSS_RATE / CHUNK; ++n) {
        for (int i = 0; i < CHUNK; ++i) {
            int16_t v = (int16_t)(8000 * sin(ph));

            ph += 2 * M_PI * 440 / MSS_RATE;
            pcm[2 * i] = pcm[2 * i + 1] = v;
        }
        write_all(pcm, sizeof pcm);
    }
}

static void play(const struct mss_song *song)
{
    mss_config cfg = {MSS_RATE, 2, VOICES};
    mss_synth *s = mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, BULK_SIZE);
    uint64_t worst = 0, total = 0;
    long chunks = 0, tail = 0;
    int r;

    if (s == NULL) {
        printf("%s: mss_create failed\n", song->name);
        return;
    }
    r = is_smaf(song->data, song->size) ? mss_load_smaf(s, song->data, song->size)
                                        : mss_load_midi(s, song->data, song->size);
    if (r != MSS_OK) {
        printf("%s: load failed (%d)\n", song->name, r);
        return;
    }
    printf("%s: %ld ms\n", song->name, mss_duration_ms(s));
    mss_start(s, 1);
    for (;;) {
        uint64_t t0 = esp_timer_get_time(), dt;

        mss_render(s, pcm, CHUNK);
        dt = (uint64_t)esp_timer_get_time() - t0;
        write_all(pcm, sizeof pcm);
        total += dt;
        if (dt > worst) {
            worst = dt;
        }
        ++chunks;
        if (mss_finished(s) && ++tail * CHUNK * 1000L / MSS_RATE >= TAIL_MS) {
            break;
        }
    }
    printf("  render mean %.1f %% of real time, worst chunk %.1f %% (%llu us of %d us)\n",
           100.0 * (double)total / ((double)chunks * CHUNK * 1e6 / MSS_RATE),
           100.0 * (double)worst / (CHUNK * 1e6 / MSS_RATE), (unsigned long long)worst,
           (int)(CHUNK * 1000000L / MSS_RATE));
}

static void player_task(void *arg)
{
    (void)arg;
    if (i2s_start() != 0) {
        vTaskDelete(NULL);
    }
    test_tone();
    for (;;) {
        for (int i = 0; i < mss_song_count; ++i) {
            play(&mss_songs[i]);
        }
    }
}

void app_main(void)
{
    bulk_mem = heap_caps_aligned_alloc(8, BULK_SIZE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (bulk_mem == NULL) {
        bulk_mem = heap_caps_aligned_alloc(8, BULK_SIZE, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    }
    vTaskDelay(pdMS_TO_TICKS(2000));
    printf("\nmicro-smaf-synth player: %d Hz stereo, %d voices; I2S BCLK %d, LRC %d, DIN %d\n", MSS_RATE,
           VOICES, MSS_PIN_BCLK, MSS_PIN_LRC, MSS_PIN_DIN);
    xTaskCreatePinnedToCore(player_task, "player", 24576, NULL, configMAX_PRIORITIES - 2, NULL, 1);
}
