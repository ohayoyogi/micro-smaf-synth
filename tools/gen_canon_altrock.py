#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Writes a J-rock style alternative-rock arrangement of the ground bass and canon figure of Pachelbel's
Canon in D (a work in the public domain). It shares the chord list and the figures with
gen_canon_ringtone.py; the groove, the voicings, the bass lines, the drum patterns and the structure are
written here.

Four-four throughout. Seven passes over the eight-chord ground (four bars each):
  intro       a clean arpeggio, the melody on a lead guitar; the bass and the drums come in at the third bar
  verse       palm-muted eighths on the rhythm guitar, a pumping bass, an eight-beat with a syncopated kick
  build-up    sixteenth-note muting, a bass in sixteenths, a four-on-the-floor kick and a snare roll
  chorus      open ringing chords on two guitars, a bass that moves in eighths with octave jumps and a walk-up
              into the repeat, a kick on the syncopations, open hi-hat and crash
  bridge      clean arpeggio, a held bass, a half-time drum feel
  chorus      again
  last chorus a whole tone higher, a second lead on the eighth-note figure, the ride in place of the hi-hat
Two variants:
  a  fast (about 167 BPM), eighth-note guitars, overdriven lead, picked bass
  b  mid tempo (about 127 BPM), sixteenth-note clean arpeggio, fingered bass with a sixteenth groove, pad

