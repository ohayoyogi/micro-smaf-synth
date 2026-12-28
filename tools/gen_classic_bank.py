#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Writes the Classic voice bank: 128 General MIDI programs, designed here.

usage: gen_classic_bank.py OUT.msvb [--report]

Every patch is a design choice of this project, built from the usual FM recipes (a modulator whose depth
decays for a plucked sound, a stack of carriers for an organ, two detuned pairs for strings and pads) and
shaped to the envelope tables of tools/gen_default_profile.py. Nothing is fitted to or copied from
another device. The loudness of each program is then set by `trim` so that all of them play at
about the same level (the RMS of the first 0.3 s of note 60 at velocity 100).
"""
import copy
import ctypes as C
import math
import os
import struct
import subprocess
import sys
import tempfile

import numpy as np

from fm_patch import op, patch  # noqa: F401  (re-exported for the tools that import them from here)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TARGET_RMS = 2800.0
RATE = 24000


def pick(seq, i):
    return seq[i % len(seq)]


# ---- the families: each returns the patch of its i-th program (0..7) -----------------------------------

def piano(i):
    # two pairs: a modulator that fades slowly drives a carrier; the second pair adds a soft body
    # (the modulators carry ksl so that the high notes do not turn harsh)
    if i == 0:   # acoustic grand
        return patch(3, [op(m=1, tl=16, dr=6, sl=6, ksl=1), op(m=1, tl=4, dr=6, sr=3, sl=9, rr=8),
                         op(m=2, tl=24, dr=8, sl=8, ksl=1), op(m=1, tl=8, dr=5, sr=3, sl=8, rr=8)])
    if i == 1:   # bright acoustic
        return patch(3, [op(m=1, tl=16, dr=6, sl=6, ksl=1), op(m=1, tl=4, dr=6, sr=3, sl=9),
                         op(m=3, tl=26, dr=8, sl=7, ksl=1), op(m=1, tl=10, dr=5, sr=3, sl=8)])
    if i == 2:   # electric grand
        return patch(3, [op(m=1, tl=16, dr=6, sl=7, ksl=1), op(m=1, tl=4, dr=5, sr=3, sl=8),
                         op(m=4, tl=28, dr=8, sl=8, ksl=1), op(m=1, tl=12, dr=5, sr=3, sl=8)])
    if i == 3:   # honky-tonk: the second pair is detuned
        return patch(3, [op(m=1, tl=18, dr=6, sl=6), op(m=1, tl=4, dr=6, sr=3, sl=9),
                         op(m=1, tl=16, dr=7, sl=7, dt=3), op(m=1, tl=4, dr=6, sr=3, sl=9, dt=2)])
    if i == 4:   # electric piano 1: a bell-like tine
        return patch(3, [op(m=1, tl=12, dr=7, sl=12), op(m=1, tl=2, dr=5, sr=4, sl=9, rr=8),
                         op(m=14, tl=20, ar=15, dr=12, sl=15), op(m=1, tl=8, dr=7, sr=4, sl=9)])
    if i == 5:   # electric piano 2
        return patch(3, [op(m=1, tl=22, dr=6, sl=8), op(m=1, tl=4, dr=5, sr=3, sl=8),
                         op(m=7, tl=30, dr=9, sl=12), op(m=1, tl=10, dr=6, sr=4, sl=9)])
    if i == 6:   # harpsichord: bright and short
        return patch(0, [op(m=3, tl=8, dr=12, sl=13), op(m=1, tl=2, dr=9, sr=6, sl=10, rr=9)], fb=3)
    return patch(0, [op(w=1, m=2, tl=12, dr=6, sl=4, ksl=2), op(m=1, tl=2, dr=7, sr=5, sl=8, rr=9)], fb=1)  # clavinet


def chromatic(i):
    # a bell: the modulator is a high integer multiple, the carrier rings
    mods = [5, 4, 3, 7, 4, 4, 5, 5]
    tls = [6, 7, 14, 9, 10, 11, 10, 13]   # the music box (2) keeps a soft, dark ring
    car_dr = [8, 7, 6, 4, 8, 6, 5, 7]
    return patch(0, [op(m=pick(mods, i), tl=tls[i], dr=7 if i in (3, 6) else 9, sl=11 if i == 3 else 10 if i == 6 else 14), op(m=1, tl=2, dr=car_dr[i], sr=3, sl=10, rr=7)],
                 fb=2 if i == 6 else 0)


def organ(i):
    if i < 4:    # drawbar organs (drawbar, percussive, rock, church): carriers at 1, 2, 3, 4 times the pitch;
        # the church organ adds a sub-octave and a slower start
        if i == 3:
            return patch(0, [op(w=0, m=0, tl=12, ar=10, rr=8), op(w=0, m=1, tl=0, ar=10, rr=8),
                             op(w=0, m=2, tl=4, ar=10, rr=8), op(w=0, m=4, tl=6, ar=10, rr=8)], fb=0)
        t = [(0, 8, 14, 6), (4, 6, 12, 10), (0, 10, 6, 14)][i]
        # the percussive organ has a third harmonic that falls away at once
        return patch(0, [op(w=0, m=1, tl=t[0], ar=13, rr=9), op(w=0, m=2, tl=t[1], ar=13, rr=9),
                         op(w=0, m=3, tl=t[2], ar=13, dr=9 if i == 1 else 0, sl=15 if i == 1 else 0, rr=9),
                         op(w=0, m=4, tl=t[3], ar=13, rr=9)], fb=0)
    if i == 4:   # reed organ
        return patch(0, [op(w=6, m=1, tl=14, ar=11, rr=8), op(w=0, m=2, tl=8, ar=11, rr=8),
                         op(w=0, m=3, tl=16, ar=11, rr=8), op(w=0, m=1, tl=4, ar=11, rr=8, dt=2)], fb=2)
    if i in (5, 7):   # accordion, and the tango accordion with a wider beat
        return patch(0, [op(w=6, m=1, tl=8, ar=10, rr=7), op(w=0, m=2, tl=4, ar=10, rr=7),
                         op(w=6, m=1, tl=10, ar=10, rr=7, dt=5 if i == 5 else 7), op(w=0, m=1, tl=9, ar=10, rr=7, dt=2, am=1)],
                     fb=5 if i == 5 else 4)
    return patch(0, [op(w=6, m=1, tl=10, ar=12, rr=8), op(w=0, m=3, tl=10, ar=12, rr=8),
                     op(w=0, m=5, tl=12, ar=12, rr=8), op(w=0, m=1, tl=2, ar=12, rr=8)], fb=1)   # harmonica


def guitar(i):
    if i == 0:   # nylon
        return patch(1, [op(m=1, tl=26, dr=8, sl=12), op(m=1, tl=26, dr=10, sl=14), op(m=1, tl=8, dr=8, sr=4, sl=9),
                         op(m=1, tl=2, dr=6, sr=3, sl=8, rr=7)])
    if i == 1:   # steel
        return patch(1, [op(m=1, tl=20, dr=9, sl=13), op(m=2, tl=28, dr=10, sl=14), op(m=1, tl=6, dr=8, sr=4, sl=9),
                         op(m=1, tl=2, dr=6, sr=3, sl=8, rr=7)])
    if i == 2:   # jazz
        return patch(2, [op(m=1, tl=30, dr=8, sl=11), op(m=1, tl=26, dr=8, sl=11), op(m=1, tl=14, dr=8, sl=9), op(m=1, tl=2, dr=6, sr=4, sl=8, rr=8)])
    if i == 3:   # clean electric
        return patch(2, [op(m=1, tl=24, dr=8, sl=11), op(m=2, tl=22, dr=9, sl=12), op(m=1, tl=12, dr=8, sl=9), op(m=1, tl=2, dr=5, sr=3, sl=8, rr=8)], fb=1)
    if i == 4:   # muted: short
        return patch(0, [op(m=1, tl=12, dr=10, sl=12), op(m=1, tl=0, dr=9, sr=8, sl=10, rr=10)], fb=3)
    if i == 5:   # overdriven: a square carrier with feedback
        return patch(0, [op(w=6, m=1, tl=11, dr=5, sl=9), op(w=6, m=1, tl=2, dr=4, sr=2, sl=7, rr=8)], fb=4)
    if i == 6:   # distortion
        return patch(0, [op(w=6, m=1, tl=8, dr=4, sl=8), op(w=6, m=1, tl=0, dr=3, sr=1, sl=6, rr=8)], fb=6)
    return patch(0, [op(m=4, tl=12, dr=11, sl=15), op(m=2, tl=2, dr=8, sr=6, sl=11, rr=9)], fb=0)  # harmonics


def bass(i):
    if i == 0:   # acoustic
        return patch(0, [op(m=1, tl=12, dr=8, sl=5), op(m=1, tl=2, dr=7, sr=3, sl=7, rr=8)], fb=2)
    if i == 1:   # fingered
        return patch(0, [op(m=1, tl=6, dr=10, sl=9, ksl=2), op(m=1, tl=2, dr=6, sr=2, sl=6, rr=8)], fb=1)
    if i == 2:   # picked
        return patch(0, [op(m=1, tl=16, dr=9, sl=11), op(m=1, tl=2, dr=7, sr=3, sl=7, rr=9)], fb=3)
    if i == 3:   # fretless
        return patch(0, [op(m=1, tl=24, ar=12, dr=6, sl=9), op(m=1, tl=2, ar=13, dr=5, sr=2, sl=5, rr=8)], fb=1)
    if i == 4:   # slap 1
        return patch(0, [op(m=2, tl=12, dr=10, sl=6, ksl=2), op(m=1, tl=2, dr=6, sr=3, sl=5, rr=9)], fb=3)
    if i == 5:   # slap 2
        return patch(0, [op(m=3, tl=14, dr=10, sl=6, ksl=2), op(m=1, tl=2, dr=6, sr=3, sl=5, rr=9)], fb=3)
    if i == 6:   # synth bass 1: a saw with a short filter-like sweep
        return patch(1, [op(w=7, m=1, tl=2, dr=7, sl=6), op(w=0, m=1, tl=0, dr=4, sr=1, sl=2, rr=9)], fb=0)
    return patch(0, [op(w=6, m=1, tl=0, dr=7, sl=7), op(w=0, m=1, tl=2, dr=4, sr=1, sl=2, rr=9)], fb=0)  # synth bass 2


def strings(i):
    saw = dict(w=7)
    if i == 0:   # violin
        return patch(3, [op(m=1, tl=22, ar=9, dr=0, rr=7, am=1), op(m=1, tl=6, ar=9, dr=0, rr=7, am=1),
                         op(m=2, tl=30, ar=9, dr=0, rr=7), op(m=1, tl=8, ar=9, dr=0, rr=7, dt=2)], fb=1)
    if i == 1:   # viola
        return patch(3, [op(m=1, tl=24, ar=9, rr=7), op(m=1, tl=6, ar=9, rr=7), op(m=1, tl=28, ar=9, rr=7, dt=3),
                         op(m=1, tl=8, ar=9, rr=7, dt=5)], fb=1)
    if i == 2:   # cello
        return patch(3, [op(m=1, tl=26, ar=6, rr=7), op(m=1, tl=6, ar=6, rr=7), op(m=1, tl=30, ar=6, rr=7),
                         op(m=2, tl=14, ar=6, rr=7)], fb=2)
    if i == 3:   # contrabass
        return patch(3, [op(m=1, tl=26, ar=6, rr=7), op(m=1, tl=4, ar=6, rr=7), op(m=1, tl=32, ar=6, rr=7),
                         op(m=1, tl=12, ar=6, rr=7)], fb=2)
    if i == 4:   # tremolo strings
        return patch(3, [op(m=1, tl=24, ar=10, rr=7, am=3), op(m=1, tl=6, ar=10, rr=7, am=3),
                         op(m=2, tl=32, ar=10, rr=7, am=3), op(m=1, tl=10, ar=10, rr=7, am=3, dt=2)], fb=1)
    if i == 5:   # pizzicato
        return patch(3, [op(m=1, tl=24, dr=10, sl=15), op(m=1, tl=4, dr=9, sr=7, sl=12, rr=9),
                         op(m=2, tl=34, dr=11, sl=15), op(m=1, tl=12, dr=8, sr=6, sl=12, rr=9)])
    if i == 6:   # harp
        return patch(3, [op(m=1, tl=26, dr=9, sl=14), op(m=1, tl=4, dr=7, sr=4, sl=10, rr=7),
                         op(m=2, tl=34, dr=10, sl=15), op(m=1, tl=14, dr=7, sr=4, sl=10, rr=7)])
    return patch(0, [op(m=1, tl=14, dr=8, sl=15), op(m=1, tl=2, dr=7, sr=4, sl=12, rr=7)], fb=3)   # timpani: low and short


def ensemble(i):
    base = lambda t, a, **k: patch(3, [op(m=1, tl=22, ar=a, rr=7), op(m=1, tl=t, ar=a, rr=7, dt=3),
                                        op(m=1, tl=22, ar=a, rr=7, dt=5), op(m=1, tl=t, ar=a, rr=7, dt=2)], fb=1)
    if i == 0:  # string ensemble 1
        return base(6, 9)
    if i == 1:  # string ensemble 2: slower, with a second pair an octave up
        return patch(3, [op(m=1, tl=22, ar=8, rr=8), op(m=1, tl=10, ar=8, rr=8, dt=3),
                         op(m=2, tl=26, ar=8, rr=8, dt=5), op(m=1, tl=12, ar=8, rr=8, dt=6)], fb=1)
    if i == 2:   # synth strings 1
        return patch(3, [op(w=7, m=1, tl=20, ar=6, rr=6), op(w=7, m=1, tl=8, ar=6, rr=6, dt=3),
                         op(w=7, m=1, tl=20, ar=6, rr=6, dt=5), op(w=7, m=1, tl=8, ar=6, rr=6, dt=2)])
    if i == 3:   # synth strings 2
        return patch(3, [op(w=7, m=1, tl=26, ar=7, rr=6), op(w=0, m=1, tl=8, ar=7, rr=6, dt=3, am=1),
                         op(w=7, m=2, tl=30, ar=7, rr=6), op(w=0, m=1, tl=10, ar=7, rr=6, dt=5, am=1)])
    if i == 7:   # orchestra hit: a loud stab that falls to a short sustain, with an octave and a detuned pair
        return patch(3, [op(m=1, tl=10, ar=15, dr=8, sl=7, rr=7), op(m=1, tl=2, ar=15, dr=6, sl=5, rr=7),
                         op(m=2, tl=14, ar=15, dr=9, sl=8, rr=7, dt=2), op(m=1, tl=6, ar=15, dr=6, sl=6, rr=7, dt=3)], fb=5)
    # choirs and voices: sine carriers with a low-index modulator, a slow swell
    t = [(30, 6), (26, 8), (34, 6), (22, 10)][i - 4]
    return patch(3, [op(m=2, tl=t[0], ar=8, rr=7, am=1), op(m=1, tl=t[1], ar=8, rr=7, am=1),
                     op(m=3, tl=t[0] + 6, ar=8, rr=7), op(m=1, tl=t[1] + 2, ar=8, rr=7, dt=2)], fb=1)


def brass(i):
    # the modulator swells a little slower than the carrier, so the tone opens as it starts; ksl keeps the high notes tame
    if i == 4:   # French horn: rounder than the trumpet
        return patch(0, [op(m=1, tl=14, ar=10, dr=5, sl=2, rr=8), op(m=1, tl=2, ar=13, dr=5, sl=1, rr=8)], fb=4)
    if i == 5:   # brass section: two detuned pairs
        return patch(3, [op(m=1, tl=14, ar=10, dr=5, sl=3, rr=8), op(m=1, tl=2, ar=12, dr=5, sl=1, rr=8),
                         op(m=1, tl=16, ar=10, dr=5, sl=3, rr=8, dt=3), op(m=1, tl=4, ar=12, dr=5, sl=1, rr=8, dt=2)], fb=3)
    if i == 6:   # synth brass 1: a saw carrier
        return patch(0, [op(m=1, tl=20, ar=9, dr=4, sl=2, rr=8), op(w=7, m=1, tl=4, ar=11, dr=5, sl=1, rr=8)], fb=2)
    if i == 7:   # synth brass 2: a saw and a square a hair apart, a slower start
        return patch(1, [op(w=7, m=1, tl=4, ar=10, rr=8), op(w=7, m=2, tl=14, ar=10, rr=8, dt=1)], fb=0)
    k = [(10, 4), (14, 3), (16, 2), (20, 1)][i]   # trumpet, trombone, tuba, muted trumpet
    return patch(0, [op(m=3 if i == 3 else 1, tl=k[0], ar=10, dr=5, sl=3, rr=8), op(m=1, tl=2, ar=13, dr=5, sl=1, rr=8)],
                 fb=k[1])


def reed(i):
    # saxophones: a sine carrier with a feedback modulator; the others an odd-harmonic carrier (a square) with a soft modulator
    if i < 4:   # soprano, alto, tenor and baritone saxophone: darker as they go down
        return patch(0, [op(m=1, tl=[14, 16, 18, 20][i], ar=11, dr=5, sl=2, rr=8), op(m=1, tl=2, ar=12, dr=5, sl=1, rr=8)],
                     fb=[3, 3, 2, 2][i])
    if i == 4:   # oboe
        return patch(0, [op(m=2, tl=22, ar=11, dr=6, sl=2, rr=8), op(w=0, m=1, tl=2, ar=12, dr=5, sl=1, rr=8)], fb=3)
    if i == 5:   # English horn: the same, rounder
        return patch(0, [op(m=1, tl=24, ar=10, dr=6, sl=2, rr=8), op(w=6, m=1, tl=4, ar=11, dr=5, sl=1, rr=8)], fb=1)
    if i == 6:   # bassoon
        return patch(0, [op(m=2, tl=26, ar=10, dr=6, sl=2, rr=8), op(w=0, m=1, tl=2, ar=11, dr=5, sl=1, rr=8)], fb=2)
    return patch(0, [op(m=2, tl=26, ar=11, dr=6, sl=2, rr=8), op(w=6, m=1, tl=2, ar=12, dr=5, sl=1, rr=8)], fb=1)   # clarinet


def pipe(i):
    # a nearly pure carrier with a little noise from feedback, and a breath at the start
    if i == 7:   # ocarina: a soft "poo": a sine that rises over 90 ms, with a faint second partial
        return patch(0, [op(m=1, tl=32, ar=6, dr=6, sl=3, rr=8), op(m=1, tl=0, ar=7, dr=0, rr=8)], fb=0)
    return patch(0, [op(m=[1, 1, 1, 1, 1, 1, 1, 2][i], tl=[12, 25, 14, 18, 22, 26, 40, 26][i], ar=11, dr=8, sl=3, rr=8),
                     op(m=1, tl=2, ar=[11, 10, 11, 12, 13, 9, 11, 10][i], dr=0, rr=8, am=1 if i in (3, 5) else 0)],
                 fb=[1, 0, 2, 1, 2, 3, 0, 0][i])


def synth_lead(i):
    if i == 0:   # square: a sine with a faint square behind it, so it is round rather than buzzy
        return patch(1, [op(w=0, m=1, tl=0, ar=9, rr=9), op(w=6, m=1, tl=12, ar=9, rr=9, dt=1)], fb=0)
    if i == 1:   # sawtooth
        return patch(1, [op(w=7, m=1, tl=4, ar=14, rr=9), op(w=7, m=1, tl=10, ar=14, rr=9, dt=1)], fb=0)
    if i == 2:   # calliope
        return patch(0, [op(m=1, tl=26, ar=12, rr=8), op(m=1, tl=2, ar=12, rr=8)], fb=2)
    if i == 3:   # chiff
        return patch(0, [op(m=3, tl=14, ar=14, dr=10, sl=13, rr=9), op(m=1, tl=2, ar=13, rr=8)], fb=2)
    if i == 4:   # charang
        return patch(1, [op(w=7, m=1, tl=4, ar=14, rr=9), op(w=6, m=1, tl=8, ar=14, rr=9, dt=2)], fb=2)
    if i == 5:   # voice
        return patch(0, [op(m=2, tl=30, ar=11, rr=8, am=1), op(m=1, tl=2, ar=11, rr=8, am=1)], fb=1)
    if i == 6:   # fifths: a second carrier a fifth up is not an integer, so a third harmonic stands in
        return patch(1, [op(w=7, m=1, tl=4, ar=14, rr=9), op(w=7, m=3, tl=10, ar=14, rr=9)], fb=0)
    return patch(1, [op(w=7, m=1, tl=4, ar=14, rr=9), op(w=6, m=2, tl=10, ar=14, rr=9, dt=1)], fb=0)   # bass + lead


def synth_pad(i):
    ar = [7, 6, 6, 7, 7, 6, 7, 6][i]
    if i == 5:   # metallic: an inharmonic pair in a bell-like pad
        return patch(3, [op(m=1, tl=14, ar=6, rr=8, am=1), op(m=1, tl=4, ar=6, rr=8), op(m=5, tl=22, ar=5, rr=8),
                         op(m=1, tl=6, ar=5, rr=8, dt=3)], fb=2)
    return patch(3, [op(w=[0, 7, 0, 0, 7, 0, 0, 0][i], m=1, tl=[20, 18, 24, 26, 22, 30, 18, 24][i], ar=ar, rr=6, am=1),
                     op(w=[0, 0, 0, 0, 0, 0, 0, 0][i], m=1, tl=8, ar=ar, rr=6, am=1),
                     op(w=0, m=[1, 2, 1, 3, 2, 1, 3, 2][i], tl=[24, 22, 20, 30, 26, 34, 24, 20][i], ar=ar - 1, rr=6, dt=3),
                     op(w=0, m=1, tl=10, ar=ar - 1, rr=6, dt=5, am=2)], fb=[1, 2, 1, 0, 2, 0, 1, 1][i])


def synth_fx(i):
    mod = [3, 5, 7, 11, 9, 3, 7, 5]
    return patch(0, [op(m=mod[i], tl=[24, 22, 20, 26, 22, 28, 18, 20][i], ar=[10, 7, 11, 8, 9, 7, 10, 9][i], dr=[4, 3, 5, 3, 3, 2, 4, 3][i],
                        sl=[8, 6, 9, 5, 6, 4, 9, 6][i], rr=6),
                     op(m=1, tl=2, ar=[10, 7, 11, 8, 9, 7, 10, 9][i], dr=[3, 2, 4, 3, 2, 2, 3, 2][i], sl=[6, 4, 7, 4, 4, 3, 6, 4][i], rr=6,
                        am=[0, 1, 0, 2, 1, 1, 0, 2][i])], fb=[1, 2, 1, 0, 2, 3, 1, 2][i])


def ethnic(i):
    # plucked strings with a wide spread of overtones
    k = [(14, 9, 13, 5, 2), (16, 9, 13, 5, 1), (12, 10, 14, 6, 1), (22, 8, 13, 5, 0), (30, 9, 14, 5, 0),
         (8, 0, 0, 0, 3), (14, 0, 0, 0, 2), (12, 0, 0, 0, 3)][i]
    if i < 5:
        return patch(0, [op(m=[1, 2, 2, 3, 5][i], tl=k[0], dr=k[1], sl=k[2], rr=7), op(m=1, tl=2, dr=7, sr=k[3], sl=9, rr=7)], fb=k[4])
    # bagpipe, fiddle, shanai: sustained reeds and bows
    return patch(0, [op(w=6, m=1, tl=k[0], ar=11, rr=7), op(w=6, m=1, tl=2, ar=12, rr=7, dt=[1, 2, 3][i - 5])], fb=k[4])


def percussive(i):
    k = [(24, 3, 10, 12), (20, 5, 9, 13), (22, 7, 8, 10), (14, 3, 11, 15), (14, 1, 9, 12), (14, 1, 9, 13), (10, 1, 8, 14), (12, 6, 3, 8)][i]
    return patch(0, [op(m=k[1], tl=k[0], dr=k[2], sl=k[3], rr=9), op(m=1, tl=2, dr=k[2] - 1, sr=k[2] - 3, sl=k[3] - 2, rr=9)],
                 fb=[0, 1, 1, 3, 4, 3, 5, 6][i])


def effects(i):
    # noise-like tones: a square carrier with the strongest feedback
    if i == 0:   # guitar fret noise
        return patch(0, [op(w=6, m=7, tl=14, dr=10, sl=15, rr=10), op(w=6, m=3, tl=2, dr=11, sr=11, sl=15, rr=10)], fb=7)
    if i == 1:   # breath noise
        return patch(0, [op(w=6, m=5, tl=18, ar=9, dr=7, sl=11, rr=9), op(w=6, m=2, tl=2, ar=9, dr=7, sr=6, sl=10, rr=9)], fb=7)
    if i == 2:   # seashore: slow swell
        return patch(0, [op(w=6, m=3, tl=22, ar=3, dr=2, sl=4, rr=3, am=2), op(w=6, m=2, tl=2, ar=3, dr=2, sl=4, rr=3, am=3)], fb=7)
    if i == 3:   # bird tweet: a fast fall in pitch is not available, so a high bell stands in
        return patch(0, [op(m=2, tl=18, dr=7, sl=12, rr=8), op(m=6, tl=2, ar=13, dr=7, sr=5, sl=9, rr=8)], fb=1)
    if i == 4:   # telephone ring: two partials that beat
        return patch(1, [op(m=2, tl=4, ar=15, rr=9, am=4), op(m=3, tl=6, ar=15, rr=9, am=4)])
    if i == 5:   # helicopter
        return patch(0, [op(w=6, m=1, tl=16, ar=8, rr=7, am=4), op(w=6, m=1, tl=2, ar=8, rr=7, am=4)], fb=6)
    if i == 6:   # applause
        return patch(0, [op(w=6, m=11, tl=10, dr=3, sl=6, rr=6), op(w=6, m=5, tl=2, dr=3, sr=3, sl=6, rr=6)], fb=7)
    return patch(0, [op(w=6, m=1, tl=0, dr=9, sl=15, rr=8), op(w=6, m=1, tl=0, dr=8, sr=8, sl=15, rr=8)], fb=7)   # gunshot


FAMILIES = [piano, chromatic, organ, guitar, bass, strings, ensemble, brass, reed, pipe, synth_lead, synth_pad,
            synth_fx, ethnic, percussive, effects]


def design():
    import bank_voices   # patches written out operator by operator replace the recipe of their family
    return [copy.deepcopy(bank_voices.VOICES[p]) if p in bank_voices.VOICES else FAMILIES[p // 8](p % 8) for p in range(128)]


# ---- serialising ---------------------------------------------------------------------------------------

def valid(p):
    """The checks of engine_patch_valid in src/engine.c."""
    if p["n_ops"] not in (2, 4) or not 0 <= p["fb"] <= 7 or not 0 <= p["fb2"] <= 7 or not 0 <= p["lfo"] <= 3:
        return False
    if p["trim"] > 0 or p["trim"] < -96 or p["alg"] > (1 if p["n_ops"] == 2 else 5) or len(p["ops"]) != p["n_ops"]:
        return False
    lim = dict(multi=15, tl=63, ar=15, dr=15, sr=15, rr=15, sl=15, ksl=3, ksr=1, wave=31, dt=7, am=4)
    return all(0 <= o[k] <= v for o in p["ops"] for k, v in lim.items())


def encode(p):
    assert valid(p), p
    out = bytearray([p["n_ops"], p["alg"], p["fb"] | p["lfo"] << 3 | p["fb2"] << 5, p["trim"] & 255])
    for o in p["ops"]:
        out += bytes([o["wave"] | o["ksr"] << 5, o["tl"] | o["ksl"] << 6, o["ar"] << 4 | o["dr"], o["sr"] << 4 | o["rr"],
                      o["sl"] << 4 | o["multi"], o["dt"] | o["am"] << 3])
    return bytes(out)


def decode_patch(data):
    """The inverse of encode() for one patch."""
    n_ops, alg, flags, trim = data[:4]
    ops = []
    for k in range(n_ops):
        b = data[4 + 6 * k:10 + 6 * k]
        ops.append(dict(wave=b[0] & 31, ksr=b[0] >> 5 & 1, tl=b[1] & 63, ksl=b[1] >> 6, ar=b[2] >> 4, dr=b[2] & 15,
                        sr=b[3] >> 4, rr=b[3] & 15, sl=b[4] >> 4, multi=b[4] & 15, dt=b[5] & 7, am=b[5] >> 3))
    return dict(n_ops=n_ops, alg=alg, fb=flags & 7, lfo=flags >> 3 & 3, fb2=flags >> 5,
                trim=trim - 256 if trim > 127 else trim, ops=ops)


def bank_bytes(patches):
    out = bytearray(b"MSVB\x01\x00") + struct.pack("<H", len(patches))
    for prog, p in enumerate(patches):
        out += bytes([0, prog]) + encode(p)
    return bytes(out)


# ---- loudness ------------------------------------------------------------------------------------------

class Op(C.Structure):
    _fields_ = [(n, C.c_uint8) for n in
                ("multi", "tl", "ar", "dr", "sr", "rr", "sl", "ksl", "ksr", "wave", "dt", "vib", "am")]


class Patch(C.Structure):
    _fields_ = [("n_ops", C.c_uint8), ("alg", C.c_uint8), ("fb", C.c_uint8), ("fb2", C.c_uint8), ("trim", C.c_int8),
                ("lfo", C.c_uint8), ("op", Op * 4)]


class Cfg(C.Structure):
    _fields_ = [("rate_hz", C.c_int), ("channels", C.c_int), ("fm_voices", C.c_int)]


def build_lib(path):
    srcs = [os.path.join(ROOT, "src", f) for f in sorted(os.listdir(os.path.join(ROOT, "src"))) if f.endswith(".c")]
    subprocess.check_call(["gcc", "-O2", "-shared", "-fPIC", "-std=c11", "-I" + os.path.join(ROOT, "include"),
                           "-I" + os.path.join(ROOT, "src")] + srcs + ["-o", path])


class Meter:
    def __init__(self, lib):
        self.lib = C.CDLL(lib)
        self.lib.mss_create.restype = C.c_void_p
        self.lib.mss_create.argtypes = [C.POINTER(Cfg), C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t]
        self.lib.mss_set_patch.argtypes = [C.c_void_p, C.c_int, C.c_int, C.c_void_p, C.c_size_t]
        self.lib.mss_play_tone.argtypes = [C.c_void_p, C.c_int, C.c_int, C.c_int]
        self.lib.mss_render.argtypes = [C.c_void_p, C.c_void_p, C.c_size_t]
        self.fast = C.create_string_buffer(65536)
        self.bulk = C.create_string_buffer(65536)
        self.cfg = Cfg(RATE, 1, 4)
        self.buf = (C.c_int16 * (RATE * 4))()

    def render(self, p, note=60, vel=100, gate=1000, secs=1.5):
        c = Patch()
        c.n_ops, c.alg, c.fb, c.fb2, c.trim, c.lfo = p["n_ops"], p["alg"], p["fb"], p["fb2"], p["trim"], p["lfo"]
        for i, o in enumerate(p["ops"]):
            for k, v in o.items():
                setattr(c.op[i], k, v)
        s = self.lib.mss_create(C.byref(self.cfg), self.fast, 65536, self.bulk, 65536)
        self.lib.mss_set_patch(s, 0, 80, C.byref(c), C.sizeof(c))
        self.lib.mss_play_tone(s, note, gate, max(1, min(100, round(vel * 100 / 127))))
        n = int(secs * RATE)
        self.lib.mss_render(s, self.buf, n)
        return np.frombuffer(self.buf, dtype=np.int16, count=n).astype(float)

    def level(self, p):
        x = self.render(p)[: int(0.3 * RATE)]
        return float(np.sqrt((x ** 2).mean()) + 1e-9)

    def level_short(self, p):
        """The loudest 50 ms of the first 0.3 s, for sounds that are over before 0.3 s are."""
        x = self.render(p)[: int(0.3 * RATE)]
        n = RATE // 20
        return float(max(np.sqrt((x[i:i + n] ** 2).mean()) for i in range(0, len(x) - n, n // 2)) + 1e-9)

    def decay09(self, p):
        """The level 0.9 s after the start against the peak, in dB (1 s gate)."""
        x = self.render(p, secs=1.2)
        n = RATE // 100
        env = [np.sqrt((x[i:i + n] ** 2).mean()) + 1e-9 for i in range(0, len(x) - n, n)]
        return 20 * math.log10(env[90] / max(env))


def f0_of(x):
    """The strongest period between 30 Hz and 2 kHz, by autocorrelation, in Hz."""
    x = x[int(0.05 * RATE): int(0.45 * RATE)]
    x = x - x.mean()
    ac = np.correlate(x, x, "full")[len(x) - 1:]
    lo, hi = int(RATE / 2000), int(RATE / 30)
    return RATE / (lo + int(np.argmax(ac[lo:hi])))


CARRIERS = {(2, 0): [1], (2, 1): [0, 1], (4, 0): [0, 1, 2, 3], (4, 1): [3], (4, 2): [3], (4, 3): [1, 3],
            (4, 4): [0, 3], (4, 5): [0, 2, 3]}
MIN_CENTROID = 420.0   # Hz for note 60, measured 0.5 to 0.95 s after the start: below this a sound is a bare sine


def centroid(m, p):
    x = m.render(p, secs=1.0)[int(0.5 * RATE):int(0.95 * RATE)]
    sp = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    return float((sp * f).sum() / (sp.sum() + 1e-9))


def fundamental_db(m, p):
    """The fundamental against the strongest of the first ten partials at note 60, in dB."""
    x = m.render(p, secs=0.7)[int(0.05 * RATE):int(0.6 * RATE)]
    sp = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    f0 = 440.0 * 2 ** (-9 / 12.0)
    e = [sp[(f > k * f0 * 0.97) & (f < k * f0 * 1.03)].sum() + 1e-9 for k in range(1, 11) if k * f0 < RATE / 2 * 0.95]
    return float(10 * np.log10(e[0] / max(e)))


def brighten(m, p):
    """Keeps the overtones of a sound that settles into a bare sine: the modulators sustain at a higher level
    (SL down to 6), then open (TL down to 8, two steps at a time), until the centroid of the tail reaches 420 Hz."""
    mods = [i for i in range(p["n_ops"]) if i not in CARRIERS[(p["n_ops"], p["alg"])] and p["ops"][i]["tl"] < 63]
    if not mods:
        return
    p["trim"] = 0
    for _ in range(14):
        if centroid(m, p) >= MIN_CENTROID:
            break
        before = copy.deepcopy(p)
        done = True
        for i in mods:
            o = p["ops"][i]
            if o["sl"] > 6:
                o["sl"] -= 1
                done = False
            elif o["dr"] > 5:
                o["dr"] -= 1
                done = False
            elif o["tl"] > 8:
                o["tl"] = max(8, o["tl"] - 2)
                done = False
        if done:
            break
        if fundamental_db(m, p) < -10:   # the overtones outweigh the fundamental: keep the step before
            p.update(before)
            break


def release_time(m, p):
    """Seconds from the key-off of a 0.3 s note until the level is 60 dB under its peak (9.9: not within 2.2 s)."""
    x = m.render(p, gate=300, secs=2.6)
    n = RATE // 100
    env = np.array([np.sqrt((x[i:i + n] ** 2).mean()) + 1e-9 for i in range(0, len(x) - n, n)])
    below = np.nonzero(env[31:] < env.max() * 1e-3)[0]
    return float(below[0] * 0.01) if len(below) else 9.9


def tighten_release(m, p, limit):
    """Raises the release rate of the carriers, one step at a time up to 9, until the tail is short enough."""
    carriers = CARRIERS[(p["n_ops"], p["alg"])]
    for _ in range(4):
        if release_time(m, p) <= limit:
            break
        done = True
        for c in carriers:
            if p["ops"][c]["rr"] < 9:
                p["ops"][c]["rr"] += 1
                done = False
        if done:
            break


# the longest tail allowed after key-off, by family (GM program // 8); sound effects keep theirs
RELEASE_LIMIT = {0: 0.9, 1: 1.2, 2: 0.9, 3: 0.9, 4: 0.9, 5: 1.2, 6: 1.2, 7: 0.9, 8: 0.9, 9: 0.9, 10: 0.9, 11: 1.2, 12: 1.2,
                 13: 0.9, 14: 0.9}


# programs that sit this many dB off the common level: the music box is an accompaniment in most songs, and the round lead
# has to be trimmed up to be as present as a buzzier one of the same RMS
LEVEL_OFFSET_DB = {10: -5.0, 80: 3.0}

SHORT_LEVEL = 3000.0   # the 50 ms level of a sound that is over before 0.3 s are


# which operator modulates which, per (n_ops, alg): a detune given to a carrier alone, against its own modulator,
# leaves a component at the difference frequency (a fraction of a hertz): DC, and a level and timbre that drift
MODULATES = {(2, 0): {1: [0]}, (4, 2): {1: [0], 2: [1], 3: [2]}, (4, 3): {1: [0], 3: [2]}, (4, 1): {3: [0, 2], 2: [1]},
             (4, 4): {3: [2], 2: [1]}, (4, 5): {2: [1]}}


def pair_detune(p):
    """Gives every modulator the detune of the operator it feeds, so that a pair is detuned as a whole."""
    for car, mods in sorted(MODULATES.get((p["n_ops"], p["alg"]), {}).items(), reverse=True):
        for mo in mods:
            p["ops"][mo]["dt"] = p["ops"][car]["dt"]


def classic_meter():
    # The Classic and Nijishizuku FM tables are shared. Each probe installs
    # its own patch before playing a tone, bypassing the compiled GM bank.
    with tempfile.TemporaryDirectory() as tmp:
        lib = os.path.join(tmp, "meter.so")
        build_lib(lib)
        return Meter(lib)


def normalise(patches, report=False):
    m = classic_meter()
    for prog, p in enumerate(patches):
        p["trim"] = 0
        import bank_voices
        if prog not in bank_voices.VOICES:   # the written-out voices carry their own detune and are held to their own targets
            if prog // 8 not in (6, 11):   # ensembles and pads are chorus by design: their detune is meant to beat
                pair_detune(p)
            brighten(m, p)
        if prog // 8 in RELEASE_LIMIT:
            tighten_release(m, p, RELEASE_LIMIT[prog // 8])
        short = m.decay09(p) < -20
        for _ in range(4):
            r = m.level_short(p) if short else m.level(p)
            db = 20 * math.log10((SHORT_LEVEL if short else TARGET_RMS) * 10 ** (LEVEL_OFFSET_DB.get(prog, 0) / 20) / r)
            if db >= 0:   # too quiet: open the carriers one step at a time (0.75 dB each)
                carriers = CARRIERS[(p["n_ops"], p["alg"])]
                # all carriers move together, so that their balance stays as designed; the lowest stops at TL 0
                steps = min(max(1, round(db / 0.75)), min(p["ops"][c]["tl"] for c in carriers))
                if steps == 0:
                    break
                for c in carriers:
                    p["ops"][c]["tl"] -= steps
            else:
                p["trim"] = max(-96, min(0, p["trim"] + round(4 * db)))
                if abs(db) < 0.4:
                    break
        if report:
            x = m.render(p)
            print("program %3d  level %.0f  peak %5d  f0 %7.1f Hz  tail %.0f" %
                  (prog, m.level(p), abs(x).max(), f0_of(x), np.sqrt((x[int(1.2 * RATE):] ** 2).mean())))
    return patches


if __name__ == "__main__":
    bank = normalise(design(), report="--report" in sys.argv)
    open(sys.argv[1], "wb").write(bank_bytes(bank))
    print(sys.argv[1], len(bank_bytes(bank)), "bytes")
