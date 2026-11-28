# SPDX-License-Identifier: MIT
"""Voices that are written out operator by operator instead of by a family recipe.

Each entry replaces the patch that the family function of tools/gen_default_bank.py gives for its program.
The targets of the voices are in tools/bank_spec.py; tools/audit_bank.py checks them.
"""
from fm_patch import op, patch

VOICES = {}

VOICES[0] = patch(3, [op(tl=14, dr=6, sl=3, ksl=1),
                   op(tl=4, dr=6, sr=3, sl=9),
                   op(m=2, tl=20, dr=9, sl=10, ksl=1),
                   op(tl=8, dr=5, sr=3, sl=8)],
                 fb=0)   # Acoustic Grand Piano

VOICES[1] = patch(3, [op(tl=8, dr=6, sl=4, ksl=1),
                   op(tl=4, dr=6, sr=3, sl=9),
                   op(m=3, tl=14, dr=8, sl=7, ksl=1),
                   op(tl=10, dr=5, sr=3, sl=8)],
                 fb=0)   # Bright Acoustic Piano

VOICES[2] = patch(3, [op(tl=13, dr=6, sl=4, ksl=1),
                   op(tl=4, dr=5, sr=3, sl=8),
                   op(m=4, tl=18, dr=7, sl=6, ksl=1),
                   op(tl=12, dr=5, sr=3, sl=8)],
                 fb=0)   # Electric Grand Piano

VOICES[3] = patch(3, [op(tl=14, dr=6, sl=3),
                   op(tl=4, dr=6, sr=3, sl=9),
                   op(m=2, tl=16, dr=8, sl=5, dt=3),
                   op(tl=4, dr=6, sr=3, sl=9, dt=6)],
                 fb=0)   # Honky-tonk Piano

VOICES[5] = patch(3, [op(tl=18, dr=6, sl=4),
                   op(tl=4, dr=5, sr=3, sl=8),
                   op(m=5, tl=24, dr=10, sl=12),
                   op(tl=10, dr=6, sr=4, sl=9)],
                 fb=0)   # Electric Piano 2

VOICES[6] = patch(0, [op(m=2, tl=0, dr=8, sl=3, ksl=2),
                   op(tl=2, dr=6, sr=4, rr=10, sl=10)],
                 fb=3)   # Harpsichord

VOICES[7] = patch(0, [op(m=2, tl=2, dr=9, sl=4, ksl=2),
                   op(tl=2, dr=6, sr=5, rr=10, sl=9)],
                 fb=2)   # Clavinet

VOICES[8] = patch(0, [op(m=4, tl=14, dr=8, sl=12, ksl=1),
                   op(tl=2, dr=6, sr=3, sl=10)],
                 fb=0)   # Celesta

VOICES[11] = patch(0, [op(m=4, tl=24, dr=9, sl=9),
                   op(tl=2, dr=4, sr=2, sl=6, am=2)],
                 lfo=1)   # Vibraphone

VOICES[12] = patch(0, [op(m=4, tl=18, dr=11, sl=15),
                   op(tl=2, dr=7, sr=6, sl=10)],
                 fb=0)   # Marimba

VOICES[13] = patch(0, [op(m=4, tl=8, dr=9, sl=15, ksl=1),
                   op(tl=2, dr=9, sr=8, rr=9, sl=10)],
                 fb=0)   # Xylophone

VOICES[17] = patch(0, [op(tl=0, ar=13, rr=9),
                   op(m=2, tl=4, ar=13, rr=9),
                   op(m=8, tl=0, dr=8, rr=9, sl=15),
                   op(m=4, tl=10, ar=13, rr=9)],
                 fb=0)   # Percussive Organ

VOICES[18] = patch(5, [op(tl=0, ar=14, rr=9),
                   op(tl=10, ar=14, rr=9),
                   op(tl=4, ar=14, rr=9),
                   op(m=2, tl=6, ar=14, rr=9)],
                 fb=3)   # Rock Organ

VOICES[22] = patch(0, [op(tl=14, ar=11, am=1),
                   op(tl=0, ar=11)],
                 fb=4)   # Harmonica

VOICES[31] = patch(0, [op(m=2, tl=14, dr=8, sl=10),
                   op(m=2, tl=2, dr=5, sr=3, sl=8)],
                 fb=0)   # Guitar Harmonics

VOICES[38] = patch(0, [op(tl=4, dr=8, sl=6),
                   op(tl=0, rr=10)],
                 fb=2)   # Synth Bass 1

VOICES[41] = patch(3, [op(tl=16, ar=8, rr=7),
                   op(tl=4, ar=8),
                   op(tl=20, ar=8, rr=7, dt=2),
                   op(tl=8, ar=8, dt=6)],
                 fb=2)   # Viola

