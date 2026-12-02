#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Measures every drum key of a profile as the engine plays it.

usage: measure_drums.py PROFILE.mspf [--velocity 100] [--json OUT.json] [--keys 36,38,...]

Renders one hit of each key 35..81 (a Standard MIDI File, channel 10, 2 s apart) through build/mss2wav of the
library with the profile, and measures the mono 48 kHz output. measure(profile, velocity) returns {key: metrics};
a metric is a number (a time in ms, a level in dB, a frequency in Hz, a count of samples):

  peak, rms03          the peak and the RMS of the first 0.3 s (16-bit units)
  rms_a, rms_b         RMS of 0-50 ms and of 50-300 ms (16-bit units)
  rel_bd_db            rms03 against the bass drum (key 36), dB
  crest_db             peak / rms03, dB
  attack_ms            time to reach 90 % of the peak
  t10, t20, t40        ms from the peak until the 5 ms RMS envelope is 10, 20, 40 dB under the peak (1900: never)
  f_early, f_late      the strongest frequency between 30 and 500 Hz in 10-40 ms and in 120-200 ms (Hz); 0 if none
  glide                f_early / f_late (1.0: steady pitch; above 1: the pitch falls)
  cen_a, cen_b         spectral centroid of 0-50 ms and of 50-300 ms (Hz)
  band_a_<lo>, band_b_<lo>   share of the energy of 0-50 ms / 50-300 ms in the band starting at <lo> Hz, dB re total
                       (bands: 20, 60, 120, 250, 500, 1000, 2000, 4000, 8000, up to 16000)
  hf                   share of the energy above 4 kHz in the first 300 ms (0..1)
  flat                 samples within 0.5 % of the peak in the first 150 ms (a flat top, from saturation)
  flat_run             the longest run of such samples (flat top length)
  noisy                spectral flatness (0..1) of 1-8 kHz in 0-50 ms: 0 = tonal, 1 = noise
  tail_ms              ms until the 5 ms envelope stays under 40 dB below the peak

