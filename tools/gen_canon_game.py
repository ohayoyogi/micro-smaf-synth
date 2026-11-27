#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Writes examples/canon-game.mmf: a video-game style arrangement (an RPG town or ending theme) of the
ground bass and canon figure of Pachelbel's Canon in D (a work in the public domain). It shares the
chord list and the three figures with gen_canon_ringtone.py; the 16th-note run, the FM voices, the
voicing, the drums and the structure are written here.

The file is meant to show what the engine does with a Mobile Standard score:
- eleven 2- and 4-operator FM voices of our own design, embedded as Exclusive messages in the setup
  chunk (Bank Select MSB 124): pulse leads, an FM bell, a tremolo electric piano, an FM bass, a
  triangle bass, a tremolo pad, a chip arpeggio, a saw brass, an ocarina and a riser, next to three
  built-in GM voices (strings, vibraphone, French horn);
- all 16 channels (drums on channel 10), with up to 16 FM voices sounding at the peaks;
- pan placement and movement, channel volume and expression swells, the AM tremolo of the voices,
  pitch bend with set ranges (scoops, vibrato, a bass dive and a riser), the sustain pedal, velocity
  phrasing and a wide set of drum keys.

Eight passes over the eight-chord ground and a two-bar ending: a music-box intro, square-wave leads,
a ping-pong echo, a quiet ocarina interlude, and two closing passes a whole tone higher in which the
four figures sound together. The ending resolves on the tonic and leaves a short gap, so a player
that repeats the whole clip goes back to the intro in time.

Carrier release and sustain rates stay at 10 or below: at faster rates the engine's envelope can
stop a few steps above its cut-off and keep the voice allocated.