VOICES[56] = patch(0, [op(tl=10, ar=9, dr=5, sl=3),
                   op(tl=2, ar=10, dr=5, sl=1)],
                 fb=4)   # Trumpet

VOICES[57] = patch(0, [op(tl=14, ar=9, dr=5, sl=3),
                   op(tl=2, ar=10, dr=5, sl=1)],
                 fb=3)   # Trombone

VOICES[58] = patch(0, [op(tl=22, ar=9, dr=5, sl=2),
                   op(tl=0, ar=11, dr=5, sl=1)],
                 fb=1)   # Tuba

VOICES[60] = patch(0, [op(tl=20, ar=9, dr=5, sl=2),
                   op(tl=0, ar=10, dr=5, sl=1)],
                 fb=1)   # French Horn

VOICES[61] = patch(3, [op(tl=12, ar=8, dr=5, sl=3, dt=3),
                   op(tl=2, ar=9, dr=5, sl=1, dt=3),
                   op(tl=14, ar=8, dr=5, sl=3, dt=6),
                   op(tl=4, ar=9, dr=5, sl=1, dt=6)],
                 fb=3)   # Brass Section

VOICES[63] = patch(0, [op(tl=12, ar=8, dr=4, sl=2),
                   op(tl=4, ar=9, dr=5, sl=1)],
                 fb=2)   # Synth Brass 2

VOICES[64] = patch(0, [op(tl=14, ar=9, dr=5, sl=2),
                   op(tl=0, ar=10, dr=5, sl=1)],
                 fb=3)   # Soprano Sax

VOICES[68] = patch(0, [op(m=3, tl=16, ar=8, dr=6, sl=2, ksl=1),
                   op(tl=0, ar=9, dr=5, sl=1)],
                 fb=2)   # Oboe

VOICES[69] = patch(0, [op(tl=24, ar=8, dr=6, sl=2),
                   op(w=6, tl=2, ar=9, dr=5, sl=1)],
                 fb=1)   # English Horn

VOICES[70] = patch(0, [op(m=2, tl=24, ar=8, dr=6, sl=2),
                   op(tl=0, ar=9, dr=5, sl=1)],
                 fb=2)   # Bassoon

VOICES[71] = patch(0, [op(m=2, tl=30, ar=8),
                   op(tl=0, ar=9)],
                 fb=0)   # Clarinet

VOICES[74] = patch(0, [op(tl=14, ar=9, dr=8, sl=3),
                   op(tl=0, ar=10)],
                 fb=2)   # Recorder

VOICES[76] = patch(0, [op(tl=40, ar=9),
                   op(tl=0, ar=8, rr=9)],
                 fb=4)   # Blown Bottle

VOICES[78] = patch(0, [op(tl=40, ar=12),
                   op(tl=0, ar=11)],
                 fb=0)   # Whistle

VOICES[79] = patch(0, [op(m=2, tl=40, ar=9),
                   op(tl=0, ar=8)],
                 fb=0)   # Ocarina

VOICES[80] = patch(1, [op(tl=0, ar=9, rr=9),
                   op(w=6, tl=12, ar=9, rr=9)],
                 fb=0)   # Lead 1 (square): a sine with a faint square behind it, round rather than buzzy

VOICES[82] = patch(0, [op(tl=26, ar=9),
                   op(tl=2, ar=10)],
                 fb=2)   # Lead 3 (calliope)

VOICES[84] = patch(1, [op(w=7, tl=0, rr=9),
                   op(w=6, m=3, tl=3, rr=9)],
                 fb=0)   # Lead 5 (charang)

VOICES[85] = patch(0, [op(m=2, tl=30, ar=8, am=1),
                   op(tl=2, ar=9, am=1)],
                 fb=1)   # Lead 6 (voice)

VOICES[87] = patch(1, [op(w=7, tl=0, rr=9),
                   op(w=6, m=2, tl=8, rr=9)],
                 fb=0)   # Lead 8 (bass + lead)

VOICES[89] = patch(3, [op(m=2, tl=32, ar=5, rr=6, dt=1),
                   op(tl=4, ar=5, rr=7, am=1, dt=1),
                   op(tl=36, ar=5, rr=6, dt=6),
                   op(tl=10, ar=5, rr=7, am=1, dt=6)],
                 fb=0)   # Pad 2 (warm)

VOICES[90] = patch(3, [op(tl=10, ar=10, dr=4, rr=7, sl=2, ksl=1, dt=2),
                   op(tl=4, ar=10, dt=2),
                   op(tl=12, ar=10, dr=4, rr=7, sl=2, ksl=1, dt=6),
                   op(tl=6, ar=10, dt=6)],
                 fb=2)   # Pad 3 (polysynth)

