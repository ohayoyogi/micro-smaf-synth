# SPDX-License-Identifier: MIT
"""Program-specific operator routings for Nijishizuku (zero-based GM)."""
from fm_patch import op, patch


def tone(m=1, level=0, wave=0, attack=15, decay=0, *, drift=0, pulse=0, release=10):
    """A stationary partial or a struck partial with an exponential decay."""
    return op(m=m, tl=level, w=wave, ar=attack, dr=decay, sl=15 if decay else 0,
              sr=6 if decay else 0, dt=drift, am=pulse, rr=release)


def mod(m, level, fade=0):
    return op(m=m, tl=level, dr=fade, sl=10 if fade else 0, ksl=1, rr=11)


def stack(*partials, speed=0):
    return patch(0 if len(partials) == 4 else 1, list(partials), lfo=speed)


def color(core, driver, side, accent, speed=0):
    return patch(5, [core, driver, side, accent], lfo=speed)


def pairs(first, body, second, sheen, speed=0):
    return patch(3, [first, body, second, sheen], lfo=speed)


def cascade(core, first, second, edge):
    return patch(4, [core, first, second, edge])


V = {
    # Grand — hammer noise falls away before the resonant octave.
    0: pairs(mod(1, 26, 8), tone(decay=5), mod(4, 23, 10), tone(2, 10, 1, decay=7)),
    # Bright upright — hard third partial and a short fifth.
    1: color(tone(wave=1, decay=6), mod(2, 25, 9), tone(3, 8, decay=6), tone(5, 14, decay=9)),
    # Electric grand — compressed reed-like midrange over a long fundamental.
    2: cascade(tone(decay=4), mod(3, 28), mod(1, 26, 7), tone(1, 6, 3, decay=5)),
    # Honky-tonk — two strings beating against one another.
    3: stack(tone(wave=3, decay=5), tone(1, 6, 1, decay=5, drift=3),
             tone(2, 9, decay=6, drift=7), tone(4, 11, decay=8)),
    # Tine piano — brief high ping over a darker rounded body.
    4: pairs(mod(1, 30, 7), tone(decay=5), mod(7, 23, 9), tone(3, 9, decay=7, drift=1)),
    # Reed piano — nasal sustained second with a percussive bark.
    5: color(tone(wave=2, decay=6), mod(3, 22, 8), tone(2, 7, decay=5), tone(6, 15, decay=10)),
    # Harpsichord — brittle plectrum, quick damper.
    6: patch(0, [mod(5, 32, 8), tone(wave=1, decay=7, release=12)]),
    # Clavinet — muted odd partials, snapping octave.
    7: cascade(tone(wave=4, decay=7), mod(2, 25), mod(3, 23, 9), tone(2, 6, decay=8)),
    # Celesta — felt strike and a floating fourth harmonic.
    8: stack(tone(decay=6), tone(4, 4, decay=6, drift=2), tone(3, 13, decay=7), tone(9, 17, decay=8)),
    # Glockenspiel — narrow metal bars, high non-octave chime.
    9: pairs(mod(7, 25, 7), tone(decay=5), mod(11, 31), tone(5, 6, decay=6, drift=3)),
    # Music box — steel tooth and quick mechanical click.
    10: color(tone(decay=6), mod(5, 24, 8), tone(3, 6, decay=7), tone(10, 10, decay=10)),
    # Vibraphone — slowly pulsating sustain with a bright octave pair.
    11: stack(tone(decay=4, pulse=2), tone(4, 4, decay=5, pulse=3),
              tone(8, 13, decay=7), tone(2, 12, decay=6), speed=2),
    # Marimba — hollow bar, the fourth partial dies before the tube.
    12: pairs(mod(3, 23, 9), tone(decay=7), mod(2, 34), tone(4, 5, decay=8)),
    # Xylophone — dry hard mallet, pronounced sixth partial.
    13: stack(tone(wave=1, decay=7), tone(6, 4, decay=8), tone(3, 8, decay=9), tone(9, 12, decay=9)),
    # Tubular bells — long bronze resonance with two detuned upper modes.
    14: color(tone(decay=4), mod(7, 24), tone(2, 6, decay=5, drift=3), tone(5, 7, decay=5, drift=6)),
    # Dulcimer — bright courses with a short pick transient.
    15: pairs(mod(2, 26, 9), tone(wave=1, decay=6), mod(4, 28), tone(2, 8, 1, decay=6, drift=3)),

    # Upright — round body and a short fingerboard knock.
    32: color(tone(decay=5), mod(3, 26, 9), tone(2, 9, decay=7), tone(5, 16, decay=10)),
    # Finger bass — soft attack, controlled even harmonics.
    33: patch(0, [mod(1, 31, 7), tone(wave=1, attack=11, decay=5)]),
    # Pick bass — bright pick scrape over sustained odd harmonics.
    34: cascade(tone(wave=2), mod(5, 28), mod(2, 25, 9), tone(3, 8, 1, decay=6)),
    # Fretless — a swelling second harmonic without a click.
    35: stack(tone(wave=1, attack=10), tone(2, 7, attack=8, drift=1)),
    # Slap — thumb thump and a brief high fret impact.
    36: pairs(mod(2, 20, 9), tone(wave=1, decay=6), mod(6, 24, 10), tone(4, 6, decay=8)),
    # Pop — brighter string snap with more upper-mid sustain.
    37: color(tone(wave=3, decay=6), mod(4, 21, 8), tone(3, 7, decay=7), tone(7, 10, decay=9)),
    # Synth bass — resonant sweep closing onto a square core.
    38: cascade(tone(wave=6), mod(2, 24, 7), mod(1, 25, 8), tone(2, 8, 3)),
    # Synth bass 2 — steady saw with a moving nasal sideband.
    39: pairs(mod(1, 30), tone(wave=7), mod(3, 26, 6), tone(2, 7, 2)),

    # Fast strings — octave sheen follows the bow.
    48: color(tone(wave=3, attack=9), mod(2, 33), tone(2, 10, 2, 8), tone(1, 12, 1, 9, drift=2)),
    # Slow strings — spread section, top desk enters last.
    49: stack(tone(wave=7, attack=6), tone(1, 11, 3, 7, drift=3),
              tone(2, 9, 1, 6, drift=6), tone(3, 14, attack=5)),
    # Synth strings — filtered saw with a pulse octave.
    50: cascade(tone(wave=3, attack=8), mod(3, 31), mod(2, 28), tone(2, 8, 6, 9)),
    # Synth strings 2 — warm, slowly modulated odd partials.
    51: pairs(mod(2, 31), tone(wave=2, attack=7), mod(4, 30), tone(3, 11, attack=8, pulse=2)),
    # Choir A — wide open vowel with strong third and fifth.
    52: stack(tone(attack=8), tone(3, 6, attack=7), tone(4, 7, attack=7), tone(2, 9, attack=9)),
    # Voice O — rounded mouth, shaded upper octave.
    53: patch(0, [mod(2, 34), tone(attack=7, pulse=1)], lfo=1),
    # Synth voice — moving formant above a steady tone.
    54: color(tone(attack=10), mod(2, 27), tone(4, 8, attack=8, pulse=3), tone(7, 15, attack=9), 2),
    # Orchestra hit — accented brass and a fast falling upper fifth.
    55: cascade(tone(wave=3, decay=7), mod(3, 24), mod(1, 25, 8), tone(3, 6, 7, decay=8)),
    # Brass section — strong octave and a brief lip burst.
    61: color(tone(wave=3, attack=11), mod(1, 24, 8), tone(2, 7, 1, 10), tone(4, 13, decay=8)),
    # Synth brass — stepped filter attack on a steady saw.
    62: cascade(tone(wave=7, attack=10), mod(1, 27), mod(3, 25, 7), tone(1, 9, 1, 12)),
    # Synth brass 2 — slower, hollow and spread.
    63: pairs(mod(2, 29), tone(wave=4, attack=8), mod(5, 32), tone(2, 9, attack=9, drift=2)),

    # Square — only odd harmonics with extra third.
    80: stack(tone(wave=6), tone(3, 5), tone(5, 9), tone(7, 11)),
    # Saw — dense harmonic ladder, octave edge.
    81: patch(0, [mod(1, 32), tone(wave=7)], fb=2),
    # Calliope — whistling pipes with a bright fourth.
    82: stack(tone(attack=11), tone(2, 6), tone(4, 5), tone(6, 13, pulse=1)),
    # Chiff — noisy transient subsides into the pipe.
    83: color(tone(wave=1), mod(7, 24, 10), tone(3, 7, decay=7), tone(9, 9, decay=9)),
    # Charang — hard metallic pick with a persistent buzz.
    84: cascade(tone(wave=4), mod(4, 27), mod(3, 26), tone(2, 6, 3, decay=6)),
    # Voice lead — singing formant with a soft onset.
    85: pairs(mod(2, 31), tone(attack=10), mod(3, 29), tone(4, 7, attack=9, pulse=2), 2),
    # Fifths — fundamental plus exact 3:2 interval above the octave.
    86: stack(tone(wave=1), tone(2, 6, 1), tone(3, 5, 2), tone(6, 12)),
    # Bass and lead — low octave supports a bright saw.
    87: color(tone(0, 7), mod(2, 29), tone(1, 0, 3), tone(4, 9)),
    # Fantasia — glass chime opens into a steady pad.
    88: color(tone(attack=7), mod(6, 27, 7), tone(3, 7, decay=6), tone(5, 9, decay=7)),
    # Warm — sine cushion, octave blooms gradually.
    89: stack(tone(attack=6), tone(2, 11, attack=5, drift=1)),
    # Polysynth — sustained twin saw over a pulse.
    90: pairs(mod(1, 33), tone(wave=7, attack=8), mod(2, 30), tone(2, 9, 4, 7, pulse=1)),
    # Space choir — slowly shifting high vowel.
    91: stack(tone(attack=6), tone(3, 8, attack=7, pulse=2), tone(7, 13, attack=6), tone(4, 9, attack=5)),
    # Bowed glass — long high resonance with a beating pair.
    92: color(tone(attack=7), mod(5, 29), tone(2, 9, attack=7), tone(2, 12, attack=6, drift=2)),
    # Metal — hard upper modes and slow modulation.
    93: cascade(tone(attack=8), mod(7, 28), mod(3, 27), tone(5, 7, attack=7, pulse=2)),
    # Halo — thin luminous octave with tremolo.
    94: stack(tone(wave=2, attack=7), tone(2, 9, attack=8, pulse=3), speed=1),
    # Sweep — bright FM sidebands close into a quiet pulse.
    95: pairs(mod(4, 22, 5), tone(attack=7), mod(1, 29, 6), tone(2, 9, 6, 7)),
    # Crystal — fine frozen overtones ringing after the strike.
    98: stack(tone(decay=5), tone(5, 6, decay=4, drift=2), tone(8, 8, decay=6), tone(11, 12, decay=7)),
    # Tinkle bell — small high metal modes with a very short contact click.
    112: color(tone(decay=7), mod(9, 26), tone(4, 5, decay=7), tone(12, 9, decay=9)),
}