usage: gen_canon_game.py [--no-voices] [OUT.mmf]  (--no-voices leaves out the voice definitions)
"""
import math
import sys

from gen_canon_ringtone import ARP, EIGHTHS, GROUND, HALF, QUARTERS, Song, nearest_above
from gen_voice_probe import TICK_MS, chunk, crc16, exclusive, op, opda, vlq, voice_bytes

QUARTER = 132  # 528 ms per beat, about 114 BPM
EIGHTH = QUARTER // 2
SIXTEENTH = QUARTER // 4
CHORD = QUARTER * 2  # one chord of the ground
PASS = 8 * CHORD
TAIL_MS = 1000

# an original 16th-note line over the ground, eight notes per chord
RUN = [
    78, 76, 74, 76, 78, 81, 86, 81,   # D
    85, 83, 81, 83, 85, 81, 76, 81,   # A
    83, 81, 79, 78, 74, 78, 83, 86,   # Bm
    85, 83, 81, 78, 73, 76, 78, 81,   # F#m
    83, 81, 79, 74, 71, 74, 79, 83,   # G
    81, 78, 74, 78, 81, 86, 85, 83,   # D
    79, 83, 86, 83, 79, 74, 79, 81,   # G
    81, 85, 88, 85, 83, 81, 79, 76,   # A7
]
SCALE = {2, 4, 6, 7, 9, 11, 1}  # D major


# ---- FM voices (VM5 layout, docs/voice-format.md); SMAF alg 0-1 are 2-op, 2-7 are 4-op alg 0-5 ----
def _env(ar=15, dr=0, sl=0, sr=0, rr=8, **kw):
    return op(ar=ar, dr=dr, sl=sl, sr=sr, rr=rr, **kw)


SILENT = op(ws=15, tl=63)
VOICES = {
    # 0 pulse lead: a square and a 25 % pulse, slightly detuned against each other
    "lead": (1, [_env(dr=2, sl=2, ws=6, tl=6, dt=2), _env(dr=2, sl=2, ws=28, tl=12, dt=6)], {}),
    # 1 echo: the pulse alone, a little darker
    "echo": (1, [_env(dr=3, sl=3, ws=28, tl=8), SILENT], {}),
    # 2 FM bell: 7:2 and 1:4 pairs, played an octave down (BO 2) so the 2x carrier sits on the note
    "bell": (5, [_env(dr=5, sl=15, multi=7, tl=30, rr=6), _env(dr=4, sl=15, multi=2, tl=2, rr=6),
                 _env(dr=6, sl=15, multi=1, tl=34, rr=6), _env(dr=5, sl=15, multi=4, tl=16, rr=6)],
             dict(bo=2)),
    # 3 electric piano: a body pair and a 14x tine pair, AM tremolo at 6.1 Hz
    "epiano": (5, [_env(dr=3, sl=4, multi=1, tl=30, fb=3), _env(dr=2, sl=4, sr=1, rr=8, tl=2, eam=1, dam=1),
                   _env(dr=8, sl=15, multi=14, tl=32), _env(dr=3, sl=5, sr=1, rr=8, tl=10, eam=1, dam=1)],
               dict(lfo=2)),
    # 4 FM bass: a feedback modulator whose brightness falls away after the pluck
    "fmbass": (0, [_env(dr=6, sl=5, tl=19, fb=4), _env(dr=2, sl=2, rr=8, tl=0)], {}),
    # 5 triangle bass, as on 8-bit consoles
    "tri": (1, [_env(dr=1, sl=1, rr=9, ws=16, tl=0), SILENT], {}),
    # 6 pad: two detuned pairs with a slow attack and AM tremolo at 1.88 Hz
    "pad": (5, [_env(ar=5, multi=1, tl=36), _env(ar=4, dr=1, sl=1, rr=6, tl=2, dt=1, eam=1, dam=2),
                _env(ar=4, multi=3, tl=42), _env(ar=4, dr=1, sl=1, rr=6, tl=6, dt=5, eam=1, dam=1)],
            dict(lfo=0)),
    # 7 chip arpeggio: a short 25 % pulse with a quiet square an octave up
    "arp": (1, [_env(dr=6, sl=6, rr=9, ws=28, tl=4), _env(dr=6, sl=6, rr=9, ws=6, tl=20, multi=2)], {}),
    # 8 saw brass: a strong feedback modulator with a short swell
    "brass": (0, [_env(ar=9, dr=2, sl=2, tl=22, fb=6), _env(ar=12, dr=1, sl=1, rr=8, tl=0)], {}),
    # 9 ocarina: nearly a sine, a breath-like AM wobble at 7.2 Hz
    "ocarina": (0, [_env(ar=9, tl=44, fb=1), _env(ar=10, rr=7, tl=0, eam=1, dam=1)], dict(lfo=3)),
    # 10 riser: a noisy feedback square with a deep fast tremolo
    "riser": (0, [_env(tl=26, fb=7), _env(rr=8, ws=6, tl=6, eam=1, dam=3)], dict(lfo=3)),
}
VOICE_PC = {name: i for i, name in enumerate(VOICES)}

# ---- channels ----
LEAD, ECHO, STRINGS, BELL, BASS, OCARINA, PAD, BRASS, EPIANO, DRUM = 0, 1, 2, 3, 4, 5, 6, 7, 8, 9
ARPCH, TRI, ECHO2, VIBES, RISER, HORNS = 10, 11, 12, 13, 14, 15
EMB = {LEAD: "lead", ECHO: "echo", BELL: "bell", BASS: "fmbass", OCARINA: "ocarina", PAD: "pad",
       BRASS: "brass", EPIANO: "epiano", ARPCH: "arp", TRI: "tri", ECHO2: "echo", RISER: "riser"}
GM = {STRINGS: 48, VIBES: 11, HORNS: 60}
PAN = {LEAD: 60, ECHO: 100, STRINGS: 90, BELL: 88, BASS: 64, OCARINA: 50, PAD: 64, BRASS: 36, EPIANO: 40,
       ARPCH: 64, TRI: 64, ECHO2: 28, VIBES: 92, RISER: 64, HORNS: 40}
VOLUME = {LEAD: 100, ECHO: 112, STRINGS: 92, BELL: 96, BASS: 92, OCARINA: 100, PAD: 88, BRASS: 84, EPIANO: 88,
          ARPCH: 100, TRI: 80, ECHO2: 112, VIBES: 100, RISER: 100, HORNS: 104}
BEND_RANGE = {LEAD: 2, OCARINA: 2, BASS: 12, RISER: 12}  # semitones, set with RPN 0
DRUM_VOLUME = 60  # the parametric drums are much louder than the FM parts

KICK, STICK, SNARE, CLAP, HAT, PHAT, OHAT, CRASH, RIDE, TAMB, SPLASH, BELLR, CRASH2, SHAKER = (
    36, 37, 38, 39, 42, 44, 46, 49, 51, 54, 55, 53, 57, 70)
TOM_FLOOR, TOM_LO, TOM_MID, TOM_HI = 41, 45, 47, 50


def third_below(k):
    """The diatonic third below k in D major."""
    for d in (3, 4):
        if (k - d) % 12 in SCALE:
            return k - d
    return k - 3


def seventh(tri):
    """The diatonic seventh above the root of a triad."""
    return next((tri[0] + d) % 12 for d in (11, 10) if (tri[0] + d) % 12 in SCALE)


def triad(tri, low):
    return sorted(nearest_above(pc, low) for pc in tri)


def arch(i, n, lo, hi):
    """Velocity that rises to the middle of a phrase and falls back."""
    return lo + (hi - lo) * math.sin(math.pi * (i + 0.5) / n)


class Score:
    def __init__(self):
        self.song = Song()

    def note(self, at, ch, key, vel, dur, gate=0.92):
        vel = max(1, min(127, int(vel)))
        self.song.raw(at, bytes([0x90 | ch, key, vel]) + vlq(max(1, int(dur * gate))), 1)

    def cc(self, at, ch, num, val):
        self.song.raw(at, bytes([0xB0 | ch, num, max(0, min(127, int(val)))]), 0)

    def bend(self, at, ch, cents):
        v = 8192 + round(cents / (BEND_RANGE[ch] * 100) * 8192)
        v = max(0, min(16383, v))
        self.song.raw(at, bytes([0xE0 | ch, v & 127, v >> 7]), 0)

    def fig(self, base, ch, notes, dur, vel, off=0, shift=0, accent=0, gate=0.92):
        for i, k in enumerate(notes):
            self.note(base + i * dur, ch, k + off + shift, vel + (accent if i % 2 == 0 else 0), dur, gate)

    # ---- performance gestures ----
    def scoop(self, at, ch, cents=-100, ticks=14):
        """Start below the note and bend up to it."""
        for i in range(ticks + 1):
            self.bend(at + i, ch, cents * (1 - i / ticks) ** 2)

    def vibrato(self, start, end, ch, cents=18, hz=5.5, step=2):
        """Pitch-bend vibrato that fades in over 160 ms (the voices' own vibrato is not rendered)."""
        t = start
        while t < end:
            ramp = min(1.0, (t - start) / 40)
            self.bend(t, ch, ramp * cents * math.sin(2 * math.pi * hz * (t - start) * TICK_MS / 1000))
            t += step
        self.bend(end, ch, 0)

    def ramp(self, start, end, ch, num, a, b, step=8):
        n = max(1, (end - start) // step)
        for i in range(n + 1):
            self.cc(start + i * step, ch, num, a + (b - a) * i / n)

    def autopan(self, start, end, ch, period, depth=34, phase=0.0, step=33):
        for t in range(start, end, step):
            self.cc(t, ch, 10, 64 + depth * math.sin(2 * math.pi * (t - start) / period + phase))

    def pedal(self, chord_starts, ch):
        """Sustain pedal: up 190 ms before each chord change (the tails fade out), down again after it."""
        for i, t in enumerate(chord_starts):
            if i:
                self.cc(t - 48, ch, 64, 0)
            self.cc(t + 1, ch, 64, 127)

    def held_chords(self, base, ch, chords, low, vel, dur=CHORD):
        """Chords with common tones tied over, so only the moving voices restart."""
        sounding = {}
        for i, tri in enumerate(list(chords) + [None]):
            t = base + i * dur
            notes = set(triad(tri, low)) if tri else set()
            for k in [k for k in sounding if k not in notes]:
                s = sounding.pop(k)
                self.note(s, ch, k, vel, t - s, 0.97)
            for k in notes:
                sounding.setdefault(k, t)


# ---- drums ----
def drums(sc, base, cycle):
    n = sc.note
    if cycle == 0:  # pickup into the first pass
        for k in range(8):
            n(base + 14 * QUARTER + k * SIXTEENTH, DRUM, SNARE, 40 + 7 * k, SIXTEENTH)
        return
    if cycle == 5:  # interlude: side stick, shaker, a soft kick, then a roll into the key change
        for b in range(16):
            at = base + b * QUARTER
            if b % 4 == 0 and b < 12:
                n(at, DRUM, KICK, 80, EIGHTH)
            if b % 2 == 1 and b < 13:
                n(at, DRUM, STICK, 70, EIGHTH)
            if b < 14:
                n(at, DRUM, SHAKER, 34, EIGHTH)
                n(at + EIGHTH, DRUM, SHAKER, 50, EIGHTH)
        for k in range(8):
            n(base + 14 * QUARTER + k * SIXTEENTH, DRUM, SNARE, 46 + 9 * k, SIXTEENTH)
        return
    for b in range(16):
        at = base + b * QUARTER
        bb = b % 4
        if cycle == 1:  # light: kick, side stick, closed and pedal hats, tambourine on 4
            if bb == 0:
                n(at, DRUM, KICK, 90, EIGHTH)
            if bb in (1, 3):
                n(at, DRUM, STICK, 64, EIGHTH)
            n(at, DRUM, HAT, 56, EIGHTH)
            n(at + EIGHTH, DRUM, PHAT, 40, EIGHTH)
            if bb == 3:
                n(at + EIGHTH, DRUM, TAMB, 46, EIGHTH)
            continue
        if bb in (0, 2):
            n(at, DRUM, KICK, 100, EIGHTH)
        if bb == 1 and cycle >= 3:
            n(at + EIGHTH, DRUM, KICK, 84, EIGHTH)
        if bb in (1, 3):
            n(at, DRUM, SNARE, 92, EIGHTH)
            if cycle in (6, 7):
                n(at, DRUM, CLAP, 58, EIGHTH)
        if cycle == 7:  # ride for the last pass
            n(at, DRUM, RIDE, 62 if bb % 2 else 70, EIGHTH)
            n(at + EIGHTH, DRUM, RIDE, 44, EIGHTH)
            if bb == 0:
                n(at, DRUM, BELLR, 50, EIGHTH)
        elif cycle == 4:  # 16th hats, accented on the beat
            for s in range(4):
                n(at + s * SIXTEENTH, DRUM, HAT, (64, 38, 50, 38)[s], SIXTEENTH)
        else:
            n(at, DRUM, HAT, 64, EIGHTH)
            if bb == 3 and cycle >= 3:
                n(at + EIGHTH, DRUM, OHAT, 60, EIGHTH)
            else:
                n(at + EIGHTH, DRUM, HAT, 42, EIGHTH)
        if cycle == 6 and bb == 3:
            n(at + EIGHTH, DRUM, TAMB, 50, EIGHTH)
    if cycle in (2, 3, 6):  # tom fill on the last beat
        for k, tom in enumerate((TOM_HI, TOM_HI, TOM_MID, TOM_LO)):
            n(base + 15 * QUARTER + k * SIXTEENTH, DRUM, tom, 80 + 6 * k, SIXTEENTH)
    if cycle == 4:  # a longer fill down the toms into the interlude
        for k, tom in enumerate((TOM_HI, TOM_HI, TOM_MID, TOM_MID, TOM_LO, TOM_LO, TOM_FLOOR, TOM_FLOOR)):
            n(base + 14 * QUARTER + k * SIXTEENTH, DRUM, tom, 66 + 3 * k, SIXTEENTH)
    if cycle in (2, 3, 4, 7):
        n(base, DRUM, CRASH, 88, QUARTER * 2)
    if cycle == 6:
        n(base, DRUM, CRASH2, 96, QUARTER * 2)
        n(base, DRUM, SPLASH, 60, QUARTER)
    if cycle == 3:
        n(base + 8 * QUARTER, DRUM, SPLASH, 56, QUARTER)


# ---- bass ----
def bass(sc, base, cycle, shift):
    for i, (root, _) in enumerate(GROUND):
        at = base + i * CHORD
        r = root + shift
        if r < 40:
            r += 12
        if cycle == 0:
            sc.note(at, TRI, r, 84, CHORD, 0.98)
        elif cycle == 5:
            sc.note(at, TRI, r, 88, QUARTER + EIGHTH)
            sc.note(at + QUARTER + EIGHTH, TRI, r + 7, 70, EIGHTH)
        elif cycle == 1:
            sc.note(at, BASS, r, 84, QUARTER)
            sc.note(at + QUARTER, BASS, r + 12, 72, QUARTER)
        elif cycle == 4 and i == 7:
            continue  # the dive below
        else:  # driving octaves with a ghost note
            for s in range(4):
                sc.note(at + s * EIGHTH, BASS, r + (12 if s % 2 else 0), (96, 72, 88, 78)[s], EIGHTH, 0.8)
            if cycle in (3, 7) and i % 2 == 1:
                sc.note(at + 3 * EIGHTH + SIXTEENTH, BASS, r + 12, 60, SIXTEENTH, 0.8)
    if cycle == 4:  # an octave dive into the interlude
        t = base + 7 * CHORD
        sc.note(t, BASS, 57 + shift, 84, CHORD, 0.98)
        for i in range(QUARTER // 2 + 1):
            sc.bend(t + QUARTER + i * 2, BASS, -1200 * i / (QUARTER // 2))
        sc.bend(base + PASS, BASS, 0)


def comp(sc, base, shift, vel, pattern, count=8):
    """Electric-piano seventh chords under the sustain pedal."""
    starts = [base + i * CHORD for i in range(8)]
    sc.pedal(starts[:count], EPIANO)
    for i, (_, tri) in enumerate(GROUND[:count]):
        chord = sorted([nearest_above(tri[1], 60), nearest_above(tri[2], 60), nearest_above(seventh(tri), 60)])
        for off, v in pattern:
            for j, k in enumerate(chord):
                sc.note(starts[i] + off + j * 2, EPIANO, k + shift, vel * v - j * 3, EIGHTH, 0.9)
    sc.cc(base + count * CHORD - 2, EPIANO, 64, 0)


def chip_arp(sc, base, shift, vel):
    """16th-note chip arpeggio, panned left and right on alternate notes."""
    for i, (_, tri) in enumerate(GROUND):
        r, t, f = triad(tri, 74)
        for s, k in enumerate((r, t, f, r + 12, f, t, r + 12, f)):
            at = base + i * CHORD + s * SIXTEENTH
            sc.cc(at, ARPCH, 10, 30 if s % 2 else 98)
            sc.note(at, ARPCH, k + shift, vel + (8 if s % 4 == 0 else 0), SIXTEENTH, 0.7)


def pass_notes(sc, base, cycle, shift):
    chords = [tri for _, tri in GROUND]
    if cycle == 0:  # music box under the pedal, pad and bell fading in, a chip glissando at the end
        sc.pedal([base + i * CHORD for i in range(8)], BELL)
        sc.fig(base, BELL, ARP, EIGHTH, 78, 12, shift, 8)
        sc.cc(base + PASS - 2, BELL, 64, 0)
        sc.ramp(base, base + 6 * QUARTER, BELL, 11, 60, 120)
        sc.held_chords(base, PAD, chords, 54, 70)
        sc.ramp(base, base + 12 * QUARTER, PAD, 11, 30, 110)
        sc.autopan(base, base + PASS, PAD, 4 * CHORD, 30)
        for i, k in enumerate((69, 73, 76, 81, 85, 88, 93, 97)):
            at = base + 15 * QUARTER + i * SIXTEENTH // 2
            sc.cc(at, ARPCH, 10, 20 + 12 * i)
            sc.note(at, ARPCH, k - 2 + shift, 50 + 5 * i, SIXTEENTH // 2, 0.9)
    elif cycle == 1:  # the long notes, sung with a scoop and a delayed vibrato
        for i, k in enumerate(HALF):
            at = base + i * CHORD
            sc.scoop(at, LEAD, -100 if i % 2 == 0 else -50)
            sc.note(at, LEAD, k + shift, arch(i, 8, 84, 100), CHORD, 0.95)
            sc.vibrato(at + 70, at + CHORD - 6, LEAD)
        sc.fig(base, BELL, ARP, EIGHTH, 62, 12, shift, 8)
        sc.held_chords(base, PAD, chords, 54, 60)
        sc.autopan(base, base + PASS, PAD, 4 * CHORD, 30, math.pi)
        sc.cc(base, PAD, 11, 88)
    elif cycle == 2:
        for i, k in enumerate(QUARTERS):
            at = base + i * QUARTER
            if i % 4 == 0:
                sc.scoop(at, LEAD, -100, 10)
            sc.note(at, LEAD, k + shift, arch(i % 8, 8, 80, 94), QUARTER, 0.9)
        sc.fig(base, STRINGS, HALF, CHORD, 76, -12, shift)
        comp(sc, base, shift, 60, ((0, 1.0), (3 * EIGHTH, 0.8)))
    elif cycle == 3:  # eighths with a ping-pong echo
        sc.fig(base, LEAD, EIGHTHS, EIGHTH, 84, 0, shift, 6, 0.8)
        sc.fig(base + 3 * SIXTEENTH, ECHO, EIGHTHS, EIGHTH, 60, 0, shift, 0, 0.8)
        sc.fig(base + 6 * SIXTEENTH, ECHO2, EIGHTHS, EIGHTH, 42, 0, shift, 0, 0.8)
        sc.fig(base, STRINGS, QUARTERS, QUARTER, 74, -12, shift)
    elif cycle == 4:
        sc.fig(base, LEAD, RUN, SIXTEENTH, 80, 0, shift, 10, 0.85)
        sc.fig(base, STRINGS, HALF, CHORD, 74, -12, shift)
        sc.ramp(base + 6 * CHORD, base + PASS, STRINGS, 11, 100, 127)
        sc.fig(base, BRASS, QUARTERS, QUARTER, 66, -12, shift, 0, 0.85)
        comp(sc, base, shift, 62, ((EIGHTH, 0.9),))
    elif cycle == 5:  # interlude: ocarina with breath swells, vibraphone, pad, riser into the key change
        sc.cc(base, STRINGS, 11, 100)
        for i, k in enumerate(QUARTERS):
            at = base + i * QUARTER
            sc.note(at, OCARINA, k + shift, arch(i % 8, 8, 78, 98), QUARTER, 0.97)
            if i % 2 == 1:
                sc.vibrato(at + 30, at + QUARTER - 4, OCARINA, 14, 5.0)
        for c in range(8):
            sc.ramp(base + c * CHORD, base + c * CHORD + QUARTER, OCARINA, 11, 92, 122, 11)
            sc.ramp(base + c * CHORD + QUARTER, base + (c + 1) * CHORD - 4, OCARINA, 11, 122, 100, 11)
        sc.fig(base, VIBES, HALF, CHORD, 78, 12, shift)
        sc.cc(base, PAD, 11, 100)
        sc.held_chords(base, PAD, chords, 54, 66)
        sc.autopan(base, base + PASS, PAD, 2 * CHORD, 40)
        t = base + PASS - 2 * QUARTER
        sc.note(t, RISER, 64 + shift, 90, 2 * QUARTER, 0.99)
        for i in range(2 * QUARTER // 4 + 1):
            sc.bend(t + 4 * i, RISER, -1200 + 1400 * (i * 4 / (2 * QUARTER)) ** 1.5)
        sc.ramp(t, t + 2 * QUARTER, RISER, 11, 50, 127, 6)
        sc.ramp(t, t + 2 * QUARTER, RISER, 10, 20, 108, 6)
    elif cycle == 6:  # twin leads in thirds, brass stabs, chip arpeggio
        sc.bend(base, RISER, 0)
        for i, k in enumerate(QUARTERS):
            at = base + i * QUARTER
            if i % 4 == 0:
                sc.scoop(at, LEAD, -100, 10)
            sc.note(at, LEAD, k + shift, arch(i % 8, 8, 90, 106), QUARTER, 0.9)
        sc.cc(base, ECHO, 10, 80)
        sc.fig(base, ECHO, [third_below(k) for k in QUARTERS], QUARTER, 66, 0, shift, 0, 0.9)
        sc.fig(base, STRINGS, HALF, CHORD, 84, -12, shift)
        for i, (_, tri) in enumerate(GROUND):
            for k in triad(tri, 57)[1:]:
                sc.note(base + i * CHORD, BRASS, k + shift, 62, EIGHTH, 0.8)
                sc.note(base + i * CHORD + 3 * EIGHTH, BRASS, k + shift, 60, EIGHTH, 0.8)
        chip_arp(sc, base, shift, 60)
    else:  # all four figures at once, the horn joining for the second half
        sc.fig(base, LEAD, RUN, SIXTEENTH, 88, 0, shift, 10, 0.85)
        sc.cc(base, ECHO, 10, 100)
        sc.fig(base, ECHO, EIGHTHS, EIGHTH, 58, -12, shift, 0, 0.85)
        sc.fig(base, BRASS, QUARTERS, QUARTER, 64, -12, shift, 0, 0.85)
        sc.fig(base, STRINGS, HALF, CHORD, 84, -12, shift)
        sc.fig(base + 4 * CHORD, HORNS, HALF[4:], CHORD, 70, -12, shift)
        sc.ramp(base + 4 * CHORD, base + PASS, HORNS, 11, 70, 120)
        comp(sc, base, shift, 56, ((0, 1.0),), 4)
    bass(sc, base, cycle, shift)
    drums(sc, base, cycle)


def ending(sc, at, shift):
    """IV - V - I in two bars."""
    n = sc.note
    for i, (root, tri, top) in enumerate(((43, (7, 11, 2), 79), (45, (9, 1, 4), 81))):
        t = at + i * CHORD
        for k in triad(tri, 57)[1:]:
            n(t, BRASS, k + shift, 72, QUARTER, 0.9)
        for k in triad(tri, 57)[:2]:
            n(t, STRINGS, k + shift - 12, 72, CHORD)
        n(t, HORNS, root + 12 + shift, 64, CHORD)
        n(t, BASS, root + shift, 100, QUARTER)
        n(t + QUARTER, BASS, root + 12 + shift, 84, QUARTER)
        n(t, LEAD, top + shift, 94, QUARTER + EIGHTH)
        n(t, ECHO, third_below(top) + shift, 66, QUARTER + EIGHTH)
        n(t + QUARTER + EIGHTH, LEAD, top + 2 + shift, 86, EIGHTH)
        n(t, DRUM, KICK, 100, EIGHTH)
        n(t + QUARTER, DRUM, SNARE, 92, EIGHTH)
    for k, tom in enumerate((TOM_HI, TOM_MID, TOM_MID, TOM_LO)):
        n(at + 3 * QUARTER + k * SIXTEENTH, DRUM, tom, 82 + 6 * k, SIXTEENTH)
    t = at + 2 * CHORD
    whole = QUARTER * 4
    sc.scoop(t, LEAD, -200, 18)
    n(t, LEAD, 86 + shift, 96, whole)
    sc.vibrato(t + 90, t + whole - 8, LEAD, 24, 5.0)
    sc.ramp(t + 2 * QUARTER, t + whole, LEAD, 11, 127, 70)
    n(t, ECHO, 81 + shift, 66, whole)
    for k in (62, 66):
        n(t, STRINGS, k + shift - 12, 72, whole)
    n(t, HORNS, 50 + shift, 62, whole)
    n(t, BASS, 38 + shift, 100, whole)
    sc.cc(t, BELL, 11, 110)
    for i, k in enumerate((74, 78, 81, 86, 90)):  # bell sweep upwards
        n(t + i * SIXTEENTH, BELL, k + shift, 60 + 5 * i, EIGHTH)
    n(t, DRUM, CRASH, 92, whole)
    n(t, DRUM, CRASH2, 70, whole)
    n(t, DRUM, KICK, 100, QUARTER)
    return t + whole


def main():
    args = [a for a in sys.argv[1:] if a != "--no-voices"]
    with_voices = "--no-voices" not in sys.argv[1:]
    out = args[0] if args else "examples/canon-game.mmf"
    sc = Score()
    for ch in range(16):
        if ch == DRUM:
            sc.cc(0, ch, 7, DRUM_VOLUME)
            continue
        sc.cc(0, ch, 0, 124 if ch in EMB else 0)
        sc.cc(0, ch, 32, 0)
        sc.song.raw(0, bytes([0xC0 | ch, VOICE_PC[EMB[ch]] if ch in EMB else GM[ch]]), 0)
        sc.cc(0, ch, 7, VOLUME[ch])
        sc.cc(0, ch, 10, PAN[ch])
        sc.cc(0, ch, 11, 127)
        if ch in BEND_RANGE:
            for num, val in ((101, 0), (100, 0), (6, BEND_RANGE[ch]), (38, 0), (101, 127), (100, 127)):
                sc.cc(0, ch, num, val)
    for c in range(8):
        pass_notes(sc, c * PASS, c, 2 if c >= 6 else 0)
    end = ending(sc, 8 * PASS, 2)
    end_tick = end + TAIL_MS // TICK_MS
    seq = sc.song.build(end_tick)
    setup = b""
    if with_voices:
        for name, (alg, ops, kw) in VOICES.items():
            setup += exclusive(VOICE_PC[name], voice_bytes(alg, ops, **kw))
    status = bytes([0x40] * 9 + [0x00] + [0x40] * 6)
    mtr = bytes([2, 0, 2, 2]) + status + (chunk(b"Mtsu", setup) if setup else b"") + chunk(b"Mtsq", seq)
    body = (chunk(b"CNTI", bytes([0x00, 0x34, 0x01, 0xFD, 0x00])) + chunk(b"OPDA", opda(end_tick * TICK_MS)) +
            chunk(b"MTR\x06", mtr))
    data = b"MMMD" + (len(body) + 2).to_bytes(4, "big") + body
    data += crc16(data).to_bytes(2, "big")
    with open(out, "wb") as f:
        f.write(data)
    print(f"{out}: {len(data)} bytes, {end_tick * TICK_MS / 1000:.1f} s, {len(VOICES) if with_voices else 0} embedded voices")


if __name__ == "__main__":
    main()
