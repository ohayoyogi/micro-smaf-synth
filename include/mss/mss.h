/* SPDX-License-Identifier: MIT */
/*
 * micro-smaf-synth: a small software synthesiser for microcontrollers.
 *
 * Input is MIDI-equivalent events. Standard MIDI Files, SMAF (.mmf) and MMAPI tone
 * sequences are compiled to one event stream when they are loaded. Output is 16-bit PCM.
 *
 * Portable C11. No malloc, no floating point on the render path, no operating system.
 *
 * THREADING
 *   Two threads use one mss_synth.
 *   - The control thread calls everything except mss_render().
 *   - The render thread calls only mss_render().
 *   Control calls that change playback state (start, stop, rewind, set_volume) post to an
 *   internal single-producer ring and return at once. The render thread applies them at
 *   the top of the next mss_render() call, so they take effect up to one block later.
 *   mss_load_* and mss_set_patch are not safe while the render thread is running a clip:
 *   call mss_stop() and wait for the next block, or load before the first mss_start().
 *
 * MEMORY
 *   The caller supplies two regions. "fast" holds state the render thread touches on every
 *   block and should be internal RAM. "bulk" holds clip data, compiled events and patches,
 *   which are read mostly in order, and may be external RAM. Nothing is allocated otherwise.
 */
#ifndef MSS_MSS_H
#define MSS_MSS_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define MSS_OK            0
#define MSS_ERR_ARG      (-1)  /* null pointer, bad value */
#define MSS_ERR_FORMAT   (-2)  /* the data is not a format this loader reads */
#define MSS_ERR_NOMEM    (-3)  /* the clip does not fit in the bulk region */
#define MSS_ERR_UNSUPPORTED (-4) /* not provided by this build; see mss_caps() */
#define MSS_ERR_BUSY     (-5)  /* the control ring is full; try again after a render */

#define MSS_MAX_FM_VOICES 32

/* Bits of mss_caps(). */
#define MSS_CAP_MIDI      (1u << 0)  /* mss_load_midi */
#define MSS_CAP_SMAF      (1u << 1)  /* mss_load_smaf */
#define MSS_CAP_TONE_SEQ  (1u << 2)  /* mss_load_tone_seq */
#define MSS_CAP_PATCH     (1u << 3)  /* mss_set_patch */
#define MSS_CAP_PITCH_BEND (1u << 4) /* pitch bend and RPN in MIDI input */

typedef struct mss_synth mss_synth;

typedef struct mss_config {
    int rate_hz;    /* output rate; 22050 is the design point */
    int channels;   /* 1 or 2 */
    int fm_voices;  /* simultaneous FM voices, 1..MSS_MAX_FM_VOICES */
} mss_config;

/* What the build provides, as a set of MSS_CAP_* bits. */
uint32_t mss_caps(void);

/* Bytes needed in each region. bulk_min excludes clip data, which the caller sizes. */
int mss_memory_needed(const mss_config *cfg, size_t *fast_bytes, size_t *bulk_min_bytes);

/*
 * Both regions must stay valid for the object's life and be 8-byte aligned.
 * Returns NULL when cfg is invalid, a region is too small or misaligned.
 */
mss_synth *mss_create(const mss_config *cfg, void *fast, size_t fast_size,
                      void *bulk, size_t bulk_size);

/* ---- control thread ---- */

/* Each loader copies the data into the bulk region, so the caller's buffer may move. */
int mss_load_midi(mss_synth *s, const uint8_t *smf, size_t len);
int mss_load_smaf(mss_synth *s, const uint8_t *mmf, size_t len);
/*
 * MMAPI ToneControl sequence (JSR-135): VERSION 1 first, then optional TEMPO and RESOLUTION, block
 * definitions and events. Notes play on MIDI channel 0 with program 80, the patch of mss_play_tone();
 * SET_VOLUME v sets CC 7 to v * 127 / 100. MSS_ERR_FORMAT for malformed or out-of-range input,
 * block recursion or PLAY_BLOCK nested deeper than 8; MSS_ERR_NOMEM when the events do not fit or
 * the expanded sequence exceeds 2^20 events.
 */
int mss_load_tone_seq(mss_synth *s, const uint8_t *seq, size_t len);

