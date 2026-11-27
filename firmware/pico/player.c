/* SPDX-License-Identifier: MIT */
/* Plays each embedded clip through an I2S amplifier (MAX98357A or similar), in a loop.
 * PIO I2S + one DMA channel reading a 4-chunk ring; rendering runs on core 1.
 * A 440 Hz tone comes first to check the wiring. Per clip it reports render time against the time
 * one chunk lasts, over USB serial. Defaults: 24 kHz, mono render sent to both channels. */
#include "mss/mss.h"
#include "songs.h"

#include "audio_i2s.pio.h"
#include "hardware/clocks.h"
#include "hardware/dma.h"
#include "hardware/pio.h"
#include "hardware/vreg.h"
#include "pico/multicore.h"
#include "pico/stdlib.h"
#include "pico/time.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#ifndef MSS_RATE
#define MSS_RATE 24000
#endif
#ifndef MSS_CHANNELS
#define MSS_CHANNELS 1 /* 1: render mono, send to both sides; 2: render stereo */
#endif
#ifndef MSS_PIN_BCLK
#define MSS_PIN_BCLK 4 /* LRC is the next pin */
#endif
#ifndef MSS_PIN_DIN
#define MSS_PIN_DIN 6
#endif
#ifndef FW_SYS_KHZ
#define FW_SYS_KHZ 0
#endif
#ifndef MSS_LEVEL_SHIFT
#define MSS_LEVEL_SHIFT 0 /* output >> n: 1 is -6 dB */
#endif
#define MSS_PIN_LRC (MSS_PIN_BCLK + 1)
#define CHUNK 256 /* frames; a multiple of the engine's 16-frame block */
#define RING_CHUNKS 4
#define VOICES 16
#define TAIL_MS 1500
#define STACK_WORDS 4096 /* 16 KiB: the SMAF loader needs about 8 KiB */

static uint8_t fast_mem[16384] __attribute__((aligned(8)));
static uint8_t bulk_mem[192 * 1024] __attribute__((aligned(8)));
static uint32_t ring[RING_CHUNKS * CHUNK] __attribute__((aligned(RING_CHUNKS * CHUNK * 4)));
static int16_t blk[CHUNK * MSS_CHANNELS];
static uint32_t core1_stack[STACK_WORDS];
static int dma_ch;
static uint32_t filled, played, last_cur;
static uint32_t underruns;

static int is_smaf(const unsigned char *d, size_t n)
{
    return n >= 4 && memcmp(d, "MMMD", 4) == 0;
}

static uint32_t cur_chunk(void)
{
    return ((dma_hw->ch[dma_ch].read_addr - (uint32_t)ring) / (CHUNK * 4)) % RING_CHUNKS;
}

static void poll_played(void)
{
    uint32_t c = cur_chunk();

    played += (c - last_cur) % RING_CHUNKS;
    last_cur = c;
}

/* Queues one chunk (CHUNK frames in blk); waits while the ring is full. */
static void push(void)
{
    uint32_t *dst;

    for (;;) {
        poll_played();
        if (filled - played < RING_CHUNKS) {
            break;
        }
        tight_loop_contents();
    }
    if (played >= filled) {
        ++underruns;
    }
    dst = &ring[(filled % RING_CHUNKS) * CHUNK];
    for (int i = 0; i < CHUNK; ++i) {
        uint16_t l = (uint16_t)(blk[MSS_CHANNELS * i] >> MSS_LEVEL_SHIFT);
        uint16_t r = (uint16_t)(blk[MSS_CHANNELS * i + MSS_CHANNELS - 1] >> MSS_LEVEL_SHIFT);

        dst[i] = ((uint32_t)l << 16) | r;
    }
    ++filled;
}

static void audio_start(void)
{
    PIO pio = pio0;
    uint sm = 0;
    uint off = pio_add_program(pio, &audio_i2s_program);
    pio_sm_config c = audio_i2s_program_get_default_config(off);
    float clk = (float)clock_get_hz(clk_sys) / (MSS_RATE * 64.0f);

    sm_config_set_out_pins(&c, MSS_PIN_DIN, 1);
    sm_config_set_sideset_pins(&c, MSS_PIN_BCLK);
    sm_config_set_out_shift(&c, false, true, 32);
    sm_config_set_fifo_join(&c, PIO_FIFO_JOIN_TX);
    sm_config_set_clkdiv(&c, clk);
    pio_gpio_init(pio, MSS_PIN_DIN);
    pio_gpio_init(pio, MSS_PIN_BCLK);
    pio_gpio_init(pio, MSS_PIN_LRC);
    pio_sm_set_consecutive_pindirs(pio, sm, MSS_PIN_BCLK, 2, true);
    pio_sm_set_consecutive_pindirs(pio, sm, MSS_PIN_DIN, 1, true);
    pio_sm_init(pio, sm, off, &c);

    dma_ch = dma_claim_unused_channel(true);
    dma_channel_config d = dma_channel_get_default_config(dma_ch);
    channel_config_set_transfer_data_size(&d, DMA_SIZE_32);
    channel_config_set_read_increment(&d, true);
    channel_config_set_write_increment(&d, false);
    channel_config_set_ring(&d, false, 12); /* read side wraps at 4096 bytes */
    channel_config_set_dreq(&d, pio_get_dreq(pio, sm, true));
    dma_channel_configure(dma_ch, &d, &pio->txf[sm], ring, 0xFFFFFFF0u, false);

    memset(ring, 0, sizeof ring);
    filled = played = last_cur = 0;
    pio_sm_exec(pio, sm, pio_encode_jmp(off + audio_i2s_offset_entry_point));
}

