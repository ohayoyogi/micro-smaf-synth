/* SPDX-License-Identifier: MIT */
/* Public API: the control ring, the playback state machine and the render loop. */
#include "internal.h"

#include <string.h>

static size_t align8(size_t n)
{
    return (n + 7u) & ~(size_t)7u;
}

uint32_t mss_caps(void)
{
    return MSS_CAP_MIDI | MSS_CAP_SMAF | MSS_CAP_TONE_SEQ | MSS_CAP_PATCH | MSS_CAP_PITCH_BEND;
}

static int cfg_valid(const mss_config *c)
{
    return c != NULL && c->rate_hz >= 8000 && c->rate_hz <= 48000 &&
           (c->channels == 1 || c->channels == 2) &&
           c->fm_voices >= 1 && c->fm_voices <= MSS_MAX_FM_VOICES;
}

int mss_memory_needed(const mss_config *cfg, size_t *fast_bytes, size_t *bulk_min_bytes)
{
    if (!cfg_valid(cfg) || fast_bytes == NULL || bulk_min_bytes == NULL) {
        return MSS_ERR_ARG;
    }
    *fast_bytes = align8(sizeof(struct mss_synth)) + (size_t)cfg->fm_voices * sizeof(voice);
    *bulk_min_bytes = MSS_PATCH_PROGRAMS * sizeof(mss_patch) + MSS_EMB_BYTES + sizeof(mss_event);
    return MSS_OK;
}

mss_synth *mss_create(const mss_config *cfg, void *fast, size_t fast_size,
                      void *bulk, size_t bulk_size)
{
    size_t need_fast, need_bulk;
    mss_synth *s;

    if (mss_memory_needed(cfg, &need_fast, &need_bulk) != MSS_OK) {
        return NULL;
    }
    if (fast == NULL || ((uintptr_t)fast & 7u) != 0 || fast_size < need_fast) {
        return NULL;
    }
    if (bulk_size > 0 && (bulk == NULL || ((uintptr_t)bulk & 7u) != 0)) {
        return NULL;
    }
    if (bulk_size < need_bulk) {
        return NULL;
    }

    s = (mss_synth *)fast;
    memset(s, 0, sizeof *s);
    s->cfg = *cfg;
    s->bulk = bulk;
    s->bulk_size = bulk_size;
    s->volume = 100;
    s->voices = (voice *)((unsigned char *)fast + align8(sizeof *s));
    s->nvoices = cfg->fm_voices;
    memset(s->voices, 0, (size_t)s->nvoices * sizeof(voice));
    s->patches = (mss_patch *)bulk;
    for (int i = 0; i < MSS_PATCH_PROGRAMS; ++i) {
        engine_default_patch(&s->patches[i], i);
    }
    s->prof = mss_default_profile();
    if (s->prof->gm_bank != NULL) {
        (void)mss_load_voices(s, s->prof->gm_bank, s->prof->gm_bank_size);
    }
    s->emb = (emb_voice *)(s->patches + MSS_PATCH_PROGRAMS);
    s->events = (mss_event *)(s->emb + MSS_EMB_VOICES);
    s->event_cap = (bulk_size - MSS_PATCH_PROGRAMS * sizeof(mss_patch) - MSS_EMB_BYTES) / sizeof(mss_event);
    s->event_cap_full = s->event_cap;
    s->pcm_tail = (uint8_t *)bulk + bulk_size;
    engine_init(s);
    return s;
}

static int post(mss_synth *s, int32_t type, int32_t a, int32_t b, int32_t c)
{
    unsigned head = atomic_load_explicit(&s->head, memory_order_relaxed);
    unsigned tail = atomic_load_explicit(&s->tail, memory_order_acquire);

    if (head - tail >= RING_N) {
        return MSS_ERR_BUSY;
    }
    s->ring[head & (RING_N - 1u)] = (mss_cmd){type, a, b, c};
    atomic_store_explicit(&s->head, head + 1u, memory_order_release);
    return MSS_OK;
}

int mss_load_midi(mss_synth *s, const uint8_t *smf, size_t len)
{
    if (s == NULL || smf == NULL) {
        return MSS_ERR_ARG;
    }
    return smf_compile(s, smf, len);
}

int mss_load_smaf(mss_synth *s, const uint8_t *mmf, size_t len)
{
    if (s == NULL || mmf == NULL) {
        return MSS_ERR_ARG;
    }
    return smaf_compile(s, mmf, len);
}

