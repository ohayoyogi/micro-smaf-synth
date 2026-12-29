#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Writes examples/canon-rock.mmf: a rock arrangement of the ground bass and canon figure of
Pachelbel's Canon in D (a work in the public domain). It shares the chord list and the figures with
gen_canon_ringtone.py.

The sound is a three-piece band: a distorted guitar and a bass strike the root of each chord together on
every eighth note from the first bar (palm-muted in the intro and verses, open and ringing in the choruses; a
power chord is strummed with its notes one tick apart, on two guitars) over an eight-beat drum pattern with a
snare roll at the end of the pass. The lead plays the figure with grace notes and hammer-ons, and the fourth
pass is a guitar solo with bends and trills. Five passes over the eight-chord ground: intro, verse, chorus,
solo and a final chorus a whole tone higher.

usage: gen_canon_rock.py [OUT.mmf]
"""
import sys

from gen_canon_ringtone import GROUND, HALF, QUARTERS, Song
from gen_voice_probe import TICK_MS, chunk, crc16, opda

QUARTER = 120  # 480 ms per beat, 125 BPM
EIGHTH = QUARTER // 2
SIXTEENTH = QUARTER // 4
TAIL_MS = 1800

KICK, SNARE, SIDE, HAT, OHAT, CRASH, RIDE = 36, 38, 37, 42, 46, 49, 51
LEAD, GUITAR, GUITAR2, BASS, DRUM = 0, 1, 2, 3, 9
PROGRAMS = {LEAD: 30, GUITAR: 30, GUITAR2: 29, BASS: 34}
PAN = {LEAD: 64, GUITAR: 36, GUITAR2: 92, BASS: 64}
VOLUME = {LEAD: 96, GUITAR: 100, GUITAR2: 96, BASS: 100}
LOUD = (2, 4)


def drums(song, base, cycle):
    for b in range(16):
        at = base + b * QUARTER
        bb = b % 4
        if cycle in LOUD:
            if bb in (0, 2) or (bb == 1 and b % 8 == 5):
                song.note(at, DRUM, KICK, 118, EIGHTH)
            if bb == 1:
                song.note(at + EIGHTH, DRUM, KICK, 100, EIGHTH)
            if bb in (1, 3):
                song.note(at, DRUM, SNARE, 118, EIGHTH)
            if bb == 3:
                song.note(at + EIGHTH, DRUM, OHAT, 96, EIGHTH)
            else:
                song.note(at, DRUM, RIDE if cycle == 4 else HAT, 92, EIGHTH)
                song.note(at + EIGHTH, DRUM, RIDE if cycle == 4 else HAT, 72, EIGHTH)
            if b % 8 == 0:
                song.note(at, DRUM, CRASH, 112, QUARTER)
        else:
            if bb in (0, 2):
                song.note(at, DRUM, KICK, 106, EIGHTH)
            if bb == 2:
                song.note(at + EIGHTH, DRUM, KICK, 90, EIGHTH)
            if bb in (1, 3):
                song.note(at, DRUM, SNARE, 100, EIGHTH)
            song.note(at, DRUM, HAT, 78, EIGHTH)
            song.note(at + EIGHTH, DRUM, HAT, 58, EIGHTH)
    if cycle in (1, 2, 4):
        for k in range(4):  # a snare roll into the next pass
            song.note(base + 15 * QUARTER + k * SIXTEENTH, DRUM, SNARE, 80 + 10 * k, SIXTEENTH)


D_MAJOR = (0, 2, 4, 5, 7, 9, 11)  # pitch classes of C major; the song is in D, so the key is shifted by two


def scale_step(n, k):
    """n moved by k steps of the D major scale (n is assumed to be in the scale)."""
    step = 1 if k > 0 else -1
    for _ in range(abs(k)):
        n += step
        while (n - 2) % 12 not in D_MAJOR:
            n += step
    return n


def bend(song, t, dur, ch):
    """Raises the pitch by up to a whole tone over dur ticks and lets go a tick after."""
    for j in range(1, 5):
        v = 8192 + j * 2047
        song.raw(t + (dur * (j - 1)) // 8, bytes([0xE0 | ch, v & 0x7F, v >> 7]), 2)
    song.raw(t + dur + 1, bytes([0xE0 | ch, 0, 0x40]), 2)


def play_figure(song, base, shift, off, vel, mode):
    """The canon figure as two eighth notes per beat. mode 1 adds grace notes, hammer-ons and a run into
    the next pass; mode 2 (the solo) also bends and trills."""
    ch = LEAD
    for b, n in enumerate(QUARTERS):
        t = base + b * QUARTER
        n += off + shift
        v = vel
        e, s16 = EIGHTH, SIXTEENTH
        if mode and b == 15:  # a descending run of sixteenths into the next pass
            for j in range(4):
                song.note(t + j * s16, ch, scale_step(n, 3 - j), v - 4 + 3 * j, s16)
        elif mode == 2 and b == 7:  # a trill on the last beat of the first half
            for j in range(4):
                song.note(t + j * s16, ch, scale_step(n, j & 1), v, s16)
        elif mode and b % 4 == 1:  # a grace note from the step below
            song.note(t, ch, scale_step(n, -1), v - 14, s16)
            song.note(t + s16, ch, n, v, s16)
            song.note(t + e, ch, n, v - 6, e)
        elif mode and b % 4 == 2:  # a hammer-on to the step above
            song.note(t, ch, n, v, e)
            song.note(t + e, ch, n, v - 6, s16)
            song.note(t + e + s16, ch, scale_step(n, 1), v - 10, s16)
        elif mode == 2 and b % 4 == 3:  # the second half of the beat is bent
            song.note(t, ch, n, v, e)
            song.note(t + e, ch, n, v - 4, e)
            bend(song, t + e, e, ch)
        else:
            song.note(t, ch, n, v, e)
            song.note(t + e, ch, n, v - 6, e)


def strum(song, t, root, vel, dur, shift):
    """A down-stroke: the three notes of a power chord start one tick apart."""
    for j, iv in enumerate((12, 19, 24)):
        song.note(t + j, GUITAR, root + iv + shift, vel - 4 * j, dur)
        song.note(t + j + 1, GUITAR2, root + iv + shift, vel - 4 * j - 6, dur)


def pass_notes(song, base, cycle, shift):
    loud = cycle in LOUD

    def fig(notes, dur, ch, vel, off=0):
        for i, k in enumerate(notes):
            song.note(base + i * dur, ch, k + off + shift, vel, dur)

    if cycle == 0:
        fig(HALF, QUARTER * 2, LEAD, 92)
    elif cycle == 3:  # the guitar solo
        play_figure(song, base, shift, 0, 108, 2)
    elif cycle == 4:
        play_figure(song, base, shift, 0, 110, 1)
        play_figure(song, base, shift, 12, 100, 0)
    elif cycle == 2:
        play_figure(song, base, shift, 0, 108, 0)
        play_figure(song, base, shift, 12, 96, 0)
    else:
        play_figure(song, base, shift, 0, 98, 1)

    for i, (root, _) in enumerate(GROUND):
        at = base + i * QUARTER * 2
        for e in range(4):  # the guitar and the bass strike together on every eighth
            t = at + e * EIGHTH
            accent = e % 2 == 0
            if loud:  # open, ringing chords
                strum(song, t, root, 112 if accent else 98, EIGHTH, shift)
            else:  # palm-muted: short gates
                strum(song, t, root, 96 if accent else 84, EIGHTH * 6 // 10, shift)
            song.note(t, BASS, root + shift, 110 if accent else 98, EIGHTH)
    drums(song, base, cycle)


def arrangement():
    song = Song()
    for ch, prog in PROGRAMS.items():
        song.raw(0, bytes([0xB0 | ch, 0, 0]), 0)
        song.raw(0, bytes([0xB0 | ch, 32, 0]), 0)
        song.raw(0, bytes([0xC0 | ch, prog]), 0)
    for ch in PROGRAMS:
        song.raw(0, bytes([0xB0 | ch, 7, VOLUME[ch]]), 0)
        song.raw(0, bytes([0xB0 | ch, 10, PAN[ch]]), 0)
    cycle_ticks = 16 * QUARTER
    for c in range(5):
        pass_notes(song, c * cycle_ticks, c, 2 if c == 4 else 0)
    end = 5 * cycle_ticks
    song.note(end, LEAD, 78, 100, QUARTER * 4)
    for k in (62, 69, 74):
        song.note(end, GUITAR, k, 100, QUARTER * 4)
        song.note(end, GUITAR2, k, 96, QUARTER * 4)
    song.note(end, BASS, 50, 104, QUARTER * 4)
    song.note(end, DRUM, CRASH, 110, QUARTER * 4)
    song.note(end, DRUM, KICK, 118, QUARTER)
    end_tick = end + QUARTER * 4 + TAIL_MS // TICK_MS
    return song, end_tick


def smaf(song, end_tick):
    seq = song.build(end_tick)
    status = bytes([0x40] * 9 + [0x00] + [0x40] * 6)
    mtr = bytes([2, 0, 2, 2]) + status + chunk(b"Mtsq", seq)
    body = (chunk(b"CNTI", bytes([0x00, 0x34, 0x01, 0xFD, 0x00])) + chunk(b"OPDA", opda(end_tick * TICK_MS)) +
            chunk(b"MTR\x06", mtr))
    data = b"MMMD" + (len(body) + 2).to_bytes(4, "big") + body
    data += crc16(data[:]).to_bytes(2, "big")
    return data


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "examples/canon-rock.mmf"
    song, end_tick = arrangement()
    data = smaf(song, end_tick)
    with open(out, "wb") as f:
        f.write(data)
    print(f"{out}: {len(data)} bytes, {end_tick * TICK_MS / 1000:.1f} s")


if __name__ == "__main__":
    main()
