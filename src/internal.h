/* SPDX-License-Identifier: MIT */
#ifndef MSS_INTERNAL_H
#define MSS_INTERNAL_H

#include "mss/mss.h"

#include <stdatomic.h>

/* A target with fast RAM and slow, shared flash (the RP2040, the RP2350) can build with -DMSS_RAM_DATA to keep the tables
 * the renderer reads in RAM, and with -DMSS_RAM_CODE to keep its inner loops there. The section names are the ones the
 * Pico SDK linker scripts place in RAM. */
#ifdef MSS_RAM_DATA
#define MSS_DATA __attribute__((section(".data.mss")))
#else
#define MSS_DATA
#endif
#ifdef MSS_RAM_CODE
#define MSS_HOT __attribute__((section(".time_critical.mss")))
#else
#define MSS_HOT
#endif

#define MSS_BLOCK 16
#define MSS_CHANNELS 17 /* 0..15 MIDI, 16 reserved for mss_play_tone */
#define MSS_TONE_CH 16

enum { EV_NOTE_OFF = 1, EV_NOTE_ON, EV_PROGRAM, EV_CC, EV_END, EV_BEND, EV_WAVE, EV_WAVE_OFF, EV_PCM_CTL, EV_MASTER };
/* EV_BEND: a = low 7 bits, b = high 7 bits. EV_WAVE: ch = audio channel 0..3, a = wave slot + 1.
 * EV_MASTER: a = the value of the master-volume Exclusive (43 79 vv 7F 00 mm; vv 06 in the old class, 07 in the others). EV_WAVE_OFF: ch. EV_PCM_CTL: ch, a = controller (7 volume, 10 pan, 11 expression), b = value. */

/* One compiled event. frame counts output frames from the start of the clip. */
typedef struct mss_event {
    uint32_t frame;
    uint8_t type;
    uint8_t ch;
    uint8_t a;
    uint8_t b;
} mss_event;

enum { ST_OFF, ST_ATTACK, ST_DECAY, ST_SUSTAIN, ST_RELEASE };

#define MSS_EMB_VOICES 64
#define MSS_EMB_MA2 0xFF /* the msb of a MA-2 voice; its lsb holds the whole bank byte */

/* A voice carried in a SMAF file's Exclusive messages, registered under its bank and program. */
typedef struct {
    uint8_t msb, lsb, pc, drumkey;
    int8_t shift; /* octave shift in semitones */
    mss_patch patch;
} emb_voice;

typedef struct {
    uint32_t phase;
    uint32_t inc;
    uint16_t env;  /* Q15 */
    uint16_t gain; /* Q15, from the patch's total level */
    uint32_t ka;             /* attack: env steps per block in 1/16 units, key-rate scaling applied */
    uint32_t kd, ks, kr;     /* decay, sustain, release: per-block coefficients, Q20, key-rate scaling applied */
    uint32_t frac;           /* the fractional part of the envelope change (attack: 1/16 steps; others: Q20) */
    uint8_t stage;
} op_state;

typedef struct {
    const mss_patch *patch;
    uint32_t tone_left; /* frames until an automatic release; 0 = none */
    uint16_t vel_gain;  /* Q15 */
    uint16_t lfo_g[4];  /* per-operator AM gain, Q15 */
    uint32_t lfo_ph;
    int16_t fb0, fb1, fb2a, fb2b;
    uint8_t active, ch, note, pitch, released, held, cmask;
    uint8_t tail, tail_pan; /* tail: rings on from an earlier pass, at the level and pan its channel had then */
    uint16_t tail_gain;     /* Q15 */
    op_state op[4];
} voice;

typedef struct {
    uint8_t program, volume, expression, sustain;
    uint8_t pan; /* 0..127, 64 = centre */
    uint8_t drum_lsb; /* 0 = no embedded drum bank; otherwise 1 + the LSB of bank MSB 125 */
    uint8_t emb; /* 0 = built-in; otherwise 1 + the index of the embedded voice chosen by Program Change */
    uint16_t gain; /* Q15, from volume and expression */
    int16_t bend;  /* -8192..8191 */
    uint16_t bend_range; /* in cents */
    uint8_t rpn_msb, rpn_lsb;
} channel;