static void audio_run(void)
{
    dma_channel_start(dma_ch);
    pio_sm_set_enabled(pio0, 0, true);
}

/* 440 Hz, 1 s each at amplitudes 2000, 8000, 20000 and 30000 (of 32767). */
static void test_tone(void)
{
    static const int16_t amp[] = {2000, 8000, 20000, 30000};
    static int16_t table[256];
    uint32_t ph = 0, inc = (uint32_t)(440.0 * 4294967296.0 / MSS_RATE);

    for (int i = 0; i < 256; ++i) {
        table[i] = (int16_t)(32000 * sin(2 * M_PI * i / 256));
    }
    for (unsigned a = 0; a < sizeof amp / sizeof amp[0]; ++a) {
        printf("440 Hz test tone, amplitude %d, 1 s\n", amp[a]);
        for (int n = 0; n < MSS_RATE / CHUNK; ++n) {
            for (int k = 0; k < CHUNK; ++k) {
                blk[MSS_CHANNELS * k] = blk[MSS_CHANNELS * k + MSS_CHANNELS - 1] =
                    (int16_t)((table[ph >> 24] * amp[a]) / 32000);
                ph += inc;
            }
            push();
            if (a == 0 && n == RING_CHUNKS - 2) {
                audio_run();
            }
        }
    }
}

/* Fills the whole ring with silence, so the DMA loop is quiet while a clip loads, then
 * restarts the bookkeeping one chunk ahead of the read position. */
static void silence_ring(void)
{
    memset(blk, 0, sizeof blk);
    for (int i = 0; i < RING_CHUNKS; ++i) {
        push();
    }
    for (int i = 0; i < RING_CHUNKS; ++i) {
        push();
    }
}

static void resync(void)
{
    uint32_t c = cur_chunk();

    played = filled - filled % RING_CHUNKS + c;
    last_cur = c;
    filled = played + RING_CHUNKS - 1; /* a cushion of silence, so the first heavy blocks of a clip cannot run the ring dry */
}

static void play(const struct mss_song *song)
{
    mss_config cfg = {MSS_RATE, MSS_CHANNELS, VOICES};
    mss_synth *s = mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem);
    uint64_t worst = 0, total = 0;
    long chunks = 0, tail = 0;
    int r;

    if (s == NULL) {
        printf("%s: mss_create failed\n", song->name);
        return;
    }
    silence_ring();
    r = is_smaf(song->data, song->size) ? mss_load_smaf(s, song->data, song->size)
                                        : mss_load_midi(s, song->data, song->size);
    if (r != MSS_OK) {
        printf("%s: load failed (%d)\n", song->name, r);
        return;
    }
    printf("%s: %ld ms\n", song->name, mss_duration_ms(s));
    resync();
    underruns = 0;
    mss_start(s, 1);
    for (;;) {
        uint64_t t0 = time_us_64(), dt;

        mss_render(s, blk, CHUNK);
        dt = time_us_64() - t0;
        push();
        total += dt;
        if (dt > worst) {
            worst = dt;
        }
        ++chunks;
        if (mss_finished(s) && ++tail * CHUNK * 1000L / MSS_RATE >= TAIL_MS) {
            break;
        }
    }
    {
        uint32_t chunk_us = (uint32_t)(CHUNK * 1000000ull / MSS_RATE);
        uint32_t mean_us = (uint32_t)(total / (uint64_t)chunks);
        uint32_t mean_pm = (uint32_t)(total * 1000ull / ((uint64_t)chunks * chunk_us));
        uint32_t worst_pm = (uint32_t)(worst * 1000ull / chunk_us);

        printf("  render mean %u.%u %% (%u us), worst chunk %u.%u %% (%u us) of %u us, underruns %u\n",
               (unsigned)(mean_pm / 10), (unsigned)(mean_pm % 10), (unsigned)mean_us,
               (unsigned)(worst_pm / 10), (unsigned)(worst_pm % 10), (unsigned)worst, (unsigned)chunk_us,
               (unsigned)underruns);
    }
}

static void core1_main(void)
{
    audio_start();
    test_tone();
    for (;;) {
        for (int i = 0; i < mss_song_count; ++i) {
            play(&mss_songs[i]);
        }
    }
}

int main(void)
{
    if (FW_SYS_KHZ > 133000) {
        vreg_set_voltage(VREG_VOLTAGE_1_15);
        sleep_ms(2);
    }
    if (FW_SYS_KHZ != 0) {
        set_sys_clock_khz(FW_SYS_KHZ, true);
    }
    stdio_init_all();
    sleep_ms(3000);
    printf("\nmicro-smaf-synth player: %d Hz, %d ch render, %d voices; sys %u kHz; I2S BCLK %d, LRC %d, DIN %d\n",
           MSS_RATE, MSS_CHANNELS, VOICES, (unsigned)(clock_get_hz(clk_sys) / 1000), MSS_PIN_BCLK, MSS_PIN_LRC,
           MSS_PIN_DIN);
    multicore_launch_core1_with_stack(core1_main, core1_stack, sizeof core1_stack);
    for (;;) {
        sleep_ms(1000);
    }
}
