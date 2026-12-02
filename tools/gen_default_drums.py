#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Writes the drum sample bank that is compiled into the library: 47 keys (35 to 81), synthesised here.

usage: gen_default_drums.py OUTDIR [--rate 48000]

Every sound is built from a few oscillators and filtered noise with an exponential envelope, by the recipes
below (a pitch sweep for a kick or a tom, noise plus a tone for a snare, inharmonic partials plus high noise
for a hat or a cymbal). The numbers are choices of this project. OUTDIR gets mapping.json and samples/NN.wav,
the layout tools/pack_drum_pcm.py reads; all three velocity layers of a key are the same wave, because the
engine scales a hit by its velocity. The low part of a kick, a snare and a tom is rounded by a gentle tanh (soft()), the
noise of the attack is added after it; the peak of every key stays at 0.8 of full scale.
"""
import hashlib
import json
import os
import sys
import wave

import numpy as np
from scipy.signal import butter, sosfilt

RATE = 48000
PEAK = 0.8


def t_axis(sec):
    return np.arange(int(sec * RATE)) / RATE


def noise(sec, seed):
    return np.random.RandomState(seed).uniform(-1, 1, int(sec * RATE))


def band(x, lo, hi, order=4):
    if lo and hi:
        sos = butter(order, [lo, hi], "bp", fs=RATE, output="sos")
    elif lo:
        sos = butter(order, lo, "hp", fs=RATE, output="sos")
    else:
        sos = butter(order, hi, "lp", fs=RATE, output="sos")
    return sosfilt(sos, x)


def decay(t, tc, attack=0.0015):
    e = np.exp(-t / tc)
    if attack > 0:
        e = e * np.minimum(1.0, t / attack)
    return e


def sweep(t, f0, f1, tc):
    """A sine whose frequency falls from f0 to f1 with time constant tc."""
    f = f1 + (f0 - f1) * np.exp(-t / tc)
    return np.sin(2 * np.pi * np.cumsum(f) / RATE)


def partials(t, freqs, tc, amps=None, square=False):
    out = np.zeros_like(t)
    for i, f in enumerate(freqs):
        ph = 2 * np.pi * f * t
        w = np.sign(np.sin(ph)) if square else np.sin(ph)
        out += (amps[i] if amps else 1.0) * w
    return out / len(freqs) * np.exp(-t / tc)


METAL = [1.0, 1.4471, 1.6170, 1.9265, 2.5028, 2.6637]  # an inharmonic set of ratios, from an 8-bit-style hat generator


def soft(x, drive):
    """A smooth saturation: raises the average level of a wave without a flat top."""
    return np.tanh(drive * x) / np.tanh(drive)


def kick(f0, f1, sec, tc, knock=3.0, drive=1.2):
    """A beater knock (a 12 ms burst of 1.8 to 5.5 kHz noise) and a thump that falls from f0 to f1 and rings for tc."""
    t = t_axis(sec)
    body = sweep(t, f0, f1, 0.03) * decay(t, tc)
    body += 1.1 * np.sin(2 * np.pi * 2 * f1 * t) * decay(t, tc * 0.5)
    return soft(body, drive) + knock * band(noise(sec, 1), 1800, 5500) * decay(t, 0.004, 0.0003)


def tom(f, sec, tc, stick=3.5, drive=1.0, seed=2, ring=0.2):
    """A steady pitch f (the sweep is over within 15 ms), a stick burst of 1.5 to 6 kHz noise and a ring of tc."""
    t = t_axis(sec)
    body = sweep(t, f * 1.12, f, 0.01) * decay(t, tc)
    # the membrane: inharmonic modes that ring longer than the fundamental, and a slow fall of the pitch
    for ratio, amp in ((1.5, 0.18), (2.0, 0.12), (2.4, 0.08)):
        body += amp * np.sin(2 * np.pi * ratio * f * t) * decay(t, tc * 1.6)
    body += 0.38 * np.sin(2 * np.pi * f * t) * decay(t, ring)
    return soft(body, drive) + stick * band(noise(sec, seed), 1500, 6000) * decay(t, 0.006, 0.0003)


def snare(f, sec, tone_tc, noise_tc, mix=1.3, lo=1200, hi=9000, drive=1.2):
    """A crack (a burst of broadband noise), a tonal body at f and the wires that hiss out for noise_tc."""
    t = t_axis(sec)
    crack = 3.5 * band(noise(sec, 4), 2500, 10000) * decay(t, 0.003, 0.0003)
    return soft(1.1 * sweep(t, f * 1.2, f, 0.012) * decay(t, tone_tc)
                + mix * band(noise(sec, 3), lo, hi) * decay(t, noise_tc), drive) + crack


def hat(sec, tc, seed=4, base=330):
    t = t_axis(sec)
    metal = partials(t, [base * r * 8 for r in METAL], tc, square=True)
    return (0.6 * band(metal, 5000, 18000) + 0.6 * band(noise(sec, seed), 7000, 20000) * decay(t, tc)) * (1 + 2 * np.exp(-t / 0.004))


def cymbal(sec, tc, base=300, seed=5, bright=1.0):
    t = t_axis(sec)
    metal = partials(t, [base * r * k for r in METAL for k in (5, 7)], tc, square=True)
    return 0.5 * band(metal, 3000, 20000) + 0.5 * bright * band(noise(sec, seed), 5000, 20000) * decay(t, tc, 0.003)


def clap(sec):
    t = t_axis(sec)
    x = np.zeros_like(t)
    for k, at in enumerate((0.0, 0.011, 0.023)):
        n = int(at * RATE)
        burst = band(noise(sec, 10 + k), 900, 7000) * decay(t, 0.012)
        x[n:] += burst[: len(t) - n]
    x += 0.7 * band(noise(sec, 14), 900, 7000) * decay(np.maximum(t - 0.03, 0), 0.09) * (t > 0.03)
    return x


def bell(f1, f2, sec, tc, square=False):
    t = t_axis(sec)
    return partials(t, [f1, f2, f1 * 2.76], tc, amps=[1.0, 0.8, 0.3], square=square)


def drum_head(f, sec, tc, slap=0.3):
    t = t_axis(sec)
    return sweep(t, f * 1.2, f, 0.02) * decay(t, tc) + slap * band(noise(sec, 7), 1500, 5000) * decay(t, 0.008)


def wood(f, sec, tc):
    t = t_axis(sec)
    return partials(t, [f, f * 2.2], tc, amps=[1.0, 0.4]) + 0.2 * band(noise(sec, 8), 2000, 8000) * decay(t, 0.003)


def shaker(sec, tc, lo, hi, seed, rise=0.0):
    t = t_axis(sec)
    e = np.exp(-t / tc) * np.minimum(1.0, t / max(rise, 1e-4)) if rise else decay(t, tc, 0.002)
    return band(noise(sec, seed), lo, hi) * e


def whistle(f, sec, tc):
    t = t_axis(sec)
    return np.sin(2 * np.pi * f * t + 3 * np.sin(2 * np.pi * 6 * t)) * decay(t, tc, 0.01)


def guiro(sec, strokes, seed):
    t = t_axis(sec)
    x = np.zeros_like(t)
    gap = sec / (strokes + 1)
    for k in range(strokes):
        n = int((0.02 + k * gap * 0.9) * RATE)
        c = band(noise(sec, seed + k), 2500, 9000) * decay(t, 0.015)
        if n < len(t):
            x[n:] += c[: len(t) - n]
    return x


def cuica(f, sec):
    t = t_axis(sec)
    return np.sin(2 * np.pi * np.cumsum(f * (1 + 0.6 * t / sec)) / RATE) * decay(t, 0.12)


def vibraslap(sec):
    t = t_axis(sec)
    rattle = band(noise(sec, 9), 2000, 7000) * (0.6 + 0.4 * np.sign(np.sin(2 * np.pi * 70 * t)))
    return rattle * np.exp(-t / 0.4)


KEYS = {
    35: lambda: kick(85, 50, 0.6, 0.11, 0.35),
    36: lambda: kick(100, 55, 0.5, 0.06),
    37: lambda: wood(1200, 0.08, 0.015) + 1.2 * band(noise(0.08, 12), 1500, 6000) * decay(t_axis(0.08), 0.01),
    38: lambda: snare(205, 0.45, 0.035, 0.085, lo=2000),
    39: lambda: clap(0.5),
    40: lambda: snare(230, 0.4, 0.07, 0.1, mix=0.85),
    41: lambda: tom(92.5, 0.7, 0.05, ring=0.17),
    42: lambda: hat(0.14, 0.02),
    43: lambda: tom(108, 0.7, 0.05, seed=3, ring=0.2),
    44: lambda: hat(0.16, 0.028, seed=6),
    45: lambda: tom(123.5, 0.65, 0.05, ring=0.16),
    46: lambda: hat(0.7, 0.22, seed=7),
    47: lambda: tom(147, 0.6, 0.05, ring=0.16),
    48: lambda: tom(185, 0.55, 0.05, ring=0.14),
    49: lambda: cymbal(1.5, 0.55, seed=15),
    50: lambda: tom(220, 0.5, 0.05, ring=0.14),
    51: lambda: cymbal(1.2, 0.4, base=360, seed=16, bright=0.6),
    52: lambda: cymbal(1.3, 0.45, base=250, seed=17, bright=1.2),
    53: lambda: bell(1100, 1530, 0.9, 0.28, square=True) * 0.7 + 0.3 * cymbal(0.9, 0.3, base=420, seed=18),
    54: lambda: shaker(0.45, 0.08, 6000, 15000, 19) + 0.4 * partials(t_axis(0.45), [3800, 5100, 7300], 0.1, square=True),
    55: lambda: cymbal(0.7, 0.25, base=330, seed=20),
    56: lambda: bell(560, 845, 0.5, 0.11, square=True),
    57: lambda: cymbal(1.5, 0.6, base=280, seed=21),
    58: lambda: vibraslap(1.0),
    59: lambda: cymbal(1.3, 0.42, base=340, seed=22, bright=0.7),
    60: lambda: drum_head(420, 0.18, 0.05),
    61: lambda: drum_head(320, 0.2, 0.06),
    62: lambda: drum_head(300, 0.3, 0.09, 0.2),
    63: lambda: drum_head(240, 0.35, 0.1, 0.2),
    64: lambda: drum_head(180, 0.4, 0.12),
    65: lambda: drum_head(520, 0.3, 0.09, 0.4) + 0.3 * bell(780, 1500, 0.3, 0.06),
    66: lambda: drum_head(420, 0.3, 0.09, 0.4) + 0.3 * bell(640, 1280, 0.3, 0.06),
    67: lambda: bell(900, 1350, 0.4, 0.08, square=True),
    68: lambda: bell(650, 980, 0.45, 0.1, square=True),
    69: lambda: shaker(0.15, 0.035, 4500, 14000, 23),
    70: lambda: shaker(0.2, 0.025, 5000, 13000, 24, rise=0.008),
    71: lambda: whistle(2400, 0.25, 0.1),
    72: lambda: whistle(2400, 0.7, 0.35),
    73: lambda: guiro(0.18, 5, 30),
    74: lambda: guiro(0.7, 14, 40),
    75: lambda: partials(t_axis(0.1), [2400, 3300], 0.02, amps=[1.0, 0.4]),
    76: lambda: wood(1200, 0.12, 0.03),
    77: lambda: wood(800, 0.14, 0.04),
    78: lambda: cuica(500, 0.35),
    79: lambda: cuica(300, 0.6),
    80: lambda: bell(1900, 2700, 0.45, 0.05, square=True),
    81: lambda: bell(1900, 2700, 1.4, 0.45),
}

# the RMS of the first 150 ms that each key is brought to (a full scale is 1); the peak stays below PEAK
LEVEL = {42: 0.045, 44: 0.036, 70: 0.032, 54: 0.036, 35: 0.6, 36: 0.6, 37: 0.06, 38: 0.6, 39: 0.045, 40: 0.5, 41: 0.34, 43: 0.31, 45: 0.28, 47: 0.25, 48: 0.22, 50: 0.19, 49: 0.14, 57: 0.14, 51: 0.07, 55: 0.07, 46: 0.14, 53: 0.07}
# the peaks of the toms are set directly: the stick burst decides their peak, and the lower toms are louder by 1 dB a step
PEAKS = {41: 0.80, 43: 0.77, 45: 0.73, 47: 0.67, 48: 0.61, 50: 0.56}
BODY = (35, 36, 38, 40, 41, 43, 45, 47, 48, 50)
WASH = (46, 49, 51, 52, 55, 57, 59)
METALLIC = (42, 44, 46, 49, 51, 52, 53, 55, 57, 59, 80, 81, 69, 70, 54)


def level(key):
    if key in LEVEL:
        return LEVEL[key]
    return 0.065 if key in METALLIC else 0.07


def fade_end(x, ms=20):
    n = int(ms * RATE / 1000)
    x[-n:] *= np.linspace(1, 0, n)
    return x


def write_wav(path, x):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(np.round(np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def main():
    global RATE
    out = sys.argv[1]
    if "--rate" in sys.argv:
        RATE = int(sys.argv[sys.argv.index("--rate") + 1])
    os.makedirs(os.path.join(out, "samples"), exist_ok=True)
    mapping = []
    for key, make in sorted(KEYS.items()):
        x = np.asarray(make(), float)
        head = x[: int(0.15 * RATE)]
        x = x / (np.sqrt((head ** 2).mean()) + 1e-9) * level(key)
        peak = np.abs(x).max()
        if peak > PEAKS.get(key, PEAK) or key in PEAKS:
            x *= PEAKS.get(key, PEAK) / peak
        x = fade_end(x, 60 if len(x) > RATE else 20)
        name = "samples/%02d.wav" % key
        write_wav(os.path.join(out, name), x)
        digest = hashlib.sha256(open(os.path.join(out, name), "rb").read()).hexdigest()
        mapping.append(dict(key=key, layers=[dict(velocity=v, sample=name, sha256=digest) for v in (48, 80, 112)]))
    json.dump(mapping, open(os.path.join(out, "mapping.json"), "w"), indent=1)
    print(len(mapping), "keys")


if __name__ == "__main__":
    main()