#define MSS_DRUMS 8
#define DRUM_FIRST_KEY 35
#define DRUM_KEYS 47

/* Yamaha 4-bit ADPCM decoder and linear-interpolation resampler state (drums and PCM Audio Track). */
typedef struct {
    const uint8_t *data;
    uint32_t nibbles, pos, ph, inc; /* nibbles, next nibble, phase and step in Q16 source samples */
    int32_t x, step, prev, cur;
} adpcm_stream;

/* One percussion hit: a sampled wave being decoded and played. */
typedef struct {
    uint32_t n, end_n, ramp_n, choke_at; /* frames since the start, the end, a 2 ms fade, the choke */
    uint32_t vel_gain; /* Q15 */
    uint8_t active, key, choked;
    uint8_t tail; /* as in voice */
    uint16_t tail_gain;
    adpcm_stream adpcm;
} drum_voice;

#define MSS_PCM_VOICES 4
#define MSS_PCM_WAVES 8

/* A 4-bit ADPCM wave kept in the bulk region (SMAF PCM Audio Track). */
typedef struct {
    const uint8_t *data;
    uint32_t nibbles;
    uint32_t inc; /* source samples per output frame, Q16 */
} pcm_wave;

typedef struct {
    adpcm_stream adpcm;
    uint8_t active, vol, expr, pan;
    int32_t gl, gr; /* Q15 */
} pcm_voice;

typedef enum { CMD_START, CMD_STOP, CMD_REWIND, CMD_VOLUME, CMD_TONE } cmd_type;

typedef struct {
    int32_t type;
    int32_t a, b, c;
} mss_cmd;

#define RING_N 32u /* power of two */

struct mss_synth {
    mss_config cfg;
    const mss_profile *prof;
    void *bulk;
    size_t bulk_size;

    mss_cmd ring[RING_N];
    atomic_uint head; /* advanced by the control thread */
    atomic_uint tail; /* advanced by the render thread */
    atomic_int finished;
    atomic_uint position_frames;
    atomic_uint passes; /* ends of the clip reached since mss_create */

    /* written by the control thread while no clip is running */
    mss_patch *patches; /* MSS_PATCH_PROGRAMS entries in the bulk region */
    emb_voice *emb;     /* MSS_EMB_VOICES entries after the patches */
    int nemb;
    mss_event *events;  /* the rest of the bulk region */
    size_t event_cap;
    size_t event_cap_full;
    uint8_t *pcm_tail; /* wave data is stored downwards from the end of the bulk region */
    pcm_wave pcmw[MSS_PCM_WAVES];
    uint8_t pcm_id[MSS_PCM_WAVES];
    int npcm;
    size_t nevents;
    uint32_t end_frame;
    int loaded;
    uint8_t old_fmt; /* the file is in the MTR chunk 5 class, where the reference scales FM and drums by the master volume */

    /* render thread only */
    int playing;
    int loops_left;
    int new_pass; /* the clip is at its start: the next block resets the channels before the first events */
    int volume;
    uint8_t master_set; /* a master-volume Exclusive has arrived */
    uint8_t master_v;
    uint16_t master_gain; /* Q15 */
    int32_t limiter_gain; /* Q15, 32768 = no reduction */
    size_t cursor;
    uint32_t frame;
    channel chan[MSS_CHANNELS];
    voice *voices;
    int nvoices;
    drum_voice drums[MSS_DRUMS];
    pcm_voice pcmv[MSS_PCM_VOICES];
    int16_t blk[MSS_BLOCK];
    int16_t blk_r[MSS_BLOCK]; /* the right side of a stereo block */
    int blk_pos; /* next unread sample of blk; MSS_BLOCK when empty */

    uint32_t lfo_inc[4];              /* LFO phase step per block */
    uint32_t inc_tbl[128];            /* phase increment per sample, indexed by note */
    uint32_t k_atk[32];
    uint32_t k_dec[32]; /* per-block envelope coefficients by rate index (attack: 1/16 env steps; others: Q20) */
};

