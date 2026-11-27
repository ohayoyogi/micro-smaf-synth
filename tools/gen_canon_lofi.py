#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Writes examples/canon-lofi.mmf: a slow, relaxed arrangement of the ground bass and canon figure of
Pachelbel's Canon in D (a work in the public domain). It shares the chord list and the figures with
gen_canon_ringtone.py.

The lo-fi feel comes from the score only: about 72 BPM, swung eighths, small deterministic timing and
velocity jitter, rolled seventh chords on an electric piano, soft rim-shot and hat patterns, and a slow
pitch-bend wobble on two channels (a tape that does not run quite steady). Five passes over the
eight-chord ground; the last one is a whole tone higher.

usage: gen_canon_lofi.py [OUT.mmf]
"""
import math
import random
import sys

from gen_canon_ringtone import EIGHTHS, GROUND, HALF, QUARTERS, Song, nearest_above
from gen_voice_probe import TICK_MS, chunk, crc16, opda, vlq

QUARTER = 208  # 832 ms per beat, about 72 BPM
EIGHTH = QUARTER // 2
SWING = 0.22  # delay of the off-beat eighths, as a fraction of an eighth
TAIL_MS = 2400

KICK, RIM, HAT, OHAT, SHAKER = 36, 37, 42, 46, 70
LEAD, PAD, KEYS, BASS, DRUM = 0, 1, 2, 3, 9
PROGRAMS = {LEAD: 11, PAD: 89, KEYS: 4, BASS: 33}
PAN = {LEAD: 70, PAD: 40, KEYS: 88, BASS: 64}
VOLUME = {LEAD: 108, PAD: 84, KEYS: 108, BASS: 112}
WOBBLE = {KEYS: (7.3, 14, 0.0), LEAD: (5.1, 10, 1.7)}  # period in s, depth in cents, phase

SCALE = {2, 4, 6, 7, 9, 11, 1}
rng = random.Random(1)


def seventh(tri):
    f = tri[2]
    return next((f + d) % 12 for d in (3, 4) if (f + d) % 12 in SCALE)


def put(song, at, ch, key, vel, dur, gate=0.9, loose=3):
    """A note on the swung, slightly loose grid."""
    if (at // EIGHTH) % 2 == 1 and at % EIGHTH == 0:
        at += int(EIGHTH * SWING)
    at = max(0, at + rng.randint(-loose, loose))
    vel = max(1, min(127, vel + rng.randint(-6, 6)))
    song.raw(at, bytes([0x90 | ch, key, vel]) + vlq(max(1, int(dur * gate))), 1)


def drums(song, base, cycle):
    if cycle == 0 or cycle == 4:
        for b in range(16):
            if b % 2 == 0:
                put(song, base + b * QUARTER, DRUM, SHAKER, 40, EIGHTH, 1.0)
        return
    for b in range(16):
        at = base + b * QUARTER
        bb = b % 4
        if bb == 0 or (bb == 2 and cycle >= 2):
            put(song, at, DRUM, KICK, 84, EIGHTH, 1.0)
        if bb == 3 and cycle >= 2:
            put(song, at + EIGHTH, DRUM, KICK, 60, EIGHTH, 1.0)
        if bb in (1, 3):
            put(song, at, DRUM, RIM, 70, EIGHTH, 1.0)
        put(song, at, DRUM, HAT, 50, EIGHTH, 1.0)
        put(song, at + EIGHTH, DRUM, HAT, 32 if bb != 3 else 40, EIGHTH, 1.0)
        if cycle >= 3 and bb == 1:
            put(song, at + EIGHTH, DRUM, SHAKER, 36, EIGHTH, 1.0)
    if cycle == 3:
        put(song, base + 15 * QUARTER + EIGHTH, DRUM, OHAT, 46, EIGHTH, 1.0)


def pass_notes(song, base, cycle, shift):
    def fig(ch, notes, dur, vel, off=0, gate=0.85):
        for i, k in enumerate(notes):
            put(song, base + i * dur, ch, k + off + shift, vel, dur, gate)

    if cycle == 0:
        pass
    elif cycle == 1:
        fig(LEAD, HALF, QUARTER * 2, 74, 0, 0.9)
    elif cycle == 2:
        fig(LEAD, QUARTERS, QUARTER, 78)
    elif cycle == 3:
        fig(LEAD, EIGHTHS, EIGHTH, 76, 0, 0.8)
    else:
        fig(LEAD, HALF, QUARTER * 2, 62, 12, 0.95)

    for i, (root, tri) in enumerate(GROUND):
        at = base + i * QUARTER * 2
        seven = seventh(tri)
        chord = sorted([nearest_above(tri[0], 55), nearest_above(tri[1], 55),
                        nearest_above(tri[2], 55), nearest_above(seven, 55)])
        for n, k in enumerate(chord):  # rolled chord, then a soft re-hit
            put(song, at + n * 7, KEYS, k + shift, 66 - n * 2, QUARTER + QUARTER // 2, 1.0, 1)
            put(song, at + QUARTER + EIGHTH + n * 5, KEYS, k + shift, 44, EIGHTH, 1.0, 1)
        if cycle in (0, 4):
            for k in chord[:3]:
                put(song, at, PAD, k - 12 + shift, 52, QUARTER * 2, 1.0, 0)
        elif cycle >= 2:
            put(song, at, PAD, chord[1] - 12 + shift, 44, QUARTER * 2, 1.0, 0)
        if cycle in (1, 2, 3):
            put(song, at, BASS, root + shift, 78, QUARTER + EIGHTH, 0.9, 2)
            put(song, at + QUARTER + EIGHTH, BASS, root + 7 + shift, 58, EIGHTH, 0.9, 2)
            if cycle >= 2:
                put(song, at + 2 * QUARTER - EIGHTH, BASS, root + 12 + shift, 50, EIGHTH // 2, 0.9, 2)
    drums(song, base, cycle)


def wobble(song, end_tick):
    step = 62  # about 250 ms
    for ch, (period, cents, phase) in WOBBLE.items():
        for t in range(0, end_tick, step):
            x = math.sin(2 * math.pi * (t * TICK_MS / 1000 / period) + phase)
            x += 0.4 * math.sin(2 * math.pi * (t * TICK_MS / 1000 / (period * 0.37)) + 2 * phase)
            v = 8192 + int(x * cents / 200 * 8192)
            song.raw(t, bytes([0xE0 | ch, v & 127, v >> 7]), 0)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "examples/canon-lofi.mmf"
    song = Song()
    for ch, prog in PROGRAMS.items():
        song.raw(0, bytes([0xB0 | ch, 0, 0]), 0)
        song.raw(0, bytes([0xB0 | ch, 32, 0]), 0)
        song.raw(0, bytes([0xC0 | ch, prog]), 0)
        song.raw(0, bytes([0xB0 | ch, 7, VOLUME[ch]]), 0)
        song.raw(0, bytes([0xB0 | ch, 10, PAN[ch]]), 0)
    song.raw(0, bytes([0xB9, 7, 100]), 0)
    cycle_ticks = 16 * QUARTER
    for c in range(5):
        pass_notes(song, c * cycle_ticks, c, 2 if c == 4 else 0)
    end = 5 * cycle_ticks
    for k in (64, 68, 71, 75):
        put(song, end, KEYS, k, 60, QUARTER * 4, 1.0, 0)
    put(song, end, LEAD, 76, 58, QUARTER * 4, 1.0, 0)
    put(song, end, BASS, 40, 66, QUARTER * 3, 0.9, 0)
    end_tick = end + QUARTER * 4 + TAIL_MS // TICK_MS
    wobble(song, end + QUARTER * 4)
    seq = song.build(end_tick)
    status = bytes([0x40] * 9 + [0x00] + [0x40] * 6)
    mtr = bytes([2, 0, 2, 2]) + status + chunk(b"Mtsq", seq)
    body = (chunk(b"CNTI", bytes([0x00, 0x34, 0x01, 0xFD, 0x00])) + chunk(b"OPDA", opda(end_tick * TICK_MS)) +
            chunk(b"MTR\x06", mtr))
    data = b"MMMD" + (len(body) + 2).to_bytes(4, "big") + body
    data += crc16(data).to_bytes(2, "big")
    with open(out, "wb") as f:
        f.write(data)
    print(f"{out}: {len(data)} bytes, {end_tick * TICK_MS / 1000:.1f} s")


if __name__ == "__main__":
    main()