VOICES[97] = patch(3, [op(tl=20, ar=7, rr=6, dt=2),
                   op(tl=4, ar=7, rr=7, dt=2),
                   op(m=2, tl=24, ar=6, rr=6, dt=6),
                   op(tl=8, ar=6, rr=7, dt=6)],
                 fb=1)   # FX 2 (soundtrack)

VOICES[99] = patch(3, [op(tl=14, dr=8, sl=12),
                   op(tl=4, dr=6, sr=3, rr=7, sl=8),
                   op(m=2, tl=24, ar=7, rr=6, dt=3),
                   op(tl=8, ar=7, rr=7, dt=3)],
                 fb=1)   # FX 4 (atmosphere)

VOICES[104] = patch(0, [op(m=3, tl=0, dr=6, sl=5, ksl=2),
                   op(tl=0, dr=5, sr=2, sl=6)],
                 fb=4)   # Sitar

VOICES[105] = patch(0, [op(m=3, tl=6, dr=8, sl=6, ksl=1),
                   op(tl=0, dr=7, sr=5, rr=9, sl=9)],
                 fb=1)   # Banjo

VOICES[106] = patch(0, [op(m=2, tl=4, dr=8, sl=5, ksl=1),
                   op(tl=0, dr=7, sr=6, rr=9, sl=9)],
                 fb=2)   # Shamisen

VOICES[112] = patch(0, [op(m=5, tl=12, dr=7, sl=10, ksl=1),
                   op(m=4, tl=2, dr=5, sr=4, sl=8)],
                 fb=0)   # Tinkle Bell

VOICES[119] = patch(0, [op(m=15, tl=4, ar=4, rr=10),
                   op(tl=0, ar=4, rr=10)],
                 fb=7)   # Reverse Cymbal

VOICES[122] = patch(0, [op(m=3, tl=6, ar=4, rr=7),
                   op(tl=0, ar=4, rr=7, am=3)],
                 fb=7)   # Seashore

VOICES[124] = patch(1, [op(m=6, tl=0, rr=9, am=4),
                   op(m=7, tl=2, rr=9, am=4)],
                 lfo=3)   # Telephone Ring

VOICES[126] = patch(0, [op(m=11, tl=4, ar=9, rr=7),
                   op(tl=0, ar=9, rr=7, am=2)],
                 fb=7)   # Applause

VOICES[4] = patch(3, [op(tl=18, dr=7, sl=7),
                   op(tl=2, dr=5, sr=4, sl=9),
                   op(m=14, tl=20, dr=12, sl=9),
                   op(tl=8, dr=7, sr=4, sl=9)],
                 fb=0)   # Electric Piano 1

VOICES[14] = patch(0, [op(m=5, tl=12, dr=6, sl=8, ksl=1),
                   op(m=2, tl=1, dr=4, sr=2, sl=8)],
                 fb=0)   # Tubular Bells

VOICES[32] = patch(0, [op(tl=20, dr=8, sl=6),
                   op(dr=7, sr=3, sl=7)],
                 fb=2)   # Acoustic Bass

VOICES[35] = patch(0, [op(tl=30, ar=12, dr=5, sl=6),
                   op(ar=13, dr=5, sr=2, sl=5)],
                 fb=1)   # Fretless Bass

VOICES[44] = patch(3, [op(tl=28, ar=10, rr=8),
                   op(tl=0, ar=10, rr=8, am=3),
                   op(m=2, tl=24, ar=10, rr=8),
                   op(tl=4, ar=10, rr=8, dt=2, am=3)],
                 fb=1, lfo=3)   # Tremolo Strings

VOICES[48] = patch(3, [op(tl=14, ar=7, rr=7, ksl=1, dt=2),
                   op(tl=4, ar=7, rr=8, dt=2),
                   op(tl=18, ar=7, rr=7, ksl=1, dt=6),
                   op(tl=4, ar=7, rr=8, dt=6)],
                 fb=1)   # String Ensemble 1

VOICES[49] = patch(3, [op(tl=22, ar=5, rr=8),
                   op(tl=1, ar=5, rr=8, dt=3),
                   op(m=2, tl=26, ar=5, rr=8, dt=5),
                   op(tl=3, ar=5, rr=8, dt=6)],
                 fb=1)   # String Ensemble 2

VOICES[52] = patch(3, [op(m=2, tl=24, ar=6, rr=7),
                   op(tl=4, ar=6, rr=8, dt=1),
                   op(m=3, tl=30, ar=6, rr=7),
                   op(tl=8, ar=6, rr=8, dt=5)],
                 fb=1)   # Choir Aahs