/* floor(x * g / 32768) for 0 <= g < 65536 and |x| below 2^24 without a 64-bit multiply (a library call on Cortex-M0+). */
static inline int32_t mul_shr15(int32_t x, int32_t g)
{
    return (x >> 15) * g + (((x & 0x7FFF) * g) >> 15);
}

extern const uint16_t mss_pan_gain[128];
extern const uint16_t mss_adpcm_step_adj[8];
extern const uint32_t mss_note_hz_q8[128];
extern const int16_t mss_wave[32][512];
extern const uint16_t mss_tl_gain[64];
extern const uint16_t mss_trim_frac[24];
extern const uint8_t mss_ksl_att[3][128];
extern const uint32_t mss_atk_us[32];
extern const uint32_t mss_dec_us[32];
extern const uint16_t mss_sl_level[16];
extern const uint16_t mss_vel_gain[128];
extern const uint16_t mss_drum_vel_gain[128];
extern const uint16_t mss_bend_frac[100];
extern const uint16_t mss_am_gain[5][33];
extern const uint16_t mss_tune_lfo_hz_q8[4];
extern const uint16_t mss_tune_dt_q20[4];
extern const uint32_t mss_tune_pitch_q16;
extern const uint16_t mss_tune_emb_gain_q14;
extern const uint16_t mss_tune_output_gain_q15;
extern const uint16_t mss_tune_drum_gain_q12;
extern const uint8_t mss_tune_ksr_base;
extern const uint8_t mss_tune_ksr_span;
extern const uint8_t mss_drum_pcm_data[];
extern const uint32_t mss_drum_pcm_idx[DRUM_KEYS][3][2];
extern const uint16_t mss_drum_pcm_rate_hz[DRUM_KEYS];
extern const uint16_t mss_drum_key_gain_q10[DRUM_KEYS];
#define MSS_DRUM_CLIP_NONE (1 << 24)
extern const uint8_t mss_tune_pm_shift;
extern const uint8_t mss_tune_fb_shift;
extern const uint8_t mss_tune_held_note;
extern const uint16_t mss_tune_pm_scale_q8;
extern const uint8_t mss_tune_old_master;
extern const uint16_t mss_tune_old_drum_headroom_q8;
extern const uint16_t mss_tune_old_drum_ceiling_q15;

/* Left and right gains (Q15) for a pan position: constant power, 0 dB at the centre and +3 dB on the near side at the edges. */
static inline void mss_pan_gains(int pan, int32_t *gl, int32_t *gr)
{
    pan &= 127;
    *gl = mss_pan_gain[127 - pan];
    *gr = mss_pan_gain[pan];
}

static inline void adpcm_init(adpcm_stream *a, const uint8_t *data, uint32_t nibbles, uint32_t inc)
{
    a->data = data;
    a->nibbles = nibbles;
    a->pos = 0;
    a->ph = 65536u;
    a->inc = inc;
    a->x = 0;
    a->step = 127;
    a->prev = 0;
    a->cur = 0;
}

/* Advances one output frame of a Yamaha 4-bit ADPCM stream with linear interpolation.
 * Returns 1 and writes the sample to *out, or returns 0 once the stream has faded to silence past its end. */
static inline int adpcm_step(adpcm_stream *a, int32_t *out)
{
    while (a->ph >= 65536u) {
        a->ph -= 65536u;
        a->prev = a->cur;
        if (a->pos < a->nibbles) {
            uint32_t i = a->pos++;
            int nib = (a->data[i >> 1] >> ((i & 1u) ? 4 : 0)) & 15;
            int mag = nib & 7;
            int32_t diff = ((2 * mag + 1) * a->step) >> 3;

            a->x += (nib & 8) ? -diff : diff;
            if (a->x > 32767) {
                a->x = 32767;
            } else if (a->x < -32768) {
                a->x = -32768;
            }
            a->step = (a->step * mss_adpcm_step_adj[mag]) >> 8;
            if (a->step < 127) {
                a->step = 127;
            } else if (a->step > 24576) {
                a->step = 24576;
            }
            a->cur = a->x;
        } else {
            a->cur = 0; /* one more step back to silence, then stop */
            if (a->pos > a->nibbles) {
                *out = 0;
                return 0;
            }
            ++a->pos;
        }
    }
    *out = a->prev + (((a->cur - a->prev) * (int32_t)(a->ph >> 2)) >> 14);
    a->ph += a->inc;
    return 1;
}