int mss_load_tone_seq(mss_synth *s, const uint8_t *seq, size_t len)
{
    if (s == NULL || seq == NULL) {
        return MSS_ERR_ARG;
    }
    return tone_compile(s, seq, len);
}

int mss_set_patch(mss_synth *s, int bank, int program, const void *patch, size_t len)
{
    mss_patch p;

    if (s == NULL || patch == NULL || program < 0 || program >= MSS_PATCH_PROGRAMS ||
        len != sizeof p) {
        return MSS_ERR_ARG;
    }
    if (bank != 0) {
        return MSS_ERR_UNSUPPORTED;
    }
    memcpy(&p, patch, sizeof p);
    if (!engine_patch_valid(&p)) {
        return MSS_ERR_ARG;
    }
    s->patches[program] = p;
    return MSS_OK;
}

int mss_play_tone(mss_synth *s, int note, int duration_ms, int volume)
{
    if (s == NULL || note < 0 || note > 127 || duration_ms <= 0 || volume < 0 || volume > 100) {
        return MSS_ERR_ARG;
    }
    return post(s, CMD_TONE, note, duration_ms, volume);
}

int mss_start(mss_synth *s, int loop_count)
{
    if (s == NULL || loop_count == 0 || loop_count < -1) {
        return MSS_ERR_ARG;
    }
    atomic_store_explicit(&s->finished, 0, memory_order_relaxed);
    return post(s, CMD_START, loop_count, 0, 0);
}

int mss_stop(mss_synth *s)
{
    return s == NULL ? MSS_ERR_ARG : post(s, CMD_STOP, 0, 0, 0);
}

int mss_rewind(mss_synth *s)
{
    return s == NULL ? MSS_ERR_ARG : post(s, CMD_REWIND, 0, 0, 0);
}

int mss_set_volume(mss_synth *s, int level)
{
    if (s == NULL) {
        return MSS_ERR_ARG;
    }
    if (level < 0) {
        level = 0;
    } else if (level > 100) {
        level = 100;
    }
    return post(s, CMD_VOLUME, level, 0, 0);
}

long mss_duration_ms(const mss_synth *s)
{
    if (s == NULL || !s->loaded) {
        return -1;
    }
    return (long)(((uint64_t)s->end_frame * 1000u + (uint64_t)s->cfg.rate_hz / 2u) /
                  (uint64_t)s->cfg.rate_hz);
}

long mss_position_ms(const mss_synth *s)
{
    if (s == NULL) {
        return -1;
    }
    return (long)(((uint64_t)atomic_load_explicit(&s->position_frames, memory_order_relaxed) *
                   1000u) / (uint64_t)s->cfg.rate_hz);
}

int mss_finished(const mss_synth *s)
{
    return s != NULL && atomic_load_explicit(&s->finished, memory_order_acquire);
}

void mss_reset_clip(struct mss_synth *s)
{
    s->old_fmt = 0;
    s->nevents = 0;
    s->end_frame = 0;
    s->loaded = 0;
    s->playing = 0;
    s->cursor = 0;
    s->frame = 0;
    s->blk_pos = MSS_BLOCK;
    atomic_store_explicit(&s->position_frames, 0, memory_order_relaxed);
    for (int i = 0; i < s->nvoices; ++i) {
        if (s->voices[i].ch != MSS_TONE_CH) {
            s->voices[i].active = 0;
        }
    }
    drum_reset(s);
    emb_reset(s);
    pcm_reset(s);
    engine_reset_channels(s);
    s->new_pass = 0;
}

uint32_t mss_passes(const mss_synth *s)
{
    return s != NULL ? atomic_load_explicit(&s->passes, memory_order_acquire) : 0;
}

static void rewind_clip(mss_synth *s)
{
    engine_release_all(s);
    pcm_stop(s);
    s->new_pass = 1;
    s->cursor = 0;
    s->frame = 0;
    atomic_store_explicit(&s->position_frames, 0, memory_order_relaxed);
}

