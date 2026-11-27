#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Writes examples/canon-synthpop.mmf: a synth-pop arrangement of the ground bass and canon figure of
Pachelbel's Canon in D (a work in the public domain). It shares the chord list and the three
figures with gen_canon_ringtone.py; the groove, voicing and structure are written here.

Syncopated bass, off-beat chord stabs, a backbeat with 16th-note fills. Five passes over the
eight-chord ground: intro, verse, chorus, breakdown and a final chorus a whole tone higher.

usage: gen_canon_synthpop.py [OUT.mmf]
"""
import sys

from gen_canon_ringtone import EIGHTHS, GROUND, HALF, QUARTERS, Song, nearest_above
from gen_voice_probe import TICK_MS, chunk, crc16, opda

QUARTER = 128  # 512 ms per beat, about 117 BPM
EIGHTH = QUARTER // 2
SIXTEENTH = QUARTER // 4
TAIL_MS = 1600

KICK, SNARE, CLAP, HAT, OHAT, CRASH, TOM = 36, 38, 39, 42, 46, 49, 45
LEAD, PAD, KEYS, BASS, DRUM = 0, 1, 2, 3, 9
PROGRAMS = {LEAD: 81, PAD: 89, KEYS: 4, BASS: 39}
PAN = {LEAD: 64, PAD: 36, KEYS: 92, BASS: 64}
VOLUME = {LEAD: 100, PAD: 84, KEYS: 92, BASS: 100}


def drums(song, base, cycle):
    for b in range(16):
        at = base + b * QUARTER
        bb = b % 4
        if cycle == 3:  # breakdown: kick on the beat only
            song.note(at, DRUM, KICK, 105, EIGHTH)
            song.note(at, DRUM, HAT, 64, EIGHTH)
            continue
        if bb in (0, 2) or (cycle >= 1 and bb == 1):
            song.note(at + (EIGHTH if bb == 1 else 0), DRUM, KICK, 112, EIGHTH)
        if cycle >= 1 and bb in (1, 3):
            song.note(at, DRUM, SNARE, 104, EIGHTH)
            if cycle >= 2:
                song.note(at, DRUM, CLAP, 70, EIGHTH)
        song.note(at, DRUM, HAT, 78, EIGHTH)
        if bb == 3 and cycle >= 1:
            song.note(at + EIGHTH, DRUM, OHAT, 80, EIGHTH)
        else:
            song.note(at + EIGHTH, DRUM, HAT, 54, EIGHTH)
    if cycle in (1, 2, 3):  # a fill into the next pass
        for k in range(4):
            song.note(base + 15 * QUARTER + k * SIXTEENTH, DRUM, SNARE, 70 + 12 * k, SIXTEENTH)
    if cycle >= 2:
        song.note(base, DRUM, CRASH, 100, QUARTER * 2)


def pass_notes(song, base, cycle, shift):
    def fig(ch, notes, dur, vel, off=0):
        for i, k in enumerate(notes):
            song.note(base + i * dur, ch, k + off + shift, vel, dur)

    if cycle == 0:
        fig(LEAD, HALF, QUARTER * 2, 90, 0)
    elif cycle == 1:
        fig(LEAD, QUARTERS, QUARTER, 100)
        fig(PAD, HALF, QUARTER * 2, 80, -12)
    elif cycle == 2 or cycle == 4:
        fig(LEAD, EIGHTHS, EIGHTH, 104)
        fig(PAD, QUARTERS, QUARTER, 84, -12)
    else:
        fig(LEAD, HALF, QUARTER * 2, 96, 12)
        fig(PAD, HALF, QUARTER * 2, 80, -12)

    for i, (root, tri) in enumerate(GROUND):
        at = base + i * QUARTER * 2
        song.note(at, BASS, root + shift, 104, EIGHTH)          # x . x x . . x .
        song.note(at + 2 * EIGHTH, BASS, root + 12 + shift, 92, EIGHTH)
        song.note(at + 3 * EIGHTH, BASS, root + shift, 92, EIGHTH)
        if cycle != 3:
            chord = sorted(nearest_above(pc, 60) + shift for pc in tri)
            for stab in (EIGHTH, 3 * EIGHTH):  # off-beat stabs
                for k in chord:
                    song.note(at + stab, KEYS, k, 78 if stab == EIGHTH else 66, EIGHTH)
        else:  # breakdown: long chords
            for k in sorted(nearest_above(pc, 60) + shift for pc in tri):
                song.note(at, KEYS, k, 70, QUARTER * 2)
    drums(song, base, cycle)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "examples/canon-synthpop.mmf"
    song = Song()
    for ch, prog in PROGRAMS.items():
        song.raw(0, bytes([0xB0 | ch, 0, 0]), 0)
        song.raw(0, bytes([0xB0 | ch, 32, 0]), 0)
        song.raw(0, bytes([0xC0 | ch, prog]), 0)
        song.raw(0, bytes([0xB0 | ch, 7, VOLUME[ch]]), 0)
        song.raw(0, bytes([0xB0 | ch, 10, PAN[ch]]), 0)
    cycle_ticks = 16 * QUARTER
    for c in range(5):
        pass_notes(song, c * cycle_ticks, c, 2 if c == 4 else 0)
    end = 5 * cycle_ticks
    song.note(end, LEAD, 76, 104, QUARTER * 4)
    for k in (64, 68, 71):
        song.note(end, KEYS, k, 84, QUARTER * 4)
        song.note(end, PAD, k - 12, 80, QUARTER * 4)
    song.note(end, BASS, 40, 104, QUARTER * 4)
    song.note(end, DRUM, CRASH, 104, QUARTER * 4)
    song.note(end, DRUM, KICK, 112, QUARTER)
    end_tick = end + QUARTER * 4 + TAIL_MS // TICK_MS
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
