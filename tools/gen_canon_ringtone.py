#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Writes examples/canon-ringtone.mmf: an original ringtone-style arrangement of the ground bass and
the three-part canon figure of Pachelbel's Canon in D (a work in the public domain).

Everything is generated here from a chord list and a few figures, so the file has no other source.
Five passes over the eight-chord ground; the last one is a whole tone higher.

usage: gen_canon_ringtone.py [OUT.mmf]
"""
import sys

from gen_voice_probe import TICK_MS, chunk, crc16, opda, vlq

QUARTER = 136  # ticks of 4 ms: 544 ms per beat, about 110 BPM
EIGHTH = QUARTER // 2
TAIL_MS = 1600

# the ground: (bass note, triad as pitch classes) for every two beats
GROUND = [
    (50, (2, 6, 9)),   # D
    (45, (9, 1, 4)),   # A
    (47, (11, 2, 6)),  # Bm
    (42, (6, 9, 1)),   # F#m
    (43, (7, 11, 2)),  # G
    (38, (2, 6, 9)),   # D
    (43, (7, 11, 2)),  # G
    (45, (9, 1, 4)),   # A
]

# the three figures of the canon, in D
HALF = [78, 76, 74, 73, 71, 69, 71, 73]
QUARTERS = [74, 78, 81, 79, 78, 74, 78, 76, 74, 71, 74, 69, 67, 71, 69, 67]


def nearest_above(pc, low):
    n = low + ((pc - low) % 12)
    return n


def eighths():
    out = []
    for _, tri in GROUND:
        r, t, f = (nearest_above(pc, 66) for pc in tri)
        r, t, f = sorted((r, t, f))
        out += [t, f, r + 12, f]
    return out


def arp():
    out = []
    for _, tri in GROUND:
        r, t, f = sorted(nearest_above(pc, 57) for pc in tri)
        out += [r, t, f, t]
    return out


EIGHTHS = eighths()
ARP = arp()

# drum keys
KICK, SNARE, HAT, OHAT, CRASH, TOM = 36, 38, 42, 46, 49, 45

LEAD, COUNTER, HARM, BASS, DRUM = 0, 1, 2, 3, 9
PROGRAMS = {LEAD: 79, COUNTER: 73, HARM: 10, BASS: 38}   # the lead starts as an ocarina and turns into the square lead with the first pass over the ground
LEAD_AFTER_INTRO = 80
PAN = {LEAD: 64, COUNTER: 36, HARM: 92, BASS: 64}
VOLUME = {LEAD: 100, COUNTER: 90, HARM: 66, BASS: 100}


class Song:
    def __init__(self):
        self.ev = []  # (tick, order, bytes)

    def raw(self, tick, data, order=0):
        self.ev.append((tick, order, data))

    def note(self, tick, ch, key, vel, dur):
        gate = max(1, int(dur * 0.92))
        self.raw(tick, bytes([0x90 | ch, key, vel]) + vlq(gate), 1)

    def build(self, end_tick):
        seq = b""
        t = 0
        for tick, _, data in sorted(self.ev, key=lambda e: (e[0], e[1])):
            seq += vlq(tick - t) + data
            t = tick
        seq += vlq(end_tick - t) + bytes([0xFF, 0x2F, 0x00])
        return seq


def pass_notes(song, base, cycle, shift):
    """One pass over the ground starting at tick `base`; cycle is 0..4."""
    def lead_fig(fig, dur):
        for i, k in enumerate(fig):
            song.note(base + i * dur, LEAD, k + shift, 100, dur)

    def counter_fig(fig, dur, off):
        for i, k in enumerate(fig):
            song.note(base + i * dur, COUNTER, k + off + shift, 84, dur)

    if cycle == 0:
        lead_fig(HALF, QUARTER * 2)
    elif cycle == 1:
        lead_fig(QUARTERS, QUARTER)
        counter_fig(HALF, QUARTER * 2, -12)
    elif cycle == 2:
        lead_fig(EIGHTHS, EIGHTH)
        counter_fig(QUARTERS, QUARTER, -12)
    elif cycle == 3:
        lead_fig(QUARTERS, QUARTER)
        counter_fig(EIGHTHS, EIGHTH, -12)
    else:
        lead_fig(EIGHTHS, EIGHTH)
        counter_fig(HALF, QUARTER * 2, 0)

    for i, k in enumerate(ARP):
        song.note(base + i * EIGHTH, HARM, k + shift, 60, EIGHTH)
    for i, (root, _) in enumerate(GROUND):
        at = base + i * QUARTER * 2
        song.note(at, BASS, root + shift, 100, QUARTER)
        song.note(at + QUARTER, BASS, root + 12 + shift, 90, QUARTER)

    beats = 16
    for b in range(beats):
        at = base + b * QUARTER
        if cycle >= 1 and b % 2 == 0:
            song.note(at, DRUM, KICK, 110, EIGHTH)
        if cycle >= 2 and b % 2 == 1:
            song.note(at, DRUM, SNARE, 100, EIGHTH)
        if cycle >= 1:
            song.note(at, DRUM, HAT, 70, EIGHTH)
            if cycle >= 2:
                song.note(at + EIGHTH, DRUM, HAT, 52, EIGHTH)
    if cycle >= 3:
        for k in range(4):  # a fill on the last beat of the pass
            song.note(base + 15 * QUARTER + k * QUARTER // 4, DRUM, TOM, 80 + 8 * k, QUARTER // 4)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "examples/canon-ringtone.mmf"
    song = Song()
    for ch, prog in PROGRAMS.items():
        song.raw(0, bytes([0xB0 | ch, 0, 0]), 0)
        song.raw(0, bytes([0xB0 | ch, 32, 0]), 0)
        song.raw(0, bytes([0xC0 | ch, prog]), 0)
    for ch in (LEAD, COUNTER, HARM, BASS):
        song.raw(0, bytes([0xB0 | ch, 7, VOLUME[ch]]), 0)
        song.raw(0, bytes([0xB0 | ch, 10, PAN[ch]]), 0)
    cycle_ticks = 16 * QUARTER
    for c in range(5):
        if c == 1:
            song.raw(c * cycle_ticks, bytes([0xC0 | LEAD, LEAD_AFTER_INTRO]), 0)
        pass_notes(song, c * cycle_ticks, c, 2 if c == 4 else 0)
    end = 5 * cycle_ticks
    song.note(end, LEAD, 76 + 12 - 12, 100, QUARTER * 4)
    for k in (64, 68, 71):
        song.note(end, HARM, k, 78, QUARTER * 4)
    song.note(end, COUNTER, 64, 84, QUARTER * 4)
    song.note(end, BASS, 52, 100, QUARTER * 4)
    song.note(end, DRUM, CRASH, 100, QUARTER * 4)
    song.note(end, DRUM, KICK, 110, QUARTER)
    end_tick = end + QUARTER * 4 + TAIL_MS // TICK_MS
    seq = song.build(end_tick)
    status = bytes([0x40] * 9 + [0x00] + [0x40] * 6)
    mtr = bytes([2, 0, 2, 2]) + status + chunk(b"Mtsq", seq)
    body = (chunk(b"CNTI", bytes([0x00, 0x34, 0x01, 0xFD, 0x00])) + chunk(b"OPDA", opda(end_tick * TICK_MS)) +
            chunk(b"MTR\x06", mtr))
    data = b"MMMD" + (len(body) + 2).to_bytes(4, "big") + body
    data += crc16(data[:]).to_bytes(2, "big")
    with open(out, "wb") as f:
        f.write(data)
    print(f"{out}: {len(data)} bytes, {end_tick * TICK_MS / 1000:.1f} s")


if __name__ == "__main__":
    main()