/*
 * FM voice patch: 2 or 4 operators (docs/voice-format.md).
 *
 * Per operator: multi 0..15 is the frequency multiple (0 = x0.5); tl 0..63 is the total level in
 * 0.75 dB steps (a modulator's phase deviation is 8*pi*2^(-tl/8) rad under the default pm_shift);
 * ar, dr, sr, rr 0..15 are the envelope rates (larger is faster; 0 holds for dr, sr and rr, and
 * never attacks for ar); sl 0..15 is the sustain attenuation (0 = no decay stage); ksl 0..3
 * attenuates high notes using the profile's ksl_att table; ksr 0..1 scales the rates with the
 * pitch; wave 0..31 selects the waveform; dt 0..7 detunes the operator (0 and 4 = none, 1..3 up,
 * 5..7 down); am 0..4 is the AM depth (0 = none, 1..4 use the profile's am_gain rows: 1.5, 3, 6,
 * 12 dB at the LFO peak in the default profile); vib 0..1 is stored and validated but not
 * rendered. The patch-level lfo 0..3 picks the AM rate.
 *
 * Algorithms for n_ops = 2: 0 = op0 modulates op1; 1 = both are carriers.
 * For n_ops = 4: 0 = all carriers; 1 = (0 + (1>2)) > 3, carrier 3; 2 = 0>1>2>3; 3 = (0>1) + (2>3);
 * 4 = 0 + (1>2>3); 5 = 0 + (1>2) + 3. fb (0..7) feeds op0 back into itself; fb2 does the same for op2 in alg 0 and 3.
 * trim is a gain of -24..0 dB in 0.25 dB steps (-96..0).
 */
typedef struct mss_op {
    uint8_t multi, tl, ar, dr, sr, rr, sl, ksl, ksr, wave, dt, vib, am;
} mss_op;

typedef struct mss_patch {
    uint8_t n_ops;  /* 2 or 4 */
    uint8_t alg;
    uint8_t fb;
    uint8_t fb2; /* 0..7, the feedback of op2 (n_ops = 4, alg 0 and 3) */
    int8_t trim;
    uint8_t lfo; /* 0..3 */
    mss_op op[4];
} mss_patch;

/*
 * The tables that decide how the engine sounds, as one set: the 32 waveforms, the envelope
 * times, the sustain and velocity curves, the key-scale level, and the voice bank that is
 * loaded at start. The engine reads them through this struct, so a build can ship its own
 * (see mss_default_profile) and a host can load another at run time (mss_set_profile).
 *
 * Every pointer must stay valid for the life of the synthesiser. The arrays are:
 *   wave           32 rows of 512 samples, a full period each; a silent waveform is a row of zeros
 *   atk_us         32 entries, the time of the linear attack ramp in microseconds by rate index
 *                  1..31 (index 0 unused: 0)
 *   dec_us         32 entries, the time constant of decay, sustain and release by rate index
 *   sl_level       16 entries, the sustain level by SL in Q15; entry 15 is silence
 *   vel_gain       128 entries, the FM velocity gain in Q15
 *   drum_vel_gain  128 entries, the drum velocity gain in Q15
 *   ksl_att        3 rows of 128 entries, the key-scale attenuation in total-level steps by
 *                  ksl 1..3 and note
 *   gm_bank        a voice bank (docs/voice-format.md) loaded at start, or NULL
 *   am_gain        5 rows of 33 entries: the gain in Q15 of an operator under AM by LFO triangle position
 *                  0..32; row 0 is unused (no AM), rows 1..4 are the AM depths 1..4
 *   lfo_hz_q8      the frequency of LFO 0..3 in Hz times 256
 *   dt_q20         the detune of DT 0..3 as a frequency ratio minus one in Q20 (DT 4..7 lower the pitch by the
 *                  amounts of DT 0..3)
 *   pitch_q16      a factor on every note frequency in Q16: 65536 is equal temperament
 *   emb_gain_q14   the gain of voices carried in a SMAF file, Q14 (16384 is unity)
 *   output_gain_q15 the gain of the whole mix before the limiter, Q15 (32767 is unity)
 *   drum_gain_q12  the gain of the drum samples against the FM voices, Q12 (4096 is unity)
 *   ksr_base, ksr_span  key-rate scaling adds (note - ksr_base) / ksr_span rate steps above ksr_base
 *   pm_scale_q8    a factor on the phase offset every modulator gives, Q8 (256 is unity; 64..1024)
 *   old_master     0: a file of the old class (Score Track number 5) is played by the same laws as the others.
 *                  Nonzero: it is played by the laws of old_drum_* below and by a linear FM velocity, and this is its
 *                  master volume (0..127) until its Exclusive arrives
 *   old_drum_headroom_q8  the old class's drum gain is min(1, headroom * v * m^2), v = velocity / 127, m = master / 127; Q8 (256 is 1)
 *   old_drum_ceiling_q15  the level that gain 1 stands for, as a fraction of the drum velocity gain at velocity 100, Q15
 */