# Stops are additive. Keep the drawbars fixed, animate only the rotary organ.
V.update({
    16: stack(tone(), tone(2, 5), tone(3, 10), tone(8, 8)),
    17: color(tone(wave=2), mod(2, 30), tone(2, 7), tone(5, 7, decay=8)),
    18: stack(tone(wave=6, pulse=1), tone(2, 6, 1), tone(4, 8, pulse=2), tone(8, 12), speed=3),
    19: stack(tone(attack=10), tone(2, 5, attack=10), tone(4, 8), tone(8, 9)),
    20: patch(0, [mod(4, 32), tone(wave=2, attack=9)]),
    21: stack(tone(wave=3, attack=10), tone(1, 11, 1, 9, drift=3)),
    22: pairs(mod(1, 38), tone(wave=2), mod(3, 31), tone(5, 9, attack=9)),
    23: color(tone(wave=1), mod(2, 30), tone(2, 8, 2, 10), tone(3, 12, drift=2)),

    # Guitar strings, from nylon to pinched harmonics.
    24: patch(0, [mod(1, 30, 8), tone(wave=1, decay=6)]),
    25: pairs(mod(3, 25, 8), tone(wave=3, decay=5), mod(2, 31), tone(2, 10, decay=7)),
    26: stack(tone(wave=1, decay=5), tone(3, 9, decay=6)),
    27: color(tone(wave=2, decay=5), mod(3, 28), tone(2, 8, decay=6), tone(4, 14, decay=9)),
    28: patch(0, [mod(2, 23, 10), tone(wave=1, decay=8, release=12)]),
    29: cascade(tone(wave=7, decay=5), mod(1, 25), mod(2, 28), tone(2, 8, 1, decay=6)),
    30: pairs(mod(2, 31), tone(wave=2, decay=5), mod(3, 32), tone(3, 6, 3, decay=5)),
    31: stack(tone(decay=6), tone(4, 2, decay=5)),

    # Solo bows, tremolo, pizzicato, harp and kettle drum.
    40: patch(0, [mod(2, 33), tone(wave=7, attack=9, pulse=1)], lfo=2),
    41: color(tone(wave=3, attack=9), mod(1, 31), tone(3, 9, attack=10), tone(5, 14, attack=8)),
    42: pairs(mod(1, 31), tone(wave=1, attack=8), mod(3, 34), tone(2, 10, 2, 9)),
    43: stack(tone(wave=2, attack=9), tone(2, 12, 1, 8)),
    44: stack(tone(wave=3, attack=10, pulse=3), tone(3, 8, 1, 9, pulse=3), speed=3),
    45: stack(tone(decay=7), tone(2, 6, decay=9)),
    46: color(tone(decay=5), mod(4, 32), tone(2, 8, decay=6), tone(5, 14, decay=8)),
    47: pairs(mod(1, 29, 10), tone(decay=6), mod(2, 28, 9), tone(3, 11, decay=7)),

    # Brass bells, then single and double reeds.
    56: cascade(tone(wave=3), mod(2, 32), mod(1, 29), tone(3, 7, attack=10)),
    57: color(tone(wave=1, attack=10), mod(2, 28), tone(2, 7, attack=9), tone(4, 12)),
    58: stack(tone(attack=9), tone(2, 11, attack=9), tone(3, 13), tone(4, 12, decay=8)),
    59: stack(tone(wave=2), tone(3, 6), tone(5, 8), tone(9, 7)),
    60: stack(tone(attack=8), tone(2, 6, 1, 8), tone(3, 10, attack=9), tone(4, 14)),
    64: pairs(mod(2, 32), tone(wave=1, attack=10), mod(3, 29), tone(3, 10, 1, 10)),
    65: patch(0, [mod(1, 36), tone(wave=3, attack=10)]),
    66: stack(tone(wave=2, attack=10), tone(4, 8, 1, 9)),
    67: cascade(tone(wave=1, attack=9), mod(1, 30), mod(2, 31), tone(2, 9, 1)),
    68: stack(tone(attack=10), tone(2, 8), tone(3, 6), tone(5, 8)),
    69: color(tone(attack=9), mod(2, 30), tone(2, 7, attack=9), tone(5, 10, attack=10)),
    70: stack(tone(wave=1, attack=9), tone(3, 7, 2, 9)),
    71: stack(tone(attack=10), tone(3, 7, attack=10), tone(5, 15), tone(7, 19)),

    # Pipes vary in breath transient and register.
    72: stack(tone(), tone(4, 12)),
    73: patch(0, [mod(1, 38), tone(attack=9, pulse=1)]),
    74: stack(tone(attack=11), tone(3, 10)),
    75: color(tone(attack=10), mod(5, 31, 10), tone(2, 11), tone(6, 11, decay=8)),
    76: pairs(mod(3, 29, 8), tone(wave=1, attack=9), mod(4, 30), tone(2, 10, decay=7)),
    77: stack(tone(wave=2, attack=10), tone(4, 12, decay=6)),
    78: patch(0, [mod(2, 42), tone(attack=11, pulse=1)], lfo=3),
    79: stack(tone(attack=8), tone(2, 18, attack=7)),
})