static void apply_commands(mss_synth *s)
{
    unsigned tail = atomic_load_explicit(&s->tail, memory_order_relaxed);
    unsigned head = atomic_load_explicit(&s->head, memory_order_acquire);

    for (; tail != head; ++tail) {
        const mss_cmd *c = &s->ring[tail & (RING_N - 1u)];

        switch (c->type) {
        case CMD_START:
            if (s->loaded) {
                if (s->cursor >= s->nevents) {
                    rewind_clip(s); /* the last pass rings out under the new one */
                }
                s->playing = 1;
                s->loops_left = c->a;
            } else {
                atomic_store_explicit(&s->finished, 1, memory_order_release);
            }
            break;
        case CMD_STOP:
            if (s->playing) {
                engine_release_all(s);
            }
            s->playing = 0;
            break;
        case CMD_REWIND:
            rewind_clip(s);
            break;
        case CMD_VOLUME:
            s->volume = c->a;
            s->master_gain = (uint16_t)((c->a * 32767) / 100);
            break;
        case CMD_TONE:
            engine_tone(s, c->a, c->b, c->c);
            break;
        default:
            break;
        }
    }
    atomic_store_explicit(&s->tail, tail, memory_order_release);
}

static void run_sequencer(mss_synth *s)
{
    int wrapped = 0;

    if (s->new_pass) {
        s->new_pass = 0;
        engine_new_pass(s);
    }
    while (s->cursor < s->nevents && s->events[s->cursor].frame <= s->frame) {
        const mss_event *e = &s->events[s->cursor++];

        if (e->type != EV_END) {
            engine_dispatch(s, e);
            continue;
        }
        engine_release_all(s);
        /* a load and a store: this thread is the only writer, and Cortex-M0+ has no atomic add */
        atomic_store_explicit(&s->passes, atomic_load_explicit(&s->passes, memory_order_relaxed) + 1u, memory_order_release);
        if (s->loops_left == -1 || s->loops_left > 1) {
            if (s->loops_left > 1) {
                --s->loops_left;
            }
            s->cursor = 0;
            s->frame -= e->frame; /* keep the remainder so that the loop is seamless */
            engine_new_pass(s); /* every pass starts from the default channel state */
            if (!wrapped) {
                wrapped = 1;
                continue; /* the first events of the new pass belong to this block */
            }
        } else {
            s->playing = 0;
            atomic_store_explicit(&s->finished, 1, memory_order_release);
        }
        break; /* the events of one pass at most, even for an empty clip */
    }
}

int mss_set_profile(mss_synth *s, const mss_profile *p)
{
    if (s == NULL || p == NULL || p->wave == NULL || p->atk_us == NULL || p->dec_us == NULL ||
        p->sl_level == NULL || p->vel_gain == NULL || p->drum_vel_gain == NULL || p->ksl_att == NULL ||
        p->am_gain == NULL || p->ksr_span == 0 || p->pitch_q16 == 0 ||
        p->drum_pcm == NULL || p->drum_key_gain_q10 == NULL || p->drum_clip == 0 || p->drum_idx == NULL || p->drum_rate_hz == NULL ||
        p->pm_shift < 8 || p->pm_shift > 24 || p->fb_shift < 1 || p->fb_shift > 16 || p->pm_scale_q8 < 64 || p->pm_scale_q8 > 1024 ||
        p->old_master > 127 || p->old_drum_ceiling_q15 > 32768 || (p->old_master != 0 && (p->old_drum_headroom_q8 == 0 || p->old_drum_ceiling_q15 == 0))) {
        return MSS_ERR_ARG;
    }
    s->prof = p;
    engine_init(s);
    for (int i = 0; i < MSS_PATCH_PROGRAMS; ++i) {
        engine_default_patch(&s->patches[i], i);
    }
    if (p->gm_bank != NULL) {
        (void)mss_load_voices(s, p->gm_bank, p->gm_bank_size);
    }
    return MSS_OK;
}

MSS_HOT size_t mss_render(mss_synth *s, int16_t *out, size_t frames)
{
    size_t done = 0;
    int nch;

    if (s == NULL || out == NULL) {
        return 0;
    }
    nch = s->cfg.channels;
    apply_commands(s);
    while (done < frames) {
        if (s->blk_pos >= MSS_BLOCK) {
            if (s->playing) {
                run_sequencer(s);
            }
            engine_block(s, s->blk, nch == 2 ? s->blk_r : NULL);
            if (s->playing) {
                s->frame += MSS_BLOCK;
                atomic_store_explicit(&s->position_frames, s->frame, memory_order_relaxed);
            }
            s->blk_pos = 0;
        }
        out[done * (size_t)nch] = s->blk[s->blk_pos];
        if (nch == 2) {
            out[done * 2u + 1u] = s->blk_r[s->blk_pos];
        }
        ++s->blk_pos;
        ++done;
    }
    return frames;
}