typedef struct mss_profile {
    const int16_t (*wave)[512];
    const uint32_t *atk_us;
    const uint32_t *dec_us;
    const uint16_t *sl_level;
    const uint16_t *vel_gain;
    const uint16_t *drum_vel_gain;
    const uint8_t (*ksl_att)[128];
    const uint8_t *gm_bank;
    size_t gm_bank_size;
    const uint16_t (*am_gain)[33];
    uint16_t lfo_hz_q8[4];
    uint16_t dt_q20[4];
    uint32_t pitch_q16;
    uint16_t emb_gain_q14;
    uint16_t output_gain_q15;
    uint16_t drum_gain_q12;
    uint8_t ksr_base;
    uint8_t ksr_span;
    uint8_t pm_shift;   /* a modulator's Q15 output becomes a phase offset of 2^(pm_shift + 1) / 2^32 turns per unit: 19 makes full scale 8 pi */
    uint8_t fb_shift;   /* the feedback phase is (previous two outputs) * 2^fb / 2^fb_shift of pi; 6 is the default */
    const uint8_t *drum_pcm;          /* 4-bit ADPCM of the drum keys 35..81, low nibble first */
    const uint32_t (*drum_idx)[3][2]; /* per key and velocity layer (below 64, below 96, above): byte offset into drum_pcm, nibbles; 0 nibbles = silent */
    const uint16_t *drum_rate_hz;     /* per key: the sampling rate of its waves */
    const uint16_t *drum_key_gain_q10; /* per key: the level of its waves before the velocity, Q10 (1024 is unity; at most 60000) */
    uint32_t drum_clip;               /* the level at which a wave saturates after its key gain, with 32768 as the full scale of the wave */
    uint8_t held_note;  /* SMAF Mobile Standard: 1 = a note-on for a key whose note has not ended is ignored; 0 = it restarts the note */
    uint16_t pm_scale_q8;
    uint8_t old_master;
    uint16_t old_drum_headroom_q8;
    uint16_t old_drum_ceiling_q15;
} mss_profile;

/* The built-in Nijishizuku profile, equivalent to profiles/nijishizuku.mspf.
 * To use the previous built-in sound, parse profiles/classic.mspf and call
 * mss_set_profile immediately after mss_create. Keep both the parsed struct
 * and its backing bytes alive for the life of the synthesiser. */
const mss_profile *mss_default_profile(void);