VOICES[54] = patch(3, [op(m=2, tl=28, ar=6, rr=7),
                   op(tl=4, ar=6, rr=8, dt=1),
                   op(m=3, tl=34, ar=6, rr=7),
                   op(tl=8, ar=6, rr=8, dt=5)],
                 fb=1)   # Synth Voice

VOICES[65] = patch(0, [op(tl=18, ar=9, dr=5, sl=2),
                   op(w=7, ar=10, dr=5, sl=1)],
                 fb=3)   # Alto Sax

VOICES[66] = patch(0, [op(tl=15, ar=9, dr=5, sl=2),
                   op(ar=10, dr=5, sl=1)],
                 fb=2)   # Tenor Sax

VOICES[67] = patch(0, [op(tl=26, ar=9, dr=5, sl=2),
                   op(ar=10, dr=5, sl=1)],
                 fb=5)   # Baritone Sax

VOICES[73] = patch(3, [op(tl=36, ar=11),
                   op(tl=0, ar=8),
                   op(tl=0, ar=12),
                   op(m=2, tl=20, ar=9, dr=6, sl=3)],
                 fb=7, fb2=7)   # Flute

VOICES[81] = patch(0, [op(w=7, tl=0, ksl=1, ar=12, rr=9),
                   op(tl=4, ar=12, rr=9),
                   op(w=7, tl=0, ksl=1, ar=12, rr=9),
                   op(tl=4, ar=12, rr=9)],
                 fb=0)   # Lead 2 (sawtooth): a saw that gives way to a sine as the notes go up, so it does not buzz on top (every operator twice: the level)

VOICES[108] = patch(0, [op(m=6, tl=22, dr=10, sl=15),
                   op(dr=7, sr=5, sl=10)],
                 fb=0)   # Kalimba

VOICES[109] = patch(0, [op(tl=10, ar=14, rr=9),
                   op(w=6, ar=14, rr=9)],
                 fb=4)   # Bagpipe

VOICES[125] = patch(0, [op(w=6, tl=16, ar=8, rr=7, am=4),
                   op(w=6, tl=1, ar=8, rr=7, am=4)],
                 fb=6, lfo=3)   # Helicopter

VOICES[127] = patch(0, [op(w=6, m=3, dr=7, sl=15),
                   op(w=6, dr=10, sr=8, sl=15)],
                 fb=7)   # Gunshot

VOICES[59] = patch(0, [op(m=3, tl=20, ar=8, dr=5, sl=1, rr=8),
                   op(tl=0, ar=9, dr=5, sl=1, rr=8)],
                 fb=1)   # Muted Trumpet

VOICES[40] = patch(3, [op(tl=26, ar=8, rr=7),
                   op(w=7, tl=2, ar=7, am=1),
                   op(tl=30, ar=8, rr=7),
                   op(w=7, tl=6, ar=7)],
                 fb=3)   # Violin (no dt on a carrier alone: against its own modulator it leaves DC and a slow drift)

VOICES[110] = patch(3, [op(tl=22, ar=10, rr=7),
                   op(w=7, tl=2, ar=10),
                   op(tl=26, ar=10, rr=7),
                   op(w=7, tl=6, ar=10)],
                 fb=3)   # Fiddle

VOICES[53] = patch(3, [op(tl=32, ar=6, rr=7, am=1),
                   op(tl=4, ar=6, rr=8, am=1),
                   op(m=2, tl=36, ar=6, rr=7),
                   op(tl=8, ar=6, rr=8)],
                 fb=0)   # Voice Oohs

VOICES[75] = patch(3, [op(m=2, tl=32, ar=11),
                   op(tl=0, ar=8),
                   op(tl=0, ar=12),
                   op(m=2, tl=14, ar=10, dr=7, sl=2)],
                 fb=7, fb2=7)   # Pan Flute

VOICES[39] = patch(0, [op(tl=14, ar=15, dr=7, sl=7, rr=9),
                   op(tl=2, ar=15, dr=4, sr=1, sl=2, rr=9)],
                 fb=0)   # Synth Bass 2: a sine modulator that falls away over a sine carrier; no square, which buzzed

VOICES[86] = patch(0, [op(w=7, tl=2, ksl=1, ar=14, rr=9),
                   op(w=7, m=3, tl=6, ksl=3, ar=14, rr=9),
                   op(w=7, tl=2, ksl=1, ar=14, rr=9),
                   op(w=7, m=3, tl=6, ksl=3, ar=14, rr=9)],
                 fb=0)   # Lead 7 (fifths): the upper saw gives way with the pitch (key scaling), every operator twice for the level
