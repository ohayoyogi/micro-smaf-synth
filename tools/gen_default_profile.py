#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Shared FM tables, Nijishizuku drum settings and profile_default.c emitter.

Use gen_builtin.py to regenerate all compiled profile data.
gen_default_profile.py --blob OUT [BANK] [--drums DIR] writes a custom MSPF.

Everything here is a design choice of this project, written down as formulas. Nothing is measured
from another device and nothing is copied from another table.

  waveforms   0..7    sine, half sine, absolute sine, sine pulses of a quarter period, a double-speed half
                      sine, a double-speed absolute half sine, a square wave, a sawtooth (the last two with 24 harmonics)
              8..14   0..6 with a third harmonic of the same shape added
              16..22  0..6 pushed through a soft clip
              24..30  0..6 with the phase bent by a sine
              15, 23, 31 are silent (a way to switch an operator off that the voice format keeps)
  attack      the linear ramp from 0 to full scale takes 3 s at rate index 1 and gets 1.8 times faster
              for each step (0.8 ms at 15)
  decay       the time constant of decay, sustain and release is 8 s at rate index 1 and gets 1.8 times
              shorter for each step (2 ms at 15)
  sustain     3 dB per step of SL; SL 15 is silence
  velocity    (v / 127)^2 for FM and (v / 127)^1.43 for drums
  key scale   1.5, 3 and 6 dB per octave above note 30 for ksl 1, 2 and 3
  LFO         1, 2, 4 and 7 Hz
  AM          a triangle in dB whose peak is 1.5, 3, 6 and 12 dB for AM depth 1..4
  detune      DT 1, 2 and 3 are 2, 4 and 8 cents (DT 5..7 the same below)
  pitch       equal temperament, A4 = 440 Hz
  embedded    voices carried in a SMAF file play at unity gain
  output      unity gain before the limiter
  key rate    one rate step per octave above note 24
  modulation  a modulator at full scale shifts the phase by 8 pi; feedback is (two samples) * 2^fb / 64 of pi
  same key    a note-on for a key that is still sounding restarts the note