usage: gen_canon_altrock.py [a|b] [OUT.mmf]
"""
import sys

from gen_canon_ringtone import EIGHTHS, GROUND, HALF, QUARTERS, Song
from gen_voice_probe import TICK_MS, chunk, crc16, opda

TAIL_MS = 2000

KICK, SNARE, SIDE, HAT, OHAT, TOM_LO, TOM_MID, TOM_HI, CRASH, RIDE = 36, 38, 37, 42, 46, 41, 45, 50, 49, 51
LEAD, CLEAN, RHY_L, BASS, RHY_R, EXTRA, DRUM = 0, 1, 2, 3, 4, 5, 9

VARIANTS = {
    "a": dict(
        quarter=90, bass_style="eighths", arp=2,
        programs={LEAD: 29, CLEAN: 27, RHY_L: 30, BASS: 34, RHY_R: 29, EXTRA: 27},
        pan={LEAD: 64, CLEAN: 44, RHY_L: 24, BASS: 64, RHY_R: 104, EXTRA: 84},
        volume={LEAD: 96, CLEAN: 84, RHY_L: 80, BASS: 112, RHY_R: 76, EXTRA: 72}),
    "b": dict(
        quarter=118, bass_style="sixteenths", arp=4,
        programs={LEAD: 29, CLEAN: 27, RHY_L: 30, BASS: 33, RHY_R: 29, EXTRA: 89},
        pan={LEAD: 64, CLEAN: 40, RHY_L: 22, BASS: 64, RHY_R: 106, EXTRA: 64},
        volume={LEAD: 96, CLEAN: 88, RHY_L: 80, BASS: 114, RHY_R: 76, EXTRA: 60}),
}

LEVEL = {0: 92, 1: 104, 2: 110, 3: 127, 4: 96, 5: 127, 6: 127}   # the expression of each pass


def quality(i):
    pcs = GROUND[i][1]
    return "maj" if (pcs[1] - pcs[0]) % 12 == 4 else "min"


def chord_tones(i, colour):
    third = 4 if quality(i) == "maj" else 3
    return {"power": [0, 7, 12], "sus2": [0, 7, 14], "add9": [0, 7, 12 + third, 14]}[colour]


class Ctx:
    def __init__(self, v):
        self.v = v
        self.q = v["quarter"]
        self.e = self.q // 2
        self.s = self.q // 4

    def strum(self, song, t, ch, i, colour, vel, dur, shift, lift=12):
        root = GROUND[i][0]
        for j, iv in enumerate(chord_tones(i, colour)):
            song.note(t + j, ch, root + lift + iv + shift, max(1, vel - 3 * j), dur)


def lead(song, c, base, cycle, shift):
    """The melody: sparse in the verse, busier into the choruses."""
    e, q = c.e, c.q
    if cycle in (0, 4):
        for i, n in enumerate(HALF):
            song.note(base + i * 2 * q, LEAD, n + (12 if cycle == 4 else 0) + shift, 92, 2 * q)
    elif cycle == 1:
        for i, n in enumerate(QUARTERS):
            song.note(base + i * q, LEAD, n + shift, 90, q)
    elif cycle == 2:
        for i, n in enumerate(EIGHTHS):
            song.note(base + i * e, LEAD, n + shift, 96 + (i // 8) * 4, e)
    else:   # the choruses: the quarter-note figure, held, with the eighth-note figure on a second guitar in the last
        for i, n in enumerate(QUARTERS):
            song.note(base + i * q, LEAD, n + shift, 112, q)
        if cycle == 6:
            for i, n in enumerate(SECOND_LEAD):
                song.note(base + i * e, EXTRA, n + shift, 84, e)


SECOND_LEAD = [n - 12 for n in EIGHTHS]


def rhythm(song, c, base, cycle, shift):
    e, s, q = c.e, c.s, c.q
    v = c.v
    chorus = cycle in (3, 5, 6)
    for i, (root, _) in enumerate(GROUND):
        at = base + i * 2 * q
        colour = "add9" if quality(i) == "maj" else "sus2"
        if cycle == 0:
            for k in range(4 if v["arp"] == 2 else 8):
                step = e if v["arp"] == 2 else s
                tones = chord_tones(i, colour)
                song.note(at + k * step, CLEAN, root + 24 + tones[k % len(tones)] + shift, 80 if k % 4 == 0 else 66, step)
        elif cycle == 1:
            for k in range(4):   # palm-muted power chords on the eighths
                c.strum(song, at + k * e, RHY_L, i, "power", 100 if k in (0, 2) else 84, e * 55 // 100, shift)
                c.strum(song, at + k * e + 1, RHY_R, i, "power", 94 if k in (0, 2) else 78, e * 55 // 100, shift)
            tones = chord_tones(i, "power")
            for k in range(4):
                song.note(at + k * e, CLEAN, root + 24 + tones[k % len(tones)] + shift, 70, e)
        elif cycle == 2:
            for k in range(8):   # muting in sixteenths, louder in the second half of the pass
                vel = 96 if k % 2 == 0 else 78
                c.strum(song, at + k * s, RHY_L, i, "power", vel + (6 if i >= 4 else 0), s * 6 // 10, shift)
                c.strum(song, at + k * s + 1, RHY_R, i, "power", vel - 6 + (6 if i >= 4 else 0), s * 6 // 10, shift)
        elif cycle == 4:   # the bridge: the clean guitar alone
            tones = chord_tones(i, colour)
            step = e if v["arp"] == 2 else s
            for k in range(2 * q // step):
                song.note(at + k * step, CLEAN, root + 24 + tones[k % len(tones)] + shift, 82 if k % 4 == 0 else 68, step)
        else:   # the choruses: open chords on every eighth, ringing, on two guitars, with sparkle above
            for k in range(4):
                accent = k in (0, 2)
                c.strum(song, at + k * e, RHY_L, i, colour, 116 if k == 0 else 104 if accent else 92, e * 9 // 10, shift)
                c.strum(song, at + k * e + 1, RHY_R, i, colour, 110 if k == 0 else 98 if accent else 86, e * 9 // 10, shift)
            tones = chord_tones(i, colour)
            step = s if v["arp"] == 4 else e
            for k in range(2 * q // step):
                song.note(at + k * step, CLEAN, root + 36 + tones[k % len(tones)] - 12 + shift, 72 if k % 4 == 0 else 58, step)
            if cycle == 6 and v["programs"][EXTRA] == 89:
                song.note(at, EXTRA, root + 24 + shift, 68, 2 * q)


def bass(song, c, base, cycle, shift):
    e, s, q = c.e, c.s, c.q
    sixteenths = c.v["bass_style"] == "sixteenths"
    for i, (root, _) in enumerate(GROUND):
        at = base + i * 2 * q
        r = root + shift
        last = i == 7
        if cycle == 0:
            if i >= 4:   # the bass enters at the third bar
                song.note(at, BASS, r, 108, 2 * q)
        elif cycle == 1:   # pumping: the root, the root, the octave, the root
            pat = [(0, 112), (0, 96), (12, 104), (0, 96)]
            for k, (iv, vel) in enumerate(pat):
                song.note(at + k * e, BASS, r + iv, vel, e)
            if last:
                song.note(at + 3 * e, BASS, r + 5, 108, e)
        elif cycle == 2:   # sixteenths on the root, rising into the chorus
            for k in range(8):
                song.note(at + k * s, BASS, r + (12 if k == 6 and i % 2 else 0), 112 if k % 2 == 0 else 92, s)
            if last:
                song.note(at + 6 * s, BASS, r + 5, 118, s)
                song.note(at + 7 * s, BASS, r + 5 + 1, 120, s)
        elif cycle == 4:   # half notes with a pickup
            song.note(at, BASS, r, 108, q + e)
            song.note(at + q + e, BASS, r + 7, 96, e)
        else:   # choruses
            if sixteenths:
                pat = [(0, 118), (0, 90), (12, 104), (0, 96), (7, 108), (0, 90), (12, 100), (7, 104)]
                for k, (iv, vel) in enumerate(pat):
                    song.note(at + k * s, BASS, r + iv, vel, s)
            else:
                pat = [(0, 120), (0, 100), (7, 108), (12, 112)] if i % 2 == 0 else [(0, 120), (12, 100), (7, 106), (0, 108)]
                for k, (iv, vel) in enumerate(pat):
                    song.note(at + k * e, BASS, r + iv, vel, e)
            if last:   # a walk-up into the repeat
                song.note(at + 2 * e, BASS, r + 4, 114, e)
                song.note(at + 3 * e, BASS, r + 5, 118, e)


def drums(song, c, base, cycle):
    e, s, q = c.e, c.s, c.q
    for b in range(4):   # four bars of eight eighths
        at = base + b * 4 * q
        last_bar = b == 3

        def hit(pos, key, vel, dur=None):
            song.note(at + pos * e, DRUM, key, vel, dur or e)

        if cycle == 0:
            if b >= 2:
                for pos in (0, 4):
                    hit(pos, KICK, 104)
                for pos in range(0, 8, 2):
                    hit(pos, HAT, 80 if pos % 4 == 0 else 64)
                if b == 3:
                    hit(6, SNARE, 100)
                    hit(7, SNARE, 108)
        elif cycle == 1:
            for pos in (0, 4, 7) if b % 2 == 0 else (0, 3, 4):
                hit(pos, KICK, 116)
            for pos in (2, 6):
                hit(pos, SNARE, 116)
            for pos in range(8):
                hit(pos, HAT, 92 if pos % 2 == 0 else 70)
        elif cycle == 2:
            for pos in (0, 2, 4, 6):
                hit(pos, KICK, 112)
            if b >= 2:   # ghost snares on the off-beats of the second half
                for pos in (1, 3, 5, 7):
                    hit(pos, SNARE, 62 + 6 * (b - 2) + 3 * pos)
            for pos in (2, 6):
                hit(pos, SNARE, 118)
            for pos in range(8):
                hit(pos, HAT, 96 if pos % 2 == 0 else 72)
        elif cycle == 4:   # half time: the snare on the third beat
            hit(0, KICK, 112)
            hit(4, SNARE, 118)
            if b % 2 == 1:
                hit(6, KICK, 104)
            for pos in range(0, 8, 2):
                hit(pos, RIDE, 84 if pos % 4 == 0 else 66)
        else:   # choruses
            for pos in ((0, 3, 4, 7) if b % 2 == 0 else (0, 2, 3, 4, 7)):
                hit(pos, KICK, 120)
            for pos in (2, 6):
                hit(pos, SNARE, 120)
            if b % 2 == 0:
                hit(0, CRASH, 116, q * 2)
            for pos in range(8):
                key = RIDE if cycle == 6 else (OHAT if pos == 7 and b % 2 == 1 else HAT)
                hit(pos, key, 98 if pos % 2 == 0 else 74)
        if last_bar and cycle in (1, 3, 4, 5):   # a fill on the last beat
            fill = [(SNARE, 100), (SNARE, 108), (TOM_HI, 112), (TOM_MID, 112)] if cycle != 4 else [(TOM_HI, 90), (TOM_MID, 96), (TOM_LO, 104), (SNARE, 112)]
            for k, (key, vel) in enumerate(fill):
                song.note(at + 6 * e + k * s, DRUM, key, vel, s)
        if last_bar and cycle == 2:   # the snare roll into the chorus
            for k in range(8):
                song.note(at + 4 * e + k * s, DRUM, SNARE, 80 + 5 * k, s)


def main():
    args = sys.argv[1:]
    name = args.pop(0) if args and args[0] in VARIANTS else "a"
    v = VARIANTS[name]
    out = args[0] if args else "examples/canon-altrock-%s.mmf" % name
    c = Ctx(v)
    song = Song()
    for ch, prog in v["programs"].items():
        song.raw(0, bytes([0xB0 | ch, 0, 0]), 0)
        song.raw(0, bytes([0xB0 | ch, 32, 0]), 0)
        song.raw(0, bytes([0xC0 | ch, prog]), 0)
        song.raw(0, bytes([0xB0 | ch, 7, v["volume"][ch]]), 0)
        song.raw(0, bytes([0xB0 | ch, 10, v["pan"][ch]]), 0)
    pass_ticks = 16 * c.q
    for cyc in range(7):
        base = cyc * pass_ticks
        shift = 2 if cyc == 6 else 0
        level = LEVEL[cyc]
        for ch in (LEAD, CLEAN, RHY_L, RHY_R, BASS, EXTRA):
            if cyc == 2:   # the build-up swells bar by bar
                for b in range(4):
                    song.raw(base + b * 4 * c.q, bytes([0xB0 | ch, 11, 84 + 14 * b]), 0)
            else:
                song.raw(base, bytes([0xB0 | ch, 11, level]), 0)
        lead(song, c, base, cyc, shift)
        rhythm(song, c, base, cyc, shift)
        bass(song, c, base, cyc, shift)
        drums(song, c, base, cyc)
    end = 7 * pass_ticks
    song.note(end, LEAD, 78, 104, c.q * 4)
    for k, ch in ((62, RHY_L), (69, RHY_L), (76, RHY_R), (74, CLEAN)):
        song.note(end, ch, k, 108, c.q * 4)
    song.note(end, BASS, 50, 118, c.q * 4)
    song.note(end, DRUM, CRASH, 118, c.q * 4)
    song.note(end, DRUM, KICK, 120, c.q)
    end_tick = end + c.q * 4 + TAIL_MS // TICK_MS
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