and, for the transient, the loudness as heard and the ends of the sample:

  ab_db                RMS of 0-10 ms against RMS of 30-100 ms, dB (attack over body; a squashed attack is ~0-2 dB)
  lk_db                K-weighted (ITU-R BS.1770 pre-filter and RLB high-pass) RMS of 0-100 ms, dB re 1 LSB: the
                       loudness of the hit as heard; a sub-bass tail weighs little in it
  hp_db                RMS of 0-100 ms after a 2nd-order 150 Hz high-pass, dB re 1 LSB (the level on a small speaker)
  rel_bd_lk            lk_db against the bass drum (key 36), dB
  f_mid                the strongest frequency between 30 and 500 Hz in 50-200 ms, finely resolved (Hz; the steady pitch
                       of a tom, for the pitch windows; f_early/f_late have bins of 6 / 3 Hz)
  glide_mid            the same fine peak in 10-40 ms over f_mid (1.0: steady; finer than glide, whose 6 Hz bins
                       make a steady 90 Hz tom read 0.94)
  end_db               the RMS of the last 5 ms of the hit (before the engine's 2 ms end ramp) against the peak of the
                       5 ms envelope, dB (a sample cut while it still sounds: above -50 dB)
  l132_db              the 5 ms RMS at 130-135 ms against the peak of the 5 ms envelope, dB: what a same-key retrigger
                       a sixteenth later (132 ms at 114 BPM) cuts with its 2 ms choke
  peak_pre             the peak scaled to the unity drum gain of the profile (drum_gain_q12 4096): compares with the
                       saturation level whatever the drum gain of the profile
"""
import argparse
import json
import os
import struct
import subprocess
import sys
import tempfile
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.environ.get("MSS_DIR", os.path.join(HERE, ".."))
MSS2WAV = os.path.join(LIB, "build", "mss2wav")
SR = 48000
FIRST, LAST = 35, 81
BANDS = [20, 60, 120, 250, 500, 1000, 2000, 4000, 8000, 16000]


def vlq(n):
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(out))


def keys_midi(velocity, keys):
    """One hit per key on channel 10, 2 s apart (960 ticks per second at 480 per quarter and 500000 us)."""
    ev, prev = b"", 0
    for i, k in enumerate(keys):
        at = i * 1920
        ev += vlq(at - prev) + bytes([0x99, k, velocity])
        ev += vlq(960) + bytes([0x89, k, 0])
        prev = at + 960
    ev += vlq(960) + b"\xFF\x2F\x00"
    trk = vlq(0) + b"\xFF\x51\x03" + (500000).to_bytes(3, "big") + ev
    return (b"MThd" + (6).to_bytes(4, "big") + (0).to_bytes(2, "big") + (1).to_bytes(2, "big") +
            (480).to_bytes(2, "big") + b"MTrk" + len(trk).to_bytes(4, "big") + trk)


def render(profile, velocity=100, keys=None):
    """The mono samples of one hit per key; a list of arrays, one per key, 1.9 s each."""
    keys = list(keys or range(FIRST, LAST + 1))
    with tempfile.TemporaryDirectory() as tmp:
        mid, wav = os.path.join(tmp, "k.mid"), os.path.join(tmp, "k.wav")
        with open(mid, "wb") as f:
            f.write(keys_midi(velocity, keys))
        subprocess.check_call([MSS2WAV, "--rate", str(SR), "--profile", profile, mid, wav], stdout=subprocess.DEVNULL)
        with wave.open(wav) as w:
            x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(float)
    return [x[i * 2 * SR:i * 2 * SR + int(1.9 * SR)] for i in range(len(keys))]


def _env(s, ms=5):
    n = SR * ms // 1000
    return np.array([np.sqrt((s[i:i + n] ** 2).mean()) for i in range(0, len(s) - n, n)]) + 1e-9


def _peak_freq(s, a, b):
    seg = s[int(a * SR):int(b * SR)]
    if len(seg) < 64 or not seg.any():
        return 0.0
    n = 1 << int(np.ceil(np.log2(len(seg) * 4)))
    sp = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), n)) ** 2
    f = np.fft.rfftfreq(n, 1 / SR)
    m = (f >= 30) & (f <= 500)
    return float(f[m][np.argmax(sp[m])]) if sp[m].max() > 0 else 0.0


def _spectrum(seg):
    n = max(len(seg), 64)
    sp = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), n)) ** 2
    return sp, np.fft.rfftfreq(n, 1 / SR)


def profile_drum_gain(profile):
    """drum_gain_q12 of a profile (u16 at byte 33974 of the MSPF block; 4096 if the file is not a profile)."""
    with open(profile, "rb") as f:
        b = f.read(33976)
    if len(b) < 33976 or b[:4] != b"MSPF":
        return 4096
    return int.from_bytes(b[33974:33976], "little") or 4096


def k_weight(x):
    """The K-weighting of ITU-R BS.1770 at 48 kHz (the high shelf, then the RLB high-pass)."""
    from scipy.signal import lfilter
    x = lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585], x)
    return lfilter([1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621], x)


def high_pass_150(x):
    from scipy.signal import butter, sosfilt
    return sosfilt(butter(2, 150, "hp", fs=SR, output="sos"), x)


def _fine_peak_freq(s, a, b):
    seg = s[int(a * SR):int(b * SR)]
    if len(seg) < 64 or not seg.any():
        return 0.0
    sp = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), 1 << 18)) ** 2
    f = np.fft.rfftfreq(1 << 18, 1 / SR)
    m = (f >= 30) & (f <= 500)
    return float(f[m][np.argmax(sp[m])]) if sp[m].max() > 0 else 0.0


def _db_rms(x):
    return float(20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-9)) if len(x) else -180.0


def metrics(s, ref_rms03=None, gain_scale=1.0, ref_lk=None):
    d = {}
    peak = float(np.abs(s).max())
    d["peak"] = peak
    d["peak_pre"] = peak / gain_scale
    rms = lambda a, b: float(np.sqrt((s[int(a * SR):int(b * SR)] ** 2).mean()))   # noqa: E731
    d["rms03"], d["rms_a"], d["rms_b"] = rms(0, 0.3), rms(0, 0.05), rms(0.05, 0.3)
    d["crest_db"] = float(20 * np.log10(peak / (d["rms03"] + 1e-9) + 1e-9))
    if ref_rms03:
        d["rel_bd_db"] = float(20 * np.log10((d["rms03"] + 1e-9) / ref_rms03))
    if peak <= 0:
        return d
    env = _env(s)
    ip = int(np.argmax(env))
    d["attack_ms"] = float(np.argmax(np.abs(s[:int(0.3 * SR)]) >= 0.9 * peak) * 1000.0 / SR)
    for db in (10, 20, 40):
        below = np.nonzero(env[ip:] < env[ip] * 10 ** (-db / 20))[0]
        d["t%d" % db] = float(below[0] * 5) if len(below) else 1900.0
    d["tail_ms"] = d["t40"]
    d["f_early"], d["f_late"] = _peak_freq(s, 0.010, 0.040), _peak_freq(s, 0.120, 0.200)
    d["glide"] = float(d["f_early"] / d["f_late"]) if d["f_early"] and d["f_late"] else 0.0
    for tag, (a, b) in (("a", (0, 0.05)), ("b", (0.05, 0.3))):
        sp, f = _spectrum(s[int(a * SR):int(b * SR)])
        tot = sp.sum() + 1e-12
        d["cen_" + tag] = float((sp * f).sum() / tot)
        for lo, hi in zip(BANDS[:-1], BANDS[1:]):
            d["band_%s_%d" % (tag, lo)] = float(10 * np.log10(sp[(f >= lo) & (f < hi)].sum() / tot + 1e-12))
    sp, f = _spectrum(s[:int(0.3 * SR)])
    d["hf"] = float(sp[f > 4000].sum() / (sp.sum() + 1e-12))
    first = np.abs(s[:int(0.15 * SR)])
    flat = first >= 0.995 * peak
    d["flat"] = int(flat.sum())
    run = best = 0
    for v in flat:
        run = run + 1 if v else 0
        best = max(best, run)
    d["flat_run"] = best
    sp, f = _spectrum(s[:int(0.05 * SR)])
    m = (f >= 1000) & (f <= 8000)
    p = sp[m] + 1e-12
    d["noisy"] = float(np.exp(np.log(p).mean()) / p.mean())
    # the transient, the loudness as heard, the ends
    d["ab_db"] = _db_rms(s[:int(0.010 * SR)]) - _db_rms(s[int(0.030 * SR):int(0.100 * SR)])
    d["lk_db"] = _db_rms(k_weight(s)[:int(0.1 * SR)])
    d["hp_db"] = _db_rms(high_pass_150(s)[:int(0.1 * SR)])
    if ref_lk is not None:
        d["rel_bd_lk"] = d["lk_db"] - ref_lk
    d["f_mid"] = _fine_peak_freq(s, 0.050, 0.200)
    fe = _fine_peak_freq(s, 0.010, 0.040)
    d["glide_mid"] = float(fe / d["f_mid"]) if fe and d["f_mid"] else 0.0
    top = 20 * np.log10(env[ip])
    nz = np.nonzero(np.abs(s) > 0)[0]
    last = int(nz[-1]) + 1 - SR * 2 // 1000              # before the engine's 2 ms end ramp
    n5 = SR * 5 // 1000
    d["end_db"] = _db_rms(s[max(0, last - n5):last]) - top if last > n5 else 0.0
    d["l132_db"] = _db_rms(s[int(0.130 * SR):int(0.135 * SR)]) - top
    return d


def _lk(s):
    return _db_rms(k_weight(s)[:int(0.1 * SR)])


def measure(profile, velocity=100, keys=None):
    keys = list(keys or range(FIRST, LAST + 1))
    sig = dict(zip(keys, render(profile, velocity, keys)))
    bd = sig[36] if 36 in sig else render(profile, velocity, [36])[0]
    ref = float(np.sqrt((bd[:int(0.3 * SR)] ** 2).mean()))
    gs = profile_drum_gain(profile) / 4096.0
    return {k: metrics(s, ref, gs, _lk(bd)) for k, s in sig.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("profile")
    ap.add_argument("--velocity", type=int, default=100)
    ap.add_argument("--json")
    ap.add_argument("--keys")
    a = ap.parse_args()
    keys = [int(x) for x in a.keys.split(",")] if a.keys else None
    res = measure(a.profile, a.velocity, keys)
    if a.json:
        with open(a.json, "w") as f:
            json.dump(res, f, indent=1)
    for k, d in res.items():
        print("%2d peak %5.0f rms03 %5.0f rel %+5.1f dB attack %5.1f ms t20 %5.0f ms glide %.2f f %3.0f->%3.0f cen %4.0f/%4.0f Hz hf %.2f flat %3d run %3d" %
              (k, d["peak"], d["rms03"], d.get("rel_bd_db", 0), d.get("attack_ms", 0), d.get("t20", 0), d.get("glide", 0),
               d.get("f_early", 0), d.get("f_late", 0), d.get("cen_a", 0), d.get("cen_b", 0), d.get("hf", 0), d.get("flat", 0),
               d.get("flat_run", 0)))
        print("   ab %+5.1f dB lk %5.1f rel_lk %+5.1f hp %5.1f dB f_mid %5.1f Hz end %6.1f dB l132 %6.1f dB peak_pre %5.0f" %
              (d.get("ab_db", 0), d.get("lk_db", 0), d.get("rel_bd_lk", 0), d.get("hp_db", 0), d.get("f_mid", 0),
               d.get("end_db", 0), d.get("l132_db", 0), d.get("peak_pre", 0)))


if __name__ == "__main__":
    sys.exit(main())