"""
import math
import sys

N = 512


HARMONICS = 24   # the square and the saw carry this many harmonics: the table is read without interpolation, so a
                 # wave with more would fold back into the audible range on the high notes


def sigma(k):
    """The Lanczos factor of harmonic k of HARMONICS: it removes most of the Gibbs ripple of a cut-off series."""
    t = math.pi * k / (HARMONICS + 1)
    return math.sin(t) / t


def base(i, x):
    """The i-th basic shape at phase x (radians); -1..1."""
    x = x % (2 * math.pi)
    s = math.sin(x)
    if i == 0:
        return s
    if i == 1:
        return max(0.0, s)
    if i == 2:
        return abs(s)
    if i == 3:
        return abs(s) if (x % math.pi) < math.pi / 2 else 0.0
    if i == 4:
        return math.sin(2 * x) if x < math.pi else 0.0
    if i == 5:
        return abs(math.sin(2 * x)) if x < math.pi else 0.0
    if i == 6:   # square: odd harmonics up to HARMONICS, with the Lanczos factor that tames the ripple
        return 4 / math.pi * sum(sigma(k) * math.sin(k * x) / k for k in range(1, HARMONICS + 1, 2))
    return -2 / math.pi * sum(sigma(k) * math.sin(k * x) / k for k in range(1, HARMONICS + 1))   # saw, rising


def shape(n, x):
    fam, i = divmod(n, 8)
    if i == 7 and fam > 0:
        return None
    if fam == 0:
        return base(i, x)
    if fam == 1:
        return base(i, x) + base(i, 3 * x) / 3
    if fam == 2:
        return math.tanh(2.5 * base(i, x)) / math.tanh(2.5)
    return base(i, x + 0.6 * math.sin(x))


def waves():
    rows = []
    for n in range(32):
        vals = [shape(n, 2 * math.pi * (k + 0.5) / N) for k in range(N)]
        if vals[0] is None:
            rows.append([0] * N)
            continue
        peak = max(abs(v) for v in vals) or 1.0
        rows.append([round(32767 * v / peak) for v in vals])
    return rows


def am_rows():
    return [[min(32768, round(32768 * 10 ** (-peak_db * p / 32 / 20))) for p in range(33)] for peak_db in (0.0, 1.5, 3.0, 6.0, 12.0)]


PM_SCALE = 256   # unity
OLD_MASTER = 0   # 0: the old class is played by the laws of the other classes
OLD_HEADROOM = 1024
OLD_CEILING = 18527
DRUM_GAIN = round(7350 * 62500 / 32767)  # Preserve the original Nijishizuku drum level.
LFO = [round(h * 256) for h in (1, 2, 4, 7)]
DT = [round((2 ** (c / 1200) - 1) * (1 << 20)) for c in (0, 2, 4, 8)]


def tables():
    """The arrays and scalars of the profile, in the order of profile_lib.write_blob."""
    return dict(
        wave=waves(),
        atk_us=[0] + [max(1, round(3000000 / 1.8 ** (r - 1))) for r in range(1, 32)],
        dec_us=[0] + [max(1, round(8000000 / 1.8 ** (r - 1))) for r in range(1, 32)],
        sl_level=[min(32767, round(32768 * 10 ** (-3 * k / 20))) for k in range(15)] + [0],
        vel_gain=[round(32767 * (v / 127) ** 2.0) for v in range(128)],
        drum_vel_gain=[0] + [round(32767 * (v / 127) ** 1.43) for v in range(1, 128)],
        ksl_att=[[min(255, round(d * max(0, n - 30) / 12 / 0.75)) for n in range(128)] for d in (1.5, 3.0, 6.0)],
        am_gain=am_rows(), lfo_hz_q8=LFO, dt_q20=DT, pitch_q16=65536, emb_gain_q14=16384, output_gain_q15=32767,
        drum_gain_q12=DRUM_GAIN, ksr_base=24, ksr_span=12, pm_shift=19, fb_shift=6, held_note=0,
        pm_scale_q8=PM_SCALE, old_drum_headroom_q8=OLD_HEADROOM,
        old_drum_ceiling_q15=OLD_CEILING, old_master=OLD_MASTER)


def emit_array(lines, decl, vals, per_line):
    lines.append(decl + " = {")
    for i in range(0, len(vals), per_line):
        lines.append("    " + ", ".join(str(v) for v in vals[i:i + per_line]) + ",")
    lines.append("};")
    lines.append("")


def emit_profile(params):
    lines = ["/* SPDX-License-Identifier: MIT */",
             "/* Generated by tools/gen_default_profile.py. Do not edit. */",
             '#include "internal.h"', ""]
    lines.append("MSS_DATA const int16_t mss_wave[32][512] = {")
    for row in params["wave"]:
        lines.append("    {")
        for i in range(0, N, 16):
            lines.append("        " + ", ".join(str(v) for v in row[i:i + 16]) + ",")
        lines.append("    },")
    lines.append("};")
    lines.append("")
    emit_array(lines, "MSS_DATA const uint32_t mss_atk_us[32]", params["atk_us"], 8)
    emit_array(lines, "MSS_DATA const uint32_t mss_dec_us[32]", params["dec_us"], 8)
    emit_array(lines, "MSS_DATA const uint16_t mss_sl_level[16]", params["sl_level"], 8)
    emit_array(lines, "MSS_DATA const uint16_t mss_vel_gain[128]", params["vel_gain"], 16)
    emit_array(lines, "MSS_DATA const uint16_t mss_drum_vel_gain[128]", params["drum_vel_gain"], 16)
    lines.append("/* key-scale attenuation in total-level steps (0.75 dB) by ksl 1..3 (rows 0..2) and note */")
    lines.append("MSS_DATA const uint8_t mss_ksl_att[3][128] = {")
    for row in params["ksl_att"]:
        lines.append("    {")
        for i in range(0, 128, 16):
            lines.append("        " + ", ".join(str(v) for v in row[i:i + 16]) + ",")
        lines.append("    },")
    lines.append("};")
    lines.append("/* AM gain in Q15 by LFO triangle position 0..32: a triangle in dB with the peak of the AM depth (row 0: none) */")
    lines.append("MSS_DATA const uint16_t mss_am_gain[5][33] = {")
    for row in params["am_gain"]:
        lines.append("    {")
        for i in range(0, 33, 11):
            lines.append("        " + ", ".join(str(v) for v in row[i:i + 11]) + ",")
        lines.append("    },")
    lines.append("};")
    lines.append("")
    lines.append("/* the scalar tunings of the profile; see tools/gen_default_profile.py */")
    for field in ("lfo_hz_q8", "dt_q20"):
        values = ", ".join(map(str, params[field]))
        lines.append("const uint16_t mss_tune_%s[4] = {%s};" % (field, values))
    for bits, fields in [
        (32, ("pitch_q16",)),
        (16, ("emb_gain_q14", "output_gain_q15", "drum_gain_q12")),
        (8, ("ksr_base", "ksr_span", "pm_shift", "fb_shift", "held_note")),
        (16, ("pm_scale_q8",)),
        (8, ("old_master",)),
        (16, ("old_drum_headroom_q8", "old_drum_ceiling_q15")),
    ]:
        for field in fields:
            lines.append("const uint%d_t mss_tune_%s = %d;" % (bits, field, params[field]))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--blob":
        import profile_lib
        bank = open(sys.argv[3], "rb").read() if len(sys.argv) > 3 and not sys.argv[3].startswith("--") else b""
        extra = {}
        if "--drums" in sys.argv:   # the drum samples of another bank (the .inc files of tools/pack_drum_pcm.py)
            rate, idx, pcm = profile_lib.read_drum_inc(sys.argv[sys.argv.index("--drums") + 1])
            extra = dict(drum_rate_hz=rate, drum_idx=idx, drum_pcm=pcm)
        print(sys.argv[2], profile_lib.write_blob(sys.argv[2], gm_bank=bank, **extra, **tables()), "bytes")
    else:
        raise SystemExit(__doc__)