V.update({
    # Atmospheric FX with delayed partials.
    96: color(tone(decay=6), mod(5, 27), tone(4, 10, 1, 7), tone(9, 13, decay=7)),
    97: stack(tone(wave=1, attack=7), tone(3, 8, attack=6), tone(6, 10, attack=5), tone(2, 11)),
    99: cascade(tone(wave=2, attack=10), mod(5, 30), mod(4, 29), tone(4, 9, attack=8)),
    100: pairs(mod(3, 32), tone(wave=3, attack=7), mod(7, 30), tone(3, 8, attack=8)),
    101: stack(tone(attack=8), tone(5, 9, pulse=3), tone(9, 10, attack=6), tone(2, 9)),
    102: stack(tone(decay=6), tone(2, 8, attack=6, decay=6, drift=3)),
    103: cascade(tone(wave=3, attack=9), mod(3, 29), mod(6, 30), tone(5, 9, 1, 6)),
    # Plucked and folk instruments.
    104: pairs(mod(3, 32), tone(wave=1, decay=6), mod(5, 29), tone(4, 8, decay=7)),
    105: patch(0, [mod(4, 26, 9), tone(wave=1, decay=7)]),
    106: stack(tone(wave=3, decay=7), tone(5, 9, decay=8)),
    107: color(tone(decay=5), mod(2, 29), tone(3, 9, decay=6), tone(7, 10, decay=8)),
    108: stack(tone(wave=1, decay=6), tone(2, 6, decay=6), tone(6, 10, decay=7), tone(8, 14, decay=8)),
    109: stack(tone(wave=6), tone(2, 7, 3), tone(5, 11), tone(1, 14, drift=3)),
    110: patch(0, [mod(3, 37), tone(wave=3, attack=10, pulse=2)]),
    111: color(tone(wave=2), mod(3, 27), tone(3, 7), tone(5, 10)),
    # Percussive GM programs.
    113: stack(tone(decay=7), tone(2, 6, decay=7), tone(5, 5, decay=6), tone(7, 9, decay=6)),
    114: pairs(mod(4, 29), tone(decay=6), mod(5, 29), tone(3, 6, decay=6)),
    115: stack(tone(decay=8), tone(3, 8, decay=9)),
    116: patch(0, [mod(1, 25, 9), tone(wave=1, decay=7)]),
    117: stack(tone(decay=7), tone(3, 7, decay=7, drift=2)),
    118: patch(0, [mod(2, 25, 8), tone(decay=7)]),
    119: color(tone(attack=10), mod(7, 30), tone(5, 6, attack=7), tone(10, 8, attack=6)),
    # Sound effects use inharmonic sidebands and amplitude modulation.
    120: patch(0, [mod(7, 28, 8), tone(wave=0, decay=7)]),
    121: stack(tone(attack=9, decay=6), tone(7, 7, 1, 10, decay=7)),
    122: color(tone(attack=9), mod(7, 30), tone(3, 8, 1, 7, pulse=3), tone(8, 9, attack=6)),
    123: stack(tone(decay=6), tone(6, 5, attack=9, decay=7, pulse=4), speed=3),
    124: stack(tone(), tone(5, 4, pulse=3), tone(6, 6), tone(10, 10), speed=3),
    125: patch(0, [mod(1, 36), tone(wave=2, pulse=3)], lfo=3),
    126: cascade(tone(wave=1, attack=10), mod(6, 28), mod(5, 28), tone(3, 7, 1, 8)),
    127: pairs(mod(4, 29, 9), tone(wave=0, decay=7), mod(7, 28), tone(5, 9, decay=8)),
})