uint16_t mss_coef_q15(uint32_t block_us, uint32_t tau);

/* engine.c */
void engine_init(struct mss_synth *s);
void engine_reset(struct mss_synth *s);
void engine_reset_channels(struct mss_synth *s);
void engine_new_pass(struct mss_synth *s);
void engine_release_all(struct mss_synth *s);
void engine_dispatch(struct mss_synth *s, const mss_event *e);
void engine_tone(struct mss_synth *s, int note, int duration_ms, int volume);
void engine_block(struct mss_synth *s, int16_t outl[MSS_BLOCK], int16_t *outr);
void engine_default_patch(mss_patch *p, int program);
extern const uint8_t mss_gm_bank[];
extern const size_t mss_gm_bank_size;
int engine_patch_valid(const mss_patch *p);

/* embedded.c: voices in SMAF Exclusive messages (docs/voice-format.md). */
#define MSS_EMB_BYTES (MSS_EMB_VOICES * sizeof(emb_voice))
void emb_reset(struct mss_synth *s);
/* x is the data after F0 and the length, including the final F7. Unknown messages are ignored. */
void emb_exclusive(struct mss_synth *s, const uint8_t *x, size_t n);
/* The index of the voice registered under (msb, lsb, pc), or -1. */
int emb_find(const struct mss_synth *s, int msb, int lsb, int pc);

/* pcm.c: ADPCM waves of the PCM Audio Track. */
void pcm_reset(struct mss_synth *s); /* forgets the waves and gives their memory back to the events */
/* Stores a wave of the Awa chunk with wave number id; wt0 and wt1 are the two WaveType bytes. Unsupported types are dropped. */
void pcm_add(struct mss_synth *s, int id, int wt0, int wt1, const uint8_t *data, size_t len);
/* Stores a 4-bit ADPCM wave with an explicit sample rate (the Mwa chunks of a Stream PCM chunk). */
void pcm_add_rate(struct mss_synth *s, int id, uint32_t hz, const uint8_t *data, size_t len);
int pcm_slot(const struct mss_synth *s, int id); /* the wave slot of a wave number, or -1 */
void pcm_dispatch(struct mss_synth *s, const mss_event *e);
void pcm_stop(struct mss_synth *s);
/* Adds the audio channels to the left and right blocks (right may be NULL for mono). */
void pcm_block(struct mss_synth *s, int32_t l[MSS_BLOCK], int32_t *r);

/* drum.c */
void drum_reset(struct mss_synth *s);
void drum_note_on(struct mss_synth *s, int key, int vel);
void drum_block(struct mss_synth *s, int32_t acc[MSS_BLOCK]);

/* smf.c: compiles into s->events; returns an MSS_* code. */
int smf_compile(struct mss_synth *s, const uint8_t *data, size_t len);
/* Resets clip events, playback cursor and channel state before compiling a new clip. */
void mss_reset_clip(struct mss_synth *s);
/* Appends one event to s->events: MSS_OK or MSS_ERR_NOMEM. */
/* Q12 FM gain from the master volume: (master / 100)^2. */
uint32_t engine_fm_master_gain(const struct mss_synth *s);
int engine_old_laws(const struct mss_synth *s);
uint32_t engine_drum_vel_gain(const struct mss_synth *s, int vel);
int mss_emit(struct mss_synth *s, uint32_t frame, int type, int ch, int a, int b);

/* smaf.c: compiles the Score Tracks of a SMAF file into s->events. */
int smaf_compile(struct mss_synth *s, const uint8_t *data, size_t len);

/* tone.c: compiles an MMAPI tone sequence (JSR-135 ToneControl) into s->events. */
int tone_compile(struct mss_synth *s, const uint8_t *data, size_t len);

#endif