/*
 * A profile in one block of memory (a file, a flash partition). The block is little-endian and
 * the loader does not copy the tables: the arrays point into it, so it must stay where it is,
 * at an address that is a multiple of 4, for the life of the synthesiser.
 *
 *   0       "MSPF", the version (3 or 4), three zero bytes, the length of the whole block (u32)
 *   12      wave           32 x 512 x i16
 *   32780   atk_us         32 x u32
 *   32908   dec_us         32 x u32
 *   33036   sl_level       16 x u16
 *   33068   vel_gain       128 x u16
 *   33324   drum_vel_gain  128 x u16
 *   33580   ksl_att        3 x 128 x u8
 *   33964   pitch_q16 (u32), emb_gain_q14 (u16), output_gain_q15 (u16), ksr_base (u8), ksr_span (u8), drum_gain_q12 (u16)
 *   33976   pm_shift (u8), fb_shift (u8), held_note (u8), 0
 *   33980   lfo_hz_q8      4 x u16
 *   33988   dt_q20         4 x u16
 *   33996   am_gain        5 x 33 x u16, then 2 zero bytes
 *   34328   the length of the voice bank (u32), then the bank itself (0 = none), then 0..3 zero bytes up to a multiple of 4
 *   then    the length of the drum block (u32; 0 = use built-in Nijishizuku drums, so older drumless files change sound), then the block:
 *             clip     u32, the drum_clip
 *             rate_hz  47 x u16 (keys 35..81), 2 zero bytes
 *             key_gain 47 x u16 (drum_key_gain_q10), 2 zero bytes
 *             idx      47 x 3 x { offset u32, nibbles u32 }, as drum_idx
 *             pcm      the ADPCM bytes
 *   Version 4 only, the last 12 bytes of the block (the drum block ends before them): pm_scale_q8 (u16),
 *   old_drum_headroom_q8 (u16), old_drum_ceiling_q15 (u16), old_master (u8), 5 zero bytes. A version 3 block has
 *   pm_scale_q8 256 and old_master 0.
 */
#define MSS_PROFILE_EXT 12u
#define MSS_PROFILE_BLOB_MIN 34336u
#define MSS_DRUM_BLOCK_MIN 1324u
int mss_profile_parse(const void *blob, size_t len, mss_profile *out);

/*
 * Use another profile. Call it right after mss_create and before anything is loaded or
 * rendered: it recomputes the envelope coefficients and replaces the built-in programs with
 * the profile's voice bank. MSS_ERR_ARG when a pointer other than gm_bank is NULL.
 */
int mss_set_profile(mss_synth *s, const mss_profile *profile);

#define MSS_PATCH_PROGRAMS 128

/*
 * Register a voice patch under (bank, program). Only bank 0 is stored in this build; len must be
 * sizeof(mss_patch). Used for voices carried inside a SMAF file and by a host application.
 */
int mss_set_patch(mss_synth *s, int bank, int program, const void *patch, size_t len);

/* Bank 0 only: MSS_ERR_UNSUPPORTED for other banks. MSS_ERR_ARG for a malformed patch. */

/* Serialized patch: 4 + 6 * n_ops bytes. Both return the byte count, or a negative MSS_ERR_*. */
#define MSS_PATCH_BYTES_MAX 28
int mss_patch_encode(const mss_patch *p, uint8_t *out, size_t cap);
int mss_patch_decode(const uint8_t *in, size_t len, mss_patch *out);

/*
 * Voice bank file ("MSVB", docs/voice-format.md): registers every bank 0 entry through
 * mss_set_patch and skips other banks. Returns MSS_OK, or an error with the earlier entries kept.
 */
int mss_load_voices(mss_synth *s, const uint8_t *bank, size_t len);

/* One note that does not disturb a loaded clip. note is a MIDI note number, volume 0..100. */
/* The note uses its own channel and a sustained patch; it is cut off after duration_ms. */
int mss_play_tone(mss_synth *s, int note, int duration_ms, int volume);

/* loop_count: 1 plays once, n plays n times, -1 repeats until mss_stop(). */
int mss_start(mss_synth *s, int loop_count);
/* How many times a clip has reached its end since mss_create(), the last pass of mss_start() included. It only
 * counts up (modulo 2^32), so a player that reports every pass takes the difference to the count it saw before. */
uint32_t mss_passes(const mss_synth *s);
int mss_stop(mss_synth *s);
int mss_rewind(mss_synth *s);
int mss_set_volume(mss_synth *s, int level); /* 0..100 */

/* -1 when unknown. */
long mss_duration_ms(const mss_synth *s);
long mss_position_ms(const mss_synth *s);

/* Nonzero once the clip has finished and will not resume. Cleared by the next mss_start(). */
int mss_finished(const mss_synth *s);

/* ---- render thread ---- */

/*
 * Write exactly `frames` frames (interleaved when channels is 2). A synth with nothing to
 * play writes silence. Returns the number of frames written, which is `frames`.
 */
size_t mss_render(mss_synth *s, int16_t *out, size_t frames);

#ifdef __cplusplus
}
#endif

#endif /* MSS_MSS_H */
