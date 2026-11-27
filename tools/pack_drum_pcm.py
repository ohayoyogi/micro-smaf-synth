#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Packs a drum sample bank into 4-bit ADPCM tables for src/drum.c.

usage: pack_drum_pcm.py BANK_DIR [--out-dir src] [--report report.csv] [--rate HZ] [--tail-db DB] [--merge-layers]
                        [--low-rate HZ] [--low-above HZ --low-db DB]

BANK_DIR holds mapping.json and the WAVs it names (mono 16-bit; any rate is resampled to --rate).
Each key has three timbre layers; the engine picks one by velocity (below 64, below 96, otherwise).
--rate sets the sampling rate of the packed waves. --tail-db cuts each wave where its 20 ms RMS envelope last exceeds
that many dB below its peak (the last 20 ms fade out). --merge-layers stores one wave (the middle layer) for a key whose
layers differ by at most 2 dB in level and 3.5 dB in band shape, and points the three layers at it. --low-rate stores a
key at that rate when its energy above --low-above Hz is more than --low-db dB below its total.
Writes drum_pcm_data.inc (the ADPCM bytes), drum_pcm_idx.inc ({ byte offset, nibble count } per key and layer,
for keys 35..81; a key without a layer has a nibble count of 0) and drum_pcm_rate.inc (the rate of each key).
Reports the SNR of each layer after decoding.
The ADPCM is the scheme of src/pcm.c (step table 230 230 230 230 307 409 512 614 over 256, step range 127..24576,
low nibble first).
"""
import argparse
import hashlib
import json
import os
import wave

import numpy as np
from scipy.signal import resample_poly

RATE = 32000  # default; see --rate
EDGES = [0, 150, 300, 600, 1200, 2400, 4800, 9600, 24000]
FIRST_KEY = 35
NKEYS = 47
ADJ = [230, 230, 230, 230, 307, 409, 512, 614]
LAYER_VELOCITY = (48, 80, 112)


def load_wav(path):
    w = wave.open(path)
    assert w.getnchannels() == 1 and w.getsampwidth() == 2, path
    x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float)
    return x, w.getframerate()


def to_rate(x, src, rate=RATE):
    if src == rate:
        return x
    g = np.gcd(src, rate)
    return resample_poly(x, rate // g, src // g)


def truncate(x, rate, db):
    n = int(0.02 * rate)
    env = np.sqrt(np.convolve(x ** 2, np.ones(n) / n, "same"))
    last = np.where(env > env.max() * 10 ** (db / 20))[0][-1] + 1
    y = x[:min(len(x), last + n)].copy()
    y[-n:] *= 0.5 * (1 + np.cos(np.pi * np.arange(n) / n))
    return y


def band_levels(x, rate):
    X = np.abs(np.fft.rfft(x, 1 << 17)) ** 2
    f = np.fft.rfftfreq(1 << 17, 1 / rate)
    return np.array([10 * np.log10(X[(f >= a) & (f < b)].sum() + 1e-9) for a, b in zip(EDGES[:-1], EDGES[1:])])


def layers_alike(waves, rate):
    """Level and band-shape differences of the first and last layer against the middle one."""
    ref = waves[1]
    bref = band_levels(ref, rate)
    keep = bref > bref.max() - 50
    for x in (waves[0], waves[2]):
        lev = 10 * np.log10(np.mean(x ** 2) / np.mean(ref ** 2))
        shape = np.abs(band_levels(x, rate) - bref - lev)[keep].mean()
        if abs(lev) > 2.0 or shape > 3.5:
            return False
    return True


def encode(x):
    """Greedy nearest-nibble encoder; returns the nibbles and the decoded samples."""
    pred, step = 0, 127
    nibs = np.zeros(len(x), np.uint8)
    dec = np.zeros(len(x))
    for i, s in enumerate(x):
        best = None
        for nib in range(16):
            mag = nib & 7
            d = ((2 * mag + 1) * step) >> 3
            p = pred - d if nib & 8 else pred + d
            p = max(-32768, min(32767, p))
            e = abs(p - s)
            if best is None or e < best[0]:
                best = (e, nib, p, mag)
        _, nib, pred, mag = best
        step = max(127, min(24576, (step * ADJ[mag]) >> 8))
        nibs[i] = nib
        dec[i] = pred
    return nibs, dec


def pack(nibs):
    if len(nibs) % 2:
        nibs = np.append(nibs, 0)
    return bytes((nibs[0::2] | (nibs[1::2] << 4)).astype(np.uint8))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bank")
    ap.add_argument("--out-dir", default="src")
    ap.add_argument("--report")
    ap.add_argument("--rate", type=int, default=RATE)
    ap.add_argument("--tail-db", type=float)
    ap.add_argument("--merge-layers", action="store_true")
    ap.add_argument("--low-rate", type=int)
    ap.add_argument("--low-above", type=float, default=5000)
    ap.add_argument("--low-db", type=float, default=45)
    a = ap.parse_args()
    mapping = json.load(open(os.path.join(a.bank, "mapping.json")))
    data = bytearray()
    idx = {}
    krate = {}
    rows = ["key,velocity,rate,samples,bytes,snr_db"]
    for row in sorted(mapping, key=lambda r: r["key"]):
        key = row["key"]
        if not FIRST_KEY <= key < FIRST_KEY + NKEYS:
            continue
        src = []
        for vel in LAYER_VELOCITY:
            layer = next(l for l in row["layers"] if l["velocity"] == vel)
            path = os.path.join(a.bank, layer["sample"])
            assert hashlib.sha256(open(path, "rb").read()).hexdigest() == layer["sha256"], path
            src.append(load_wav(path))
        rate = a.rate
        if a.low_rate:
            x = to_rate(src[1][0], src[1][1], a.rate)
            f = np.fft.rfftfreq(1 << 17, 1 / a.rate)
            X = np.abs(np.fft.rfft(x, 1 << 17)) ** 2
            if 10 * np.log10(X[f > a.low_above].sum() / X.sum() + 1e-12) < -a.low_db:
                rate = a.low_rate
        waves = []
        for x, sr in src:
            x = np.clip(np.round(to_rate(x, sr, rate)), -32768, 32767)
            if a.tail_db is not None:
                x = np.round(truncate(x, rate, a.tail_db))
            waves.append(x)
        merged = a.merge_layers and layers_alike(waves, rate)
        krate[key] = rate
        for li, x in enumerate(waves):
            if merged and li != 1:
                idx[(key, li)] = None
                continue
            nibs, dec = encode(x)
            snr = 10 * np.log10(np.sum(x ** 2) / max(1e-9, np.sum((x - dec) ** 2)))
            blob = pack(nibs)
            idx[(key, li)] = (len(data), len(nibs))
            data += blob
            rows.append("%d,%d,%d,%d,%d,%.1f" % (key, LAYER_VELOCITY[li], rate, len(nibs), len(blob), snr))
            print("key %2d v%-3d %5d Hz %6d samples  SNR %.1f dB" % (key, LAYER_VELOCITY[li], rate, len(nibs), snr))
        if merged:
            for li in (0, 2):
                idx[(key, li)] = idx[(key, 1)]
    digest = hashlib.sha256(json.dumps(mapping, sort_keys=True).encode()).hexdigest()
    with open(os.path.join(a.out_dir, "drum_pcm_data.inc"), "w") as f:
        f.write("/* SPDX-License-Identifier: MIT */\n/* Generated by tools/pack_drum_pcm.py. Do not edit. */\n")
        f.write("/* bank mapping.json SHA-256 %s; %d bytes */\n" % (digest, len(data)))
        for i in range(0, len(data), 16):
            f.write("    " + ", ".join("0x%02X" % b for b in data[i:i + 16]) + ",\n")
    with open(os.path.join(a.out_dir, "drum_pcm_idx.inc"), "w") as f:
        f.write("/* SPDX-License-Identifier: MIT */\n/* Generated by tools/pack_drum_pcm.py. Do not edit. */\n")
        f.write("/* { byte offset, nibbles } for the layers of velocity below 64, below 96 and above */\n")
        for k in range(FIRST_KEY, FIRST_KEY + NKEYS):
            cells = ", ".join("{ %d, %d }" % idx.get((k, li), (0, 0)) for li in range(3))
            f.write("    { %s }, /* %d */\n" % (cells, k))
    with open(os.path.join(a.out_dir, "drum_pcm_rate.inc"), "w") as f:
        f.write("/* SPDX-License-Identifier: MIT */\n/* Generated by tools/pack_drum_pcm.py. Do not edit. */\n")
        for k in range(FIRST_KEY, FIRST_KEY + NKEYS):
            f.write("    %d, /* %d */\n" % (krate.get(k, a.rate), k))
    if a.report:
        open(a.report, "w").write("\n".join(rows) + "\n")
    print("total %d bytes (%.1f KiB)" % (len(data), len(data) / 1024))


if __name__ == "__main__":
    main()
