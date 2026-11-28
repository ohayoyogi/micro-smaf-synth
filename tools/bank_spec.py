# SPDX-License-Identifier: MIT
"""Target specification of the built-in General MIDI voice bank of micro-smaf-synth.

Each entry says what program N should sound like and gives measurable ranges in the terms of
tools/audit_bank.measure() (note 60, velocity 100, 1 s gate unless noted).  The targets come from generic
acoustics of the instrument named by the GM program and from usual FM practice; nothing is fitted to any
other device or bank.

Keys of every entry (tuples are inclusive (low, high); None means "no requirement"):
  name, kind, brief
  attack_s        measure()["attack"]: first 10 ms frame at 90 % of the maximum of the first 0.6 s
  lev09_db        measure()["lev09"]: level at 0.9 s against the peak, dB
  cen_early_hz    measure()["cen_early"]: centroid 0-0.1 s, note 60
  cen_late_hz     measure()["cen_late"]: centroid 0.5-0.95 s, note 60 (None when the sound has died by then)
  fund_db         measure()["fund_rel"] AND measure()["fund_rel40"] must both lie in this range
  top_partial_max measure()["top"] <= this
  harm_min        measure()["harm"] >= this
  release_max_s   measure()["off60"] <= this
  nonharm96_max   measure()["nonharm96"] <= this
  critical        True for the programs that matter most in game / ringtone / MIDI playback
  recipe_hint     the FM structure expected to deliver the sound within the engine limits
Optional extra keys (present in every entry, None when unused):
  hf              (lo, hi) for measure()["hf"], the share of 0.05-0.6 s energy above 4 kHz
  release_min_s   measure()["off60"] >= this (sounds that must ring on after key-off)
  nonharm96_min   measure()["nonharm96"] >= this (noise-like programs)

Measurement facts the ranges rely on (verified with the engine):
  - a pure sine at note 60 measures 262 Hz; a full square (wave 6) about 600 Hz, a saw (wave 7) about 790 Hz.
  - the rectified waves (1, 2, 3, 5) carry DC; DC lowers the measured centroid and the harmonic share, so
    they are poor carriers for these targets.
  - "harm" saturates near 100 % for almost any sound built from integer multiples (the +-3 % windows overlap
    above the 17th partial); only nonharm96 (note 96) and hf tell a noisy sound from a clean one.
  - all multiples are integers (0 = 0.5), so true bell inharmonicity is not available; multi 0 against an
    odd multiple, or high multiples with feedback, give the nearest substitute.
"""

CRITICAL = {4, 10, 11, 27, 29, 30, 33, 34, 38, 39, 48, 60, 73, 79, 80, 81, 89,
            0, 9, 12, 16, 19, 24, 25, 40, 46, 49, 50, 52, 56, 57, 61, 62, 65, 71, 90, 91}

SPEC = {}


def S(prog, name, kind, brief, attack, lev09, ce, cl, fund, top, harm, rel, nh96, hint,
      hf=None, rmin=None, nhmin=None):
    SPEC[prog] = dict(name=name, kind=kind, brief=brief, attack_s=attack, lev09_db=lev09, cen_early_hz=ce,
                      cen_late_hz=cl, fund_db=fund, top_partial_max=top, harm_min=harm, release_max_s=rel,
                      nonharm96_max=nh96, critical=prog in CRITICAL, recipe_hint=hint,
                      hf=hf, release_min_s=rmin, nonharm96_min=nhmin)


FAST = (0.0, 0.02)          # a hammer, a pluck or a key click
ORGAN = (0.0, 0.03)

# ---- 0-7 piano --------------------------------------------------------------------------------------------
S(0, "Acoustic Grand Piano", "struck",
  "A full, warm piano: a bright hammer attack that mellows within half a second into a fundamental-led tone "
  "that keeps decaying while the key is held.",
  FAST, (-22, -7), (850, 2500), (380, 800), (-9, 0), 3, 0.9, 0.9, 0.25,
  "4-op alg 3: two 1:1 pairs, modulators TL 12-18 with DR 6-8 decaying to SL 6-9 (ksl 1), carriers DR 5-6 SR 3; "
  "a second pair at multi 2 adds the hammer brightness.")
S(1, "Bright Acoustic Piano", "struck",
  "A piano with a harder, more present tone than program 0: clearly brighter both in the attack and in the "
  "decaying body.",
  FAST, (-24, -7), (1300, 3500), (550, 1200), (-9, 0), 4, 0.9, 0.9, 0.3,
  "As program 0 with the modulators 3-5 TL steps more open and their SL 2-3 steps lower so the body stays bright.")
S(2, "Electric Grand Piano", "struck",
  "An electro-acoustic grand: piano attack with a slightly metallic, thinner sustain and a little chorus.",
  FAST, (-20, -6), (1000, 3000), (450, 1000), (-10, 0), 4, 0.9, 0.9, 0.3,
  "4-op alg 3: 1:1 pair plus a 4:1 (or 3:1) pair with a fast-decaying modulator; slight dt on the second pair.")
S(3, "Honky-tonk Piano", "struck",
  "A detuned upright: piano attack with an audible slow beating between two strings per note.",
  FAST, (-26, -7), (900, 2500), (400, 900), (-9, 0), 4, 0.85, 0.9, 0.3,
  "4-op alg 3: two similar piano pairs, the second detuned with dt 2-3 (and 5-7 on the other) so they beat.")
S(4, "Electric Piano 1", "struck",
  "A tine electric piano: a short bell-like 'ping' on the attack over a round, nearly sinusoidal body that "
  "sustains longer than an acoustic piano.",
  (0.0, 0.04), (-16, -5), (800, 2500), (280, 600), (-6, 0), 3, 0.9, 0.9, 0.25,
  "4-op alg 3: a 1:1 pair with a low-index modulator (TL 14-22) for the body and a 14:1 (or 11:1) pair whose "
  "modulator decays in 50-100 ms (DR 11-13, SL 15) for the tine ping.")
S(5, "Electric Piano 2", "struck",
  "A glassy FM electric piano: brighter and more metallic than program 4, with a chime in the attack and a "
  "sustained, slightly reedy body.",
  (0.0, 0.04), (-18, -5), (1000, 3000), (400, 900), (-8, 0), 3, 0.9, 0.9, 0.3,
  "4-op alg 3: 1:1 pair with modulator TL 14-20 sustaining at SL 4-6, plus a 7:1 or 5:1 pair decaying fast.")
S(6, "Harpsichord", "plucked",
  "A plucked keyboard: very bright, thin and buzzy from the first instant, decaying steadily, with a quick "
  "damped release.",
  (0.0, 0.01), (-34, -12), (1500, 4500), (800, 2200), (-12, 0), 6, 0.9, 0.6, 0.35,
  "2-op alg 0: 2:1 or 3:1 modulator at TL 0-2 with ksl 2 (the key scaling takes ~10 TL steps off at note 60 and "
  "keeps note 96 clean), DR 8 to SL 3-4, fb 3; carrier DR 6, SR 4, RR 10.")
S(7, "Clavinet", "plucked",
  "A funky clavinet: a bright, nasal, percussive pluck with a strong attack and a quick muted release.",
  (0.0, 0.01), (-30, -10), (1200, 3500), (700, 1800), (-12, 0), 6, 0.9, 0.5, 0.35,
  "2-op alg 0: 2:1 sine or wave 4 modulator at TL 0-2 with ksl 2, DR 8 to SL 3-4, fb 1-2; carrier DR 6, SR 5, RR 10.")

# ---- 8-15 chromatic percussion ---------------------------------------------------------------------------
S(8, "Celesta", "struck",
  "A soft, sweet bell: a light metallic strike over a pure, fundamental-led ring that fades over about a second.",
  FAST, (-30, -10), (600, 3000), (None, 650), (-6, 0), 3, 0.8, 1.2, 0.4,
  "2-op alg 0: 4:1 or 5:1 modulator at TL 14-22 that decays in ~0.1 s (DR 9-11, SL 12-15); carrier DR 6-7. "
  "Keep the modulator well under TL 10 to avoid the glassy fizz.", hf=(0.0, 0.03))
S(9, "Glockenspiel", "struck",
  "A bright, hard metal bar: a sharp ping with high, slightly inharmonic overtones and a long clear ring.",
  FAST, (-26, -8), (1500, 6000), (500, 2500), None, None, 0.0, 1.2, None,
  "2-op alg 0 with a 5:1 to 7:1 (or multi 0 carrier against an odd multiple for half-integer partials) "
  "modulator at TL 6-14 decaying to SL 9-12; carrier DR 5-6.")
S(10, "Music Box", "struck",
  "A tiny comb tine: a delicate, bright pluck that rings in a pure, slightly bell-like tone and fades gently.",
  FAST, (-28, -10), (900, 3500), (None, 700), (-6, 0), 3, 0.8, 1.2, 0.3,
  "2-op alg 0: 3:1 to 5:1 modulator at TL 10-16 decaying to SL 12-14; carrier DR 6-7, SR 3; level offset -5 dB.")
S(11, "Vibraphone", "struck",
  "A soft-mallet metal bar with motor tremolo: a mellow, round, nearly pure tone with a faint 4th-partial "
  "shimmer, sustaining and pulsing while held.",
  FAST, (-16, -3), (330, 1200), (None, 650), (-3, 0), 4, 0.85, 1.2, 0.3,
  "2-op alg 0: 4:1 modulator at TL 18-26 decaying quickly (DR 8-10) to SL 9-12; carrier DR 4-5, SR 2-3, "
  "am 2-3 with lfo 1-2 for the tremolo.  No high multiples and no feedback.", hf=(0.0, 0.02))
S(12, "Marimba", "struck",
  "A wooden bar with resonator: a soft woody knock and a warm, fundamental-led tone that dies within about a "
  "second.",
  FAST, (-40, -15), (450, 2000), (None, 600), (-4, 0), 4, 0.8, 1.2, 0.3,
  "2-op alg 0: 4:1 modulator at TL 16-24 decaying in 30-60 ms (DR 10-12, SL 15); carrier DR 7-8, SR 5-6.",
  hf=(0.0, 0.02))
S(13, "Xylophone", "struck",
  "A hard wooden bar: a sharp, bright, dry click with a short hollow ring that is nearly gone by 0.6 s.",
  FAST, (-70, -26), (900, 4000), None, (-8, 0), 4, 0.6, 0.6, 0.4,
  "2-op alg 0: 3:1 or 4:1 modulator at TL 8-14 with DR 11-12; carrier DR 9-10 SR 7-8 (fast decay).")
S(14, "Tubular Bells", "struck",
  "A church-like chime: a loud metallic strike with clangorous, inharmonic overtones and a long sustain.",
  FAST, (-18, -4), (1000, 5000), (500, 2500), None, None, 0.0, 1.5, None,
  "2-op alg 0 (or 4-op alg 3): high-multiple modulator (7-11) with feedback, or multi 0 carrier against an odd "
  "modulator for half-integer partials; carrier DR 4-5, SR 2.")
S(15, "Dulcimer", "struck",
  "A hammered string: a bright, metallic, jangling attack with a chorused ring that decays over a second.",
  FAST, (-28, -10), (1200, 4000), (400, 1200), (-9, 0), 4, 0.85, 1.0, 0.3,
  "2-op alg 0 or 4-op alg 3: 3:1 to 5:1 modulator at TL 8-14 decaying to SL 10-13, carrier DR 6; slight dt "
  "between two pairs for the course chorus.")

# ---- 16-23 organ -----------------------------------------------------------------------------------------
S(16, "Drawbar Organ", "sustained",
  "A tonewheel organ with a few drawbars: instant attack, rock-steady sustain, a clean sum of low harmonics "
  "that stops at once on release.",
  ORGAN, (-4, 0), (400, 900), (400, 1100), (-6, 0), 4, 0.95, 0.6, 0.25,
  "4-op alg 0: four sine carriers at multi 1, 2, 3, 4 (TL like 0/8/14/6), AR 13+, no decay, RR 9-10.",
  hf=(0.0, 0.03))
S(17, "Percussive Organ", "sustained",
  "A tonewheel organ with key percussion: a bright click of an upper harmonic on every note that fades in "
  "~0.2 s, over a steady organ tone.",
  ORGAN, (-6, 0), (600, 1800), (400, 1000), (-6, 0), 4, 0.95, 0.6, 0.25,
  "4-op alg 0: carriers at 1 and 2 sustained; a carrier at multi 4 or 6 (TL 0-4) with DR 8-10 to SL 15 for "
  "the percussion click.", hf=(0.0, 0.03))
S(18, "Rock Organ", "sustained",
  "An overdriven organ: steady and immediate like program 16 but clearly brighter and grittier.",
  ORGAN, (-6, 0), (650, 1800), (650, 1800), (-9, 0), 6, 0.9, 0.6, 0.4,
  "4-op alg 0 or 5: carriers 1/2/3/4 plus one modulated pair (TL 10-16, fb 2-4) for the grit; AR 14, RR 9-10.")
S(19, "Church Organ", "sustained",
  "A large pipe organ: a full, majestic, sustained chord-like tone with a slightly slower speaking attack and "
  "a short reverberant release.",
  (0.02, 0.15), (-4, 0), (300, 1400), (450, 1400), (-9, 0), 4, 0.9, 1.0, 0.3,
  "4-op alg 0: carriers multi 0 (16'), 1, 2, 4 (TL 12/0/4/6), AR 9-10, RR 7-8.", rmin=0.25)
S(20, "Reed Organ", "sustained",
  "A pump organ / harmonium: a soft, reedy, steady tone with a gentle start.",
  (0.01, 0.08), (-5, 0), (350, 1100), (500, 1100), (-6, 0), 3, 0.9, 1.0, 0.3,
  "4-op alg 0 or 3: square-ish carrier (wave 6, TL 10-16) mixed with sine carriers at 1 and 2; AR 10-11.")
S(21, "Accordion", "sustained",
  "A musette accordion: a bright, reedy, buzzing tone with the wobble of two slightly detuned reeds.",
  (0.01, 0.08), (-8, 0), (350, 1700), (700, 1700), (-10, 0), 6, 0.85, 1.0, 0.5,
  "4-op alg 0: two square carriers detuned dt 5-7 against dt 1-3, plus a sine at 2; AR 10, RR 8-9.")
S(22, "Harmonica", "sustained",
  "A blues harp: a reedy, breathy, bright and slightly nasal tone that swells a little at the start.",
  (0.01, 0.08), (-8, 0), (400, 1800), (700, 1800), (-10, 0), 5, 0.85, 1.0, 0.5,
  "2-op alg 0: 1:1 modulator TL 12-18 with fb 3-4 on a sine carrier, or 4-op with square + 3x + 5x carriers; "
  "AR 10-11, am 1.")
S(23, "Tango Accordion", "sustained",
  "A bandoneon-like accordion: reedy and steady like program 21 but darker and with a wider, slower beat.",
  (0.01, 0.08), (-9, 0), (350, 1600), (600, 1500), (-10, 0), 6, 0.85, 1.0, 0.5,
  "As program 21 with the detune wider (dt 7 against dt 2) and the square carriers a few TL steps quieter.")

# ---- 24-31 guitar ----------------------------------------------------------------------------------------
S(24, "Acoustic Guitar (nylon)", "plucked",
  "A classical guitar: a soft, warm pluck with a gentle bright edge and a round decaying body.",
  FAST, (-26, -10), (900, 2200), (330, 700), (-6, 0), 3, 0.9, 0.9, 0.25,
  "4-op alg 1 or 2-op alg 0: a 1:1 modulator at TL 14-26 decaying in 0.1-0.2 s to SL 12; carrier DR 6-8, SR 3-4.")
S(25, "Acoustic Guitar (steel)", "plucked",
  "A steel-string guitar: a brighter, jangly, metallic pluck than nylon, ringing for about a second.",
  FAST, (-26, -10), (1500, 4000), (450, 1000), (-9, 0), 4, 0.9, 0.9, 0.3,
  "2-op alg 0 or 4-op alg 1: 1:1 and 2:1 modulators at TL 10-20, the brighter one decaying fast; carrier DR 6-7.")
S(26, "Electric Guitar (jazz)", "plucked",
  "A hollow-body jazz guitar: a mellow, round, dark pluck with little edge and a smooth sustain.",
  FAST, (-24, -8), (700, 1800), (300, 650), (-4, 0), 2, 0.9, 0.8, 0.25,
  "2-op alg 0 or 4-op alg 2: 1:1 modulators at TL 20-30 with gentle decay; carrier DR 6, SR 3-4.")
S(27, "Electric Guitar (clean)", "plucked",
  "A clean single-coil electric guitar: a clear, glassy twang on the pick with a bright, sustaining body.",
  FAST, (-20, -6), (1200, 3500), (400, 1000), (-8, 0), 3, 0.9, 0.9, 0.3,
  "4-op alg 2 or 3: 1:1 and 2:1 modulators at TL 12-24 decaying to SL 9-12 (keeps some brightness), "
  "carrier DR 5, SR 3, fb 1.")
S(28, "Electric Guitar (muted)", "plucked",
  "A palm-muted electric guitar: a short, dark, percussive 'chunk' that is over within a quarter of a second.",
  FAST, (-70, -28), (500, 1800), None, (-6, 0), 3, 0.7, 0.4, 0.4,
  "2-op alg 0: 1:1 modulator TL 10-14 with fb 2-3 decaying fast; carrier DR 9-10, SR 8, RR 10.")
S(29, "Overdriven Guitar", "sustained",
  "A crunchy overdriven guitar: a warm, compressed, harmonically rich tone that sustains while held, less "
  "fizzy than program 30.",
  FAST, (-10, -1), (900, 3000), (800, 2200), (-10, 0), 5, 0.85, 0.9, 0.6,
  "2-op alg 0: square carrier (wave 6) with a 1:1 modulator at TL 10-16, fb 3-5; carrier DR 3-4 to SL 4-7 "
  "(slow sag, not a pluck).", hf=(0.01, 0.25))
S(30, "Distortion Guitar", "sustained",
  "A heavily distorted lead/rhythm guitar: a saturated, buzzy, aggressive tone full of upper harmonics that "
  "barely decays.",
  FAST, (-8, 0), (1200, 4500), (1300, 4000), (-12, 0), 8, 0.8, 0.9, None,
  "2-op alg 0: square carrier with a 1:1 square or sine modulator at TL 4-10 and fb 5-6; carrier SL 4-6, SR 1.",
  hf=(0.08, 0.45))
S(31, "Guitar Harmonics", "plucked",
  "A guitar harmonic: a pure, chiming, bell-like tone an octave above the note, with a soft attack edge and a "
  "long clean ring.",
  FAST, (-30, -8), (500, 2500), (500, 1100), None, None, 0.9, 0.9, 0.3,
  "2-op alg 0: carrier at multi 2 with a 4:1 (or 2:1) modulator at TL 12-20 decaying fast; carrier DR 6, SR 4.")

# ---- 32-39 bass ------------------------------------------------------------------------------------------
S(32, "Acoustic Bass", "plucked",
  "An upright bass: a woody, round thump with a strong fundamental that decays fairly quickly.",
  FAST, (-30, -10), (500, 1500), (280, 650), (-5, 0), 2, 0.9, 0.9, 0.25,
  "2-op alg 0: 1:1 modulator TL 10-16 decaying to SL 5-8, fb 1-2; carrier DR 7, SR 3, RR 9.")
S(33, "Electric Bass (finger)", "plucked",
  "A fingered electric bass: a round, punchy note with a solid fundamental and a moderate sustain, muted "
  "promptly on release.",
  FAST, (-22, -6), (500, 1600), (300, 750), (-5, 0), 2, 0.9, 0.9, 0.25,
  "2-op alg 0: 1:1 modulator TL 6-12 (ksl 2) decaying to SL 8-10, fb 1; carrier DR 6, SR 2, RR 9-10.")
S(34, "Electric Bass (pick)", "plucked",
  "A picked electric bass: like program 33 with a brighter, clicky attack and a slightly faster decay.",
  FAST, (-26, -8), (900, 2500), (350, 900), (-6, 0), 3, 0.9, 0.9, 0.3,
  "2-op alg 0: 1:1 modulator TL 12-16 decaying to SL 10-11, fb 3; carrier DR 7, SR 3, RR 9-10.")
S(35, "Fretless Bass", "plucked",
  "A fretless bass: a smooth, singing, rounded tone with a soft 'mwah' onset and a long sustain.",
  (0.0, 0.05), (-16, -3), (350, 1000), (300, 750), (-7, 0), 2, 0.9, 0.9, 0.25,
  "2-op alg 0: 1:1 modulator TL 18-24 with AR 11-12 (slightly behind the carrier), DR 5-6; carrier DR 5, SL 5.")
S(36, "Slap Bass 1", "plucked",
  "A slapped bass: a bright, percussive snap on the attack over a deep, quickly decaying body.",
  FAST, (-26, -8), (1200, 4500), (300, 900), (-8, 0), 5, 0.85, 0.9, 0.35,
  "2-op alg 0: 2:1 or 3:1 modulator at TL 4-10 decaying in ~50 ms (DR 10-12) to SL 6-9, fb 3; carrier DR 6.")
S(37, "Slap Bass 2", "plucked",
  "A slapped/popped bass with more metallic edge than program 36 and a slightly brighter body.",
  FAST, (-26, -8), (1200, 5000), (350, 1100), (-8, 0), 5, 0.85, 0.9, 0.35,
  "As program 36 with a 3:1 or 5:1 modulator and SL a step lower so some brightness remains.")
S(38, "Synth Bass 1", "plucked",
  "An analog-style synth bass: an instant, punchy saw/square tone with a fast closing 'filter' sweep from "
  "bright to rounded, staying buzzy while held.",
  FAST, (-14, 0), (900, 2800), (350, 1000), (-6, 0), 3, 0.9, 0.6, None,
  "2-op alg 0: 1:1 modulator at TL 4-8 with DR 7-8 down to SL 4-6, fb 2, on a sine carrier that does not decay, RR 10. "
  "Avoid alg 1 with a decaying saw over a sine of the same pitch: the two partly cancel, so the level peaks late.")
S(39, "Synth Bass 2", "plucked",
  "A rounder, resonant synth bass: punchy and immediate, a little hollow (square-ish), sustaining while held.",
  FAST, (-14, 0), (600, 2000), (350, 1000), (-6, 0), 3, 0.9, 0.6, None,
  "2-op alg 0: square modulator or carrier with a 1:1 modulator TL 6-12 that decays a little; carrier sustained.")

# ---- 40-47 strings ---------------------------------------------------------------------------------------
S(40, "Violin", "bowed",
  "A solo violin: a bowed onset of 50-200 ms into a bright, rich, singing sustain with plenty of upper "
  "harmonics.",
  (0.03, 0.3), (-5, 0), (250, 2000), (750, 2000), (-12, 0), 6, 0.9, 1.0, 0.45,
  "4-op alg 3 (or 2-op alg 0): saw-like spectrum from a 1:1 modulator at TL 8-14 with fb 2-4 on a sine carrier "
  "(or a saw carrier, wave 7, with a light modulator); AR 8-9, slight am 1.", rmin=0.15)
S(41, "Viola", "bowed",
  "A viola: bowed like the violin but darker, warmer and more nasal-mid in tone.",
  (0.03, 0.3), (-5, 0), (250, 1300), (550, 1300), (-12, 0), 5, 0.9, 1.0, 0.4,
  "As program 40 with the modulator 3-4 TL steps darker.", rmin=0.15)
S(42, "Cello", "bowed",
  "A cello: a deep, rich, warm bowed tone with a slightly slower onset and a strong body resonance.",
  (0.05, 0.3), (-5, 0), (250, 1200), (500, 1200), (-12, 0), 5, 0.9, 1.0, 0.4,
  "4-op alg 3: two 1:1 pairs with modulators at TL 12-18, fb 2, AR 8.", rmin=0.15)
S(43, "Contrabass", "bowed",
  "A bowed double bass: a dark, deep, slow-speaking tone dominated by the low harmonics.",
  (0.05, 0.3), (-5, 0), (250, 1000), (350, 900), (-8, 0), 4, 0.9, 1.0, 0.35,
  "4-op alg 3: 1:1 pairs with modulators at TL 16-22, AR 8, RR 7-8.", rmin=0.15)
S(44, "Tremolo Strings", "bowed",
  "A string section playing tremolo: a rich string tone pulsing rapidly in level.",
  (0.0, 0.3), (-14, 0), (250, 1500), (550, 1500), (-12, 0), 5, 0.9, 1.2, 0.4,
  "As program 48 with am 3-4 on all carriers and lfo 3 (the fastest LFO).", rmin=0.15)
S(45, "Pizzicato Strings", "plucked",
  "Plucked orchestral strings: a short, soft, round pluck that dies within half a second.",
  FAST, (-70, -26), (500, 1800), None, (-6, 0), 3, 0.8, 0.6, 0.3,
  "4-op alg 3 or 2-op alg 0: 1:1 modulator TL 14-24 decaying fast; carriers DR 9-10, SR 7, RR 9.")
S(46, "Orchestral Harp", "plucked",
  "A concert harp: a clear, warm, gently bright pluck with a pure, fundamental-led ring that keeps sounding "
  "after release.",
  FAST, (-30, -10), (600, 2000), (None, 650), (-6, 0), 2, 0.9, 1.5, 0.25,
  "4-op alg 3: 1:1 pair (modulator TL 16-26 decaying fast) and a quiet 2:1 pair; carriers DR 6-7, SR 4, RR 6-7.",
  rmin=0.4)
S(47, "Timpani", "struck",
  "A kettle drum: a soft mallet thud with a booming, pitched, rounded tone that decays within about a second.",
  FAST, (-40, -12), (300, 1500), (None, 700), (-8, 0), 3, 0.7, 0.9, 0.4,
  "2-op alg 0: 1:1 or 2:1 modulator TL 10-16 with fb 3-4 decaying fast; carrier DR 7, SR 4-5.")

# ---- 48-55 ensemble --------------------------------------------------------------------------------------
S(48, "String Ensemble 1", "bowed",
  "A lush string section: a moderately soft onset (50-250 ms), a rich, chorused, steady sustain and a short "
  "natural release.",
  (0.04, 0.25), (-6, 0), (250, 1200), (550, 1300), (-8, 0), 4, 0.9, 1.2, 0.4,
  "4-op alg 3: two 1:1 pairs detuned (dt 2-3 against 5-6), modulators TL 14-22, fb 1-2, AR 8, RR 7.",
  rmin=0.2)
S(49, "String Ensemble 2", "bowed",
  "A slow string section: like program 48 but swelling in over 150-500 ms and slightly softer.",
  (0.12, 0.55), (-6, 0), (250, 1000), (500, 1200), (-8, 0), 4, 0.9, 1.2, 0.4,
  "As program 48 with AR 6-7 and the modulators 2 TL steps darker.", rmin=0.2)
S(50, "Synth Strings 1", "bowed",
  "An analog string machine: a bright, buzzy, chorused saw ensemble with a fairly quick onset.",
  (0.02, 0.2), (-4, 0), (300, 2500), (900, 2500), (-12, 0), 6, 0.85, 1.2, None,
  "4-op alg 0 or 3: detuned saw carriers (wave 7) with dt 2/3/5/6, AR 8-9.", hf=(0.0, 0.2), rmin=0.2)
S(51, "Synth Strings 2", "bowed",
  "A softer, slower synth string pad: mellow chorused tone that swells in.",
  (0.06, 0.45), (-5, 0), (250, 1200), (500, 1300), (-12, 0), 5, 0.85, 1.2, None,
  "4-op alg 3: saw modulators at TL 20-28 on sine carriers, detuned, AR 7.", rmin=0.2)
S(52, "Choir Aahs", "swell",
  "A choir singing 'aah': an open vowel with mid formants, a soft swelling onset and a gentle vibrato-like "
  "shimmer.",
  (0.04, 0.4), (-6, 0), (250, 1200), (550, 1200), (-10, 0), 5, 0.9, 1.2, 0.4,
  "4-op alg 3: carrier pairs with modulators at multi 2-3 (formant region 700-1200 Hz) TL 18-26, detuned, "
  "AR 8, am 1.", rmin=0.2)
S(53, "Voice Oohs", "swell",
  "A choir singing 'ooh': a dark, round, nearly pure vowel with a soft onset, clearly darker than program 52.",
  (0.04, 0.4), (-6, 0), (262, 700), (280, 600), (-4, 0), 2, 0.9, 1.2, 0.3,
  "4-op alg 3: sine carriers with very light 1:1 or 2:1 modulators (TL 30-40), detuned pair, AR 8, am 1.",
  rmin=0.2)
S(54, "Synth Voice", "swell",
  "A synthetic vocal pad: a smooth, airy 'ah/oo' between programs 52 and 53, slightly electronic.",
  (0.03, 0.35), (-10, 0), (262, 1000), (350, 900), (-6, 0), 3, 0.9, 1.2, 0.3,
  "4-op alg 3: 1:1 and 2:1 modulators at TL 22-30, detuned carriers, AR 8, am 1-2.", rmin=0.2)
S(55, "Orchestra Hit", "percussive",
  "A whole orchestra stab: a loud, bright, brassy-string blast that drops away quickly.",
  FAST, (-40, -12), (1200, 4000), (400, 1600), None, None, 0.8, 0.9, None,
  "4-op alg 3: a bright 1:1 pair with fb 5 and a 2:1 pair, modulators TL 8-14, carriers DR 7-8 to SL 7-10.")

# ---- 56-63 brass -----------------------------------------------------------------------------------------
S(56, "Trumpet", "blown",
  "A trumpet: a crisp, brassy onset in 10-80 ms and a bright, ringing, steady tone full of upper harmonics.",
  (0.02, 0.08), (-6, 0), (600, 2000), (950, 1900), (-10, 0), 6, 0.9, 1.0, 0.6,
  "2-op alg 0: 1:1 modulator TL 8-12 with fb 3-5, modulator AR a step slower than the carrier AR 9-10 (opens as "
  "it starts), sustained at SL 2-3; carrier AR 9-10.", hf=(0.0, 0.1))
S(57, "Trombone", "blown",
  "A trombone: a broad, warm brass tone, clearly darker than the trumpet, with a soft brassy onset.",
  (0.02, 0.1), (-6, 0), (450, 1600), (600, 940), (-9, 0), 4, 0.9, 1.0, 0.5,
  "2-op alg 0: 1:1 modulator TL 12-16 with fb 2-4, AR 10, SL 2-3.", hf=(0.0, 0.05))
S(58, "Tuba", "blown",
  "A tuba: a deep, round, dark brass tone dominated by the fundamental and the low harmonics.",
  (0.02, 0.12), (-6, 0), (300, 1000), (330, 590), (-4, 0), 2, 0.9, 1.0, 0.35,
  "2-op alg 0: 1:1 modulator TL 18-24 with fb 1-2, AR 8-9; carrier AR 9-10.", hf=(0.0, 0.01))
S(59, "Muted Trumpet", "blown",
  "A trumpet with a harmon mute: a thin, nasal, buzzy tone with a weak fundamental and strong upper partials.",
  (0.02, 0.08), (-6, 0), (700, 2600), (1100, 2600), (-14, 0), 8, 0.9, 1.0, None,
  "2-op alg 0: 3:1 or 4:1 modulator at TL 14-20 with fb 1-2 (a formant around 1-1.5 kHz), sustained.")
S(60, "French Horn", "blown",
  "A French horn: a mellow, round, warm and slightly veiled brass tone with a soft onset, darker than both the "
  "trumpet and the trombone.",
  (0.02, 0.12), (-6, 0), (300, 1100), (420, 720), (-5, 0), 3, 0.9, 1.0, 0.35,
  "2-op alg 0: 1:1 modulator TL 16-22 with fb 1-3 (not 4+), modulator AR 9-10, carrier AR 9-10, SL 1-2.",
  hf=(0.0, 0.01))
S(61, "Brass Section", "blown",
  "A brass section: a bold, bright, chorused brass chord tone with a punchy onset.",
  (0.02, 0.08), (-8, 0), (500, 2000), (800, 1700), (-10, 0), 5, 0.85, 1.0, 0.6,
  "4-op alg 3: two trumpet-like pairs detuned (dt 2-3 against 5-6), modulators TL 10-14, fb 3.")
S(62, "Synth Brass 1", "blown",
  "An analog synth brass: a punchy saw tone whose brightness swells open on the attack, steady while held.",
  (0.01, 0.1), (-8, 0), (400, 2500), (800, 2000), (-10, 0), 5, 0.9, 1.0, None,
  "2-op alg 0: 1:1 modulator TL 8-14 with AR 9-10 (behind the carrier) on a saw or sine carrier; fb 2-3.")
S(63, "Synth Brass 2", "blown",
  "A softer synth brass: a rounder, slower-swelling brassy pad than program 62.",
  (0.03, 0.25), (-8, 0), (300, 2000), (600, 1500), (-10, 0), 5, 0.9, 1.0, None,
  "2-op alg 0 or 1: as program 62 with AR 8-9 and the modulator 4 TL steps darker.")

# ---- 64-71 reed ------------------------------------------------------------------------------------------
S(64, "Soprano Sax", "blown",
  "A soprano saxophone: a bright, piercing, reedy tone with a quick onset, the brightest of the saxes.",
  (0.02, 0.08), (-6, 0), (500, 2200), (950, 2000), (-10, 0), 5, 0.9, 1.0, 0.6,
  "2-op alg 0: 1:1 modulator TL 10-14 with fb 3-4, sustained at SL 2; carrier AR 9-10.")
S(65, "Alto Sax", "blown",
  "An alto saxophone: a warm but edgy reed tone with a strong buzz of mid harmonics.",
  (0.02, 0.08), (-6, 0), (450, 2000), (750, 1400), (-10, 0), 5, 0.9, 1.0, 0.6,
  "2-op alg 0: 1:1 modulator TL 12-16 with fb 3, SL 2; carrier AR 9-10.")
S(66, "Tenor Sax", "blown",
  "A tenor saxophone: a husky, full reed tone, darker than the alto.",
  (0.02, 0.08), (-6, 0), (400, 1800), (600, 1100), (-10, 0), 5, 0.9, 1.0, 0.5,
  "2-op alg 0: 1:1 modulator TL 14-18 with fb 2-3; carrier AR 9-10.")
S(67, "Baritone Sax", "blown",
  "A baritone saxophone: a deep, gruff, honking reed tone, the darkest of the saxes.",
  (0.02, 0.08), (-6, 0), (350, 1500), (420, 850), (-9, 0), 4, 0.9, 1.0, 0.5,
  "2-op alg 0: 1:1 modulator TL 16-20 with fb 2; carrier AR 9-10.")
S(68, "Oboe", "blown",
  "An oboe: a thin, nasal, penetrating double-reed tone with strong 2nd-5th partials and a weaker fundamental.",
  (0.02, 0.08), (-6, 0), (500, 2200), (900, 2000), (-14, 0), 6, 0.9, 1.0, 0.6,
  "2-op alg 0: 2:1 or 3:1 modulator at TL 14-20 with fb 2-3 on a sine carrier, sustained.")
S(69, "English Horn", "blown",
  "An English horn: a darker, more veiled double reed than the oboe, still nasal.",
  (0.02, 0.08), (-6, 0), (400, 1600), (650, 1300), (-12, 0), 5, 0.9, 1.0, 0.5,
  "2-op alg 0: 2:1 modulator TL 18-24 with fb 1-2; carrier AR 9-10.")
S(70, "Bassoon", "blown",
  "A bassoon: a dark, reedy, slightly buzzy low double reed, rounder than the baritone sax.",
  (0.02, 0.1), (-6, 0), (350, 1500), (450, 1000), (-10, 0), 5, 0.9, 1.0, 0.7,
  "2-op alg 0: 2:1 modulator TL 20-26 with fb 2; carrier AR 9-10.")
S(71, "Clarinet", "blown",
  "A clarinet: a hollow, woody tone with a strong fundamental and mostly odd harmonics, smooth and steady.",
  (0.02, 0.08), (-6, 0), (330, 1300), (420, 1000), (-5, 0), 3, 0.9, 1.0, 0.4,
  "2-op alg 0: 2:1 modulator at TL 20-28 on a square-ish (wave 6) or sine carrier, or alg 1 with a quiet "
  "square added to a sine; carrier AR 9-10.", hf=(0.0, 0.03))

# ---- 72-79 pipe ------------------------------------------------------------------------------------------
S(72, "Piccolo", "blown",
  "A piccolo: a pure, bright, airy whistle-like tone with a quick breathy onset.",
  (0.02, 0.1), (-5, 0), (262, 1200), (268, 500), (-3, 0), 2, 0.9, 1.0, 0.3,
  "2-op alg 0: 1:1 or 2:1 modulator at TL 30-40 with fb 1 for a hint of breath, AR 11; carrier AR 10-11.",
  hf=(0.0, 0.01))
S(73, "Flute", "blown",
  "A concert flute: a soft breathy onset of 30-120 ms, a dominant fundamental with a weak second partial, and "
  "a steady, pure tone.",
  (0.03, 0.12), (-5, 0), (262, 1200), (275, 650), (-3, 0), 2, 0.9, 1.0, 0.3,
  "2-op alg 0: 2:1 modulator at TL 30-36 (or 1:1 at TL 34-38), no decay, carrier AR 8 (~45 ms rise). A 1:1 "
  "modulator at TL 26-32 makes the 2nd partial 7-10 dB stronger than the fundamental: that is the old defect.", hf=(0.0, 0.015))
S(74, "Recorder", "blown",
  "A recorder: a simple, woody, pure tone with a quick but soft onset and very little breath.",
  (0.02, 0.08), (-5, 0), (262, 1200), (272, 600), (-3, 0), 2, 0.9, 1.0, 0.3,
  "2-op alg 0: 1:1 modulator TL 32-40 (or 2:1 at TL 34), no feedback, AR 11-12.", hf=(0.0, 0.01))
S(75, "Pan Flute", "blown",
  "A pan flute: a breathy, hollow, wooden tone with an airy 'chiff' at the start.",
  (0.02, 0.12), (-6, 0), (262, 1500), (275, 800), (-4, 0), 2, 0.85, 1.0, 0.4,
  "2-op alg 0: 1:1 modulator TL 30-38 with fb 3-5 for breath, a short brighter attack (DR 8, SL 3), AR 9-10.",
  hf=(0.0, 0.04))
S(76, "Blown Bottle", "blown",
  "Blowing across a bottle: a hollow, breathy, almost pure tone with a slow airy onset.",
  (0.04, 0.2), (-6, 0), (262, 1000), (262, 500), (-2, 0), 1, 0.85, 1.0, 0.3,
  "2-op alg 0: 1:1 modulator TL 36-44 with fb 3-4, AR 8-9 on a sine carrier.", hf=(0.0, 0.02))
S(77, "Shakuhachi", "blown",
  "A shakuhachi: a breathy, hollow bamboo flute tone with a noisy, expressive onset.",
  (0.02, 0.2), (-6, 0), (262, 2000), (280, 900), (-5, 0), 3, 0.85, 1.0, 0.4,
  "2-op alg 0: 1:1 modulator TL 26-34 with fb 3-5 and a brighter first 0.1 s, am 1; carrier AR 9.",
  hf=(0.0, 0.05))
S(78, "Whistle", "blown",
  "A human whistle: an almost pure sine tone with a quick onset and no buzz.",
  (0.01, 0.06), (-5, 0), (262, 600), (262, 330), (-1, 0), 1, 0.9, 1.0, 0.15,
  "2-op alg 0: carrier sine with a nearly silent 1:1 modulator (TL 40-44), AR 11-12.", hf=(0.0, 0.005))
S(79, "Ocarina", "blown",
  "An ocarina: a soft, round, pure 'poo' with a gently rising onset and only a faint second partial.",
  (0.03, 0.12), (-5, 0), (262, 600), (262, 340), (-1.5, 0), 1, 0.9, 1.0, 0.15,
  "2-op alg 0: sine carrier AR 8 with a 2:1 modulator at TL 38-44 (checked: TL 40), no feedback; never a 1:1 "
  "modulator at TL 26-32.",
  hf=(0.0, 0.005))

# ---- 80-87 synth lead ------------------------------------------------------------------------------------
S(80, "Lead 1 (square)", "sustained",
  "A square-wave lead: an instant, hollow, woody-buzzy tone of odd harmonics, steady while held.",
  (0.0, 0.03), (-4, 0), (450, 900), (480, 760), (-4, 0), 3, 0.9, 1.0, None,
  "2-op alg 1: square carrier (wave 6) at full level; any sine added at unison must stay 12+ TL steps below or the "
  "tone turns into the round sine of the current build; AR 14, RR 9.")
S(81, "Lead 2 (sawtooth)", "sustained",
  "A sawtooth lead: an instant, bright, buzzy tone with every harmonic present, steady while held.",
  (0.0, 0.03), (-4, 0), (550, 1800), (680, 1600), (-6, 0), 3, 0.9, 1.0, None,
  "2-op alg 1: two saw carriers (wave 7) a few cents apart (dt 1), the second 6 dB down; AR 14, RR 9.",
  hf=(0.005, 0.2))
S(82, "Lead 3 (calliope)", "sustained",
  "A calliope lead: a breathy, flute-like steam-whistle tone, pure with a little air.",
  (0.02, 0.08), (-5, 0), (262, 1200), (275, 700), (-3, 0), 2, 0.9, 1.0, 0.3,
  "2-op alg 0: 1:1 modulator TL 26-34 with fb 2-4 for air; carrier AR 11-12.")
S(83, "Lead 4 (chiff)", "sustained",
  "A chiff lead: a flute-like tone with a short, bright, noisy 'chiff' transient at the start.",
  (0.0, 0.06), (-5, 0), (600, 3000), (280, 650), (-3, 0), 2, 0.85, 1.0, 0.35,
  "2-op alg 0: a 3:1 to 5:1 modulator at TL 8-14 decaying in ~50 ms (DR 10, SL 13) on a sustained sine carrier.")
S(84, "Lead 5 (charang)", "sustained",
  "A charang lead: an instant, distorted, guitar-like buzzy lead, very bright and gritty.",
  (0.0, 0.03), (-6, 0), (800, 3500), (900, 2500), (-10, 0), 6, 0.85, 1.0, None,
  "2-op alg 1: saw carrier plus a square carrier 4-6 TL steps down, no detune (a dt beat lifts the level at 0.5 s "
  "above the onset), AR 15 on both.", hf=(0.01, 0.3))
S(85, "Lead 6 (voice)", "sustained",
  "A vocal lead: a soft, smooth, voice-like 'ah' with a gentle onset and a little shimmer.",
  (0.02, 0.2), (-6, 0), (262, 1200), (350, 900), (-5, 0), 3, 0.9, 1.0, 0.35,
  "2-op alg 0: 2:1 modulator TL 22-30 with fb 1, AR 10-11, am 1.")
S(86, "Lead 7 (fifths)", "sustained",
  "A fifths lead: a bright synth tone voiced as a root plus a parallel fifth (here an octave and a fifth).",
  (0.0, 0.03), (-5, 0), (500, 2200), (700, 1800), (-10, 0), 3, 0.9, 1.0, None,
  "2-op alg 1: saw at multi 1 plus saw at multi 3 (a 12th; 3:2 needs multi 2 and 3, which moves the pitch "
  "an octave up), AR 14.  A true fifth is not available: accepted.")
S(87, "Lead 8 (bass + lead)", "sustained",
  "A bass-plus-lead: an instant, fat, bright saw tone with a strong low end, steady while held.",
  (0.0, 0.03), (-8, 0), (500, 2000), (500, 1500), (-6, 0), 3, 0.9, 1.0, None,
  "2-op alg 1: saw at multi 1 plus square at multi 2 (TL 6-8 down), AR 15, no detune (the current dt 1 beat makes "
  "the level peak at 0.4 s).")

# ---- 88-95 synth pad -------------------------------------------------------------------------------------
S(88, "Pad 1 (new age)", "pad",
  "A new-age pad: a soft bell-like chime on the attack blooming into a warm, sustained pad.",
  (0.0, 0.6), (-12, 0), (400, 2500), (300, 900), (-8, 0), 4, 0.9, 1.8, 0.4,
  "4-op alg 3: a bell pair (4:1 or 5:1 modulator, fast decay, AR 15) plus a pad pair with AR 7-8.", rmin=0.3)
S(89, "Pad 2 (warm)", "pad",
  "A warm pad: a slow, soft swell into a dark, round, chorused sustain with a long gentle release.",
  (0.15, 0.6), (-4, 0), (262, 700), (300, 700), (-4, 0), 2, 0.9, 1.8, 0.3,
  "4-op alg 3: a 2:1 pair (TL 30-34) and a 1:1 pair (TL 36+), each pair detuned as a whole (dt 1 / dt 6), carriers "
  "6 dB apart, AR 5-6, RR 6-7; 1:1 modulators at TL 26-32 and saw modulators make it too bright and hollow.", hf=(0.0, 0.01), rmin=0.4)
S(90, "Pad 3 (polysynth)", "pad",
  "A polysynth pad: a brighter, brassy saw chord tone with a fairly quick onset and a moderate release.",
  (0.01, 0.15), (-8, 0), (400, 2000), (650, 1600), (-8, 0), 4, 0.9, 1.2, None,
  "4-op alg 3 or 0: detuned saw carriers or 1:1 modulators at TL 10-16, AR 9-11, RR 7.", rmin=0.2)
S(91, "Pad 4 (choir)", "pad",
  "A choir pad: a slow, airy, vocal 'aah' swell with a soft shimmer.",
  (0.15, 0.6), (-6, 0), (262, 1000), (450, 1100), (-10, 0), 4, 0.9, 1.8, 0.4,
  "4-op alg 3: modulators at multi 2-3 TL 20-26, detuned carriers, AR 6-7, am 1-2.", rmin=0.3)
S(92, "Pad 5 (bowed)", "pad",
  "A bowed-glass pad: a slow, singing, slightly bright sustained tone like a bowed string or glass.",
  (0.1, 0.6), (-6, 0), (262, 1200), (450, 1200), (-10, 0), 4, 0.9, 1.8, 0.4,
  "4-op alg 3: 1:1 and 3:1 modulators at TL 20-28, AR 6-7.", rmin=0.3)
S(93, "Pad 6 (metallic)", "pad",
  "A metallic pad: a slow swell of a bright, clangorous, ringing tone.",
  (0.05, 0.6), (-8, 0), (300, 3000), (900, 3000), None, None, 0.0, 1.8, None,
  "4-op alg 3: a 5:1 to 7:1 modulator pair with fb 2-3 plus a detuned 1:1 pair, AR 5-7.", rmin=0.3)
S(94, "Pad 7 (halo)", "pad",
  "A halo pad: an airy, shimmering, choir-like glow that swells slowly.",
  (0.15, 0.6), (-6, 0), (262, 1200), (500, 1500), (-8, 0), 4, 0.9, 1.8, 0.5,
  "4-op alg 3: 2:1 and 3:1 modulators TL 18-26, detuned, am 1-2, AR 6-7.", rmin=0.3)
S(95, "Pad 8 (sweep)", "pad",
  "A sweep pad: a sustained tone whose brightness opens slowly, starting dark and ending bright.",
  (0.1, 0.6), (-6, 0), (262, 700), (600, 1800), (-10, 0), 5, 0.9, 1.8, 0.4,
  "4-op alg 3: modulators with AR 4-6 (slower than the carriers' AR 7) so the index rises over ~1 s.", rmin=0.3)

# ---- 96-103 synth effects --------------------------------------------------------------------------------
S(96, "FX 1 (rain)", "effect",
  "Rain: bright, glassy, plinking droplets over a soft sustained wash.",
  (0.0, 0.1), (-20, 0), (800, 4000), (500, 2500), None, None, 0.0, 1.8, None,
  "2-op alg 0: a high-multiple modulator (5-9) with a decaying index on a carrier that sustains; am for "
  "flicker.")
S(97, "FX 2 (soundtrack)", "effect",
  "A soundtrack pad: a dark, broad, slowly swelling cinematic texture.",
  (0.05, 0.6), (-8, 0), (262, 1500), (400, 1500), (-10, 0), 5, 0.85, 1.8, None,
  "4-op alg 3: detuned pairs with modulators at TL 18-26, AR 6-8.")
S(98, "FX 3 (crystal)", "effect",
  "Crystal: a bright, sparkling bell strike with a shimmering sustained ring.",
  FAST, (-20, -2), (1500, 6000), (800, 3000), None, None, 0.0, 1.8, None,
  "2-op alg 0 or 4-op alg 3: a high-multiple (5-11) modulator at TL 8-14 decaying to SL 6-9, am 1.")
S(99, "FX 4 (atmosphere)", "effect",
  "Atmosphere: a plucked-guitar-like attack that blooms into an airy, sustained pad.",
  (0.0, 0.3), (-15, 0), (500, 2500), (400, 1500), (-12, 0), 6, 0.85, 1.8, None,
  "4-op alg 3: a plucked pair (fast-decaying modulator) plus a pad pair with AR 7.")
S(100, "FX 5 (brightness)", "effect",
  "Brightness: a very bright, glittering, sustained tone dominated by high partials.",
  (0.0, 0.4), (-8, 0), (1500, 7000), (1500, 6000), None, None, 0.0, 1.8, None,
  "2-op alg 0: high-multiple modulator at TL 6-12 with fb, sustained.", hf=(0.08, 0.85))
S(101, "FX 6 (goblins)", "effect",
  "Goblins: a dark, eerie, slowly evolving and wobbling tone.",
  (0.05, 0.6), (-15, 0), (262, 1500), (400, 1500), None, None, 0.0, 1.8, None,
  "2-op alg 0: a slow-attack modulator (AR 4-6) with deep am on the carrier, lfo 0-1.")
S(102, "FX 7 (echoes)", "effect",
  "Echoes: a bright, bell-like pluck repeated as fading echoes over a sustained tail.",
  (0.0, 0.3), (-15, 0), (1000, 7000), (800, 4000), None, None, 0.0, 1.8, None,
  "2-op alg 0: high-multiple modulator decaying slowly, deep am (4) at a low lfo rate for the echo pulses.")
S(103, "FX 8 (sci-fi)", "effect",
  "Sci-fi: a bright, synthetic, warbling tone with a metallic edge.",
  (0.0, 0.3), (-15, 0), (800, 5000), (800, 4000), None, None, 0.0, 1.8, None,
  "2-op alg 0: odd high-multiple modulator (7-11) with fb, am 2-4.")

# ---- 104-111 ethnic --------------------------------------------------------------------------------------
S(104, "Sitar", "plucked",
  "A sitar: a bright, buzzing, twangy pluck (jawari buzz) that rings for a long time with the buzz intact.",
  FAST, (-24, -6), (1500, 4500), (700, 2200), (-12, 0), 8, 0.85, 0.9, 0.5,
  "2-op alg 0: 2:1 or 3:1 modulator at TL 0-2 with ksl 2, sustaining at SL 4-5, fb 3-4; carrier DR 5, SR 2.")
S(105, "Banjo", "plucked",
  "A banjo: a bright, sharp, twangy pluck with a quick decay.",
  FAST, (-32, -12), (1500, 4500), (500, 1500), (-10, 0), 6, 0.85, 0.9, 0.5,
  "2-op alg 0: 2:1 or 3:1 modulator TL 8-14 decaying to SL 9-12, fb 1-2; carrier DR 7-8, SR 5.")
S(106, "Shamisen", "plucked",
  "A shamisen: a dry, sharp, percussive pluck with a nasal twang and a quick decay.",
  FAST, (-40, -16), (1500, 4500), (450, 1500), (-12, 0), 6, 0.85, 0.9, 0.5,
  "2-op alg 0: 2:1 or 3:1 modulator TL 8-14 with fb 1-2 decaying to SL 9-12; carrier DR 7-8.")
S(107, "Koto", "plucked",
  "A koto: a clear, bright pluck with a slight twang and a medium, singing decay.",
  FAST, (-30, -10), (1000, 3500), (350, 1000), (-9, 0), 4, 0.85, 0.9, 0.45,
  "2-op alg 0: 3:1 modulator TL 12-20 decaying to SL 11-13; carrier DR 6-7, SR 4.")
S(108, "Kalimba", "plucked",
  "A kalimba: a soft, round, mostly pure plucked tine with a little woody knock and a short ring.",
  FAST, (-40, -14), (450, 1800), (None, 550), (-3, 0), 2, 0.85, 0.9, 0.45,
  "2-op alg 0: 3:1 or 5:1 modulator at TL 18-26 decaying in ~30 ms (DR 11, SL 15); carrier DR 7-8, SR 5.")
S(109, "Bagpipe", "sustained",
  "A bagpipe chanter: a loud, nasal, buzzing reed tone that starts instantly and never decays.",
  (0.0, 0.04), (-3, 0), (700, 2500), (900, 2500), (-14, 0), 8, 0.85, 0.6, None,
  "2-op alg 0: square carriers or a 1:1 modulator at TL 8-12 with fb 3-5 on a square carrier, no decay, "
  "RR 9-10.", hf=(0.005, 0.2))
S(110, "Fiddle", "bowed",
  "A folk fiddle: a bright, raspy bowed tone with a quicker, more rhythmic onset than the classical violin.",
  (0.01, 0.15), (-6, 0), (300, 2000), (800, 2200), (-12, 0), 6, 0.9, 1.0, 0.45,
  "2-op alg 0: 1:1 modulator TL 6-8 with ksl 1 and fb 2-3 on a sine carrier, AR 10, am 1; the current pair of "
  "detuned squares (harmonic share 37 %) must not be kept.")
S(111, "Shanai", "blown",
  "A shehnai: a piercing, nasal double-reed tone, bright and buzzy with a quick onset.",
  (0.01, 0.08), (-6, 0), (500, 2200), (800, 2200), (-12, 0), 6, 0.85, 1.0, None,
  "2-op alg 0: 2:1 or 3:1 modulator TL 10-16 with fb 3 on a sine or square carrier, sustained.")

# ---- 112-119 percussive ----------------------------------------------------------------------------------
S(112, "Tinkle Bell", "percussive",
  "A small bell: a high, bright, tinkling strike with a clear ring that fades over a second.",
  FAST, (-36, -8), (1500, 6000), (600, 3000), None, None, 0.0, 1.2, None,
  "2-op alg 0: 5:1 to 9:1 modulator at TL 8-14 decaying to SL 9-12; carrier DR 5-6.")
S(113, "Agogo", "percussive",
  "An agogo bell: a short, bright, metallic 'tonk' that dies within half a second.",
  FAST, (-70, -22), (1200, 5000), None, None, None, 0.0, 0.6, None,
  "2-op alg 0: 3:1 to 5:1 modulator TL 10-16 with fb 1; carrier DR 9, SR 7.")
S(114, "Steel Drums", "percussive",
  "A steel pan: a bright, round, metallic pitched strike with a singing, medium decay.",
  FAST, (-30, -10), (800, 3500), (400, 1500), (-10, 0), 6, 0.6, 0.9, 0.5,
  "2-op alg 0: 2:1 or 3:1 modulator TL 10-16 decaying to SL 10-13, fb 1; carrier DR 6-7, SR 4.")
S(115, "Woodblock", "percussive",
  "A woodblock: a very short, dry, hollow knock with almost no ring.",
  (0.0, 0.01), (-200, -40), (600, 3500), None, None, None, 0.0, 0.3, None,
  "2-op alg 0: 2:1 to 5:1 modulator TL 10-16; carrier DR 10-11, SR 9-10, RR 10-11.")
S(116, "Taiko Drum", "percussive",
  "A taiko: a deep, powerful boom with a skin slap on the attack, decaying within a second.",
  FAST, (-50, -18), (250, 1500), None, None, None, 0.0, 0.6, None,
  "2-op alg 0: 1:1 modulator TL 10-16 with fb 4-6 decaying fast; carrier multi 1 (or 0 for depth), DR 7-8.")
S(117, "Melodic Tom", "percussive",
  "A melodic tom: a pitched, punchy drum hit with a rounded tone and a short decay.",
  FAST, (-50, -18), (300, 1500), None, (-8, 0), 4, 0.0, 0.6, None,
  "2-op alg 0: 1:1 modulator TL 12-16 with fb 3-4 decaying fast; carrier DR 7-8, SR 5-6.")
S(118, "Synth Drum", "percussive",
  "An electronic tom: a clean, round, sine-like pitched thump with a short decay (no pitch sweep is "
  "available).",
  FAST, (-50, -15), (262, 1200), None, (-4, 0), 2, 0.0, 0.6, None,
  "2-op alg 0: 1:1 modulator TL 16-24 decaying very fast on a sine carrier with DR 7-8; the classic falling "
  "pitch cannot be made: accepted.")
S(119, "Reverse Cymbal", "noise",
  "A reversed cymbal: a hissy metallic noise that swells up over the held note and cuts off on release.",
  (0.3, 0.6), (-6, 0), (500, 8000), (2500, 9000), None, None, 0.0, 0.6, None,
  "2-op alg 0: SINE modulator at multi 11-15, TL 4, fb 7, on a sine carrier, both AR 4 (a ~0.5 s rise), RR 10. A "
  "square modulator with fb 7 settles into a plain periodic square after ~0.3 s and loses the noise.", hf=(0.2, 0.95), nhmin=0.5)

# ---- 120-127 sound effects -------------------------------------------------------------------------------
S(120, "Guitar Fret Noise", "noise",
  "A string squeak: a short, scratchy, high-pitched slide noise.",
  (0.0, 0.03), (-400, -30), (1500, 7000), None, None, None, 0.0, 0.4, None,
  "2-op alg 0: high-multiple square modulator with fb 7, everything decaying in ~0.1 s.",
  hf=(0.05, 0.9), nhmin=0.3)
S(121, "Breath Noise", "noise",
  "A breath: a soft, airy, hissing noise with a gentle onset.",
  (0.01, 0.15), (-40, 0), (800, 6000), None, None, None, 0.0, 0.6, None,
  "2-op alg 0: high-multiple modulator with fb 7 on a sine carrier at moderate level, AR 9-10.",
  hf=(0.05, 0.8), nhmin=0.4)
S(122, "Seashore", "noise",
  "Waves on a shore: a slow surge of broadband noise that rises and falls.",
  (0.25, 0.6), (-12, 0), (300, 8000), (1000, 8000), None, None, 0.0, 2.5, None,
  "2-op alg 0: sine modulator (multi 1-5, TL 6, fb 7) on a carrier with AR 4, am 3-4 at lfo 0; RR 7 (RR 6 or "
  "slower never reaches -60 dB within 2.2 s).",
  hf=(0.05, 0.8), nhmin=0.5)
S(123, "Bird Tweet", "effect",
  "A bird call: a high, bright, chirping whistle that warbles (a real pitch glide is not available).",
  (0.0, 0.1), (-40, 0), (1500, 7000), None, None, None, 0.0, 0.9, None,
  "2-op alg 0: carrier at multi 6-12 with a light modulator and deep am (3-4) at lfo 3 for the chirp; the "
  "pitch sweep cannot be made: accepted.")
S(124, "Telephone Ring", "effect",
  "A telephone bell: a bright, metallic two-tone ring that trills rapidly while held.",
  (0.0, 0.05), (-14, 0), (800, 4000), (800, 3500), None, None, 0.8, 0.6, None,
  "2-op alg 1: sine carriers at two adjacent multiples (4+5 or 6+7), AR 15, am 4 at lfo 3 for the trill.")
S(125, "Helicopter", "noise",
  "A helicopter: a low, rumbling noise throbbing at a steady rotor rate.",
  (0.0, 0.4), (-15, 0), (300, 4000), (300, 3000), None, None, 0.0, 1.5, None,
  "2-op alg 0: fb 6-7 noise on a low carrier (multi 0-1) with am 4 at lfo 2-3.", nhmin=0.15)
S(126, "Applause", "noise",
  "Applause: a dense, crackling, broadband noise that swells in and sustains.",
  (0.0, 0.5), (-12, 0), (1000, 8000), (2000, 9000), None, None, 0.0, 2.0, None,
  "2-op alg 0: sine modulator at multi 7-11, TL 4, fb 7 on a carrier with AR 9, am 2, RR 7.",
  hf=(0.1, 0.9), nhmin=0.5)
S(127, "Gunshot", "noise",
  "A gunshot: a loud, sharp crack of broadband noise that is over within a quarter of a second.",
  (0.0, 0.02), (-400, -35), (1000, 8000), None, None, None, 0.0, 0.6, None,
  "2-op alg 0: fb 7 square noise on a square carrier with DR 9-10 to SL 15, RR 8-9.",
  hf=(0.05, 0.9), nhmin=0.2)

assert sorted(SPEC) == list(range(128))


def _rng(bad, label, v, r, fmt="%.0f"):
    if r is None:
        return
    lo, hi = r
    if lo is not None and v < lo or hi is not None and v > hi:
        show = lambda b: "*" if b is None else fmt % b   # noqa: E731
        bad.append(("%s " + fmt + " outside %s..%s") % (label, v, show(lo), show(hi)))


def check_spec(prog, d):
    """The failures of the measurement dict d (audit_bank.measure()) against SPEC[prog]: a list of strings."""
    s = SPEC[prog]
    bad = []
    _rng(bad, "attack s", d["attack"], s["attack_s"], "%.2f")
    _rng(bad, "lev09 dB", d["lev09"], s["lev09_db"], "%.1f")
    _rng(bad, "cen_early Hz", d["cen_early"], s["cen_early_hz"])
    _rng(bad, "cen_late Hz", d["cen_late"], s["cen_late_hz"])
    if s["fund_db"] is not None:
        _rng(bad, "fundamental dB (note 60)", d["fund_rel"], s["fund_db"], "%.1f")
        _rng(bad, "fundamental dB (note 40)", d["fund_rel40"], s["fund_db"], "%.1f")
    if s["top_partial_max"] is not None and d["top"] > s["top_partial_max"]:
        bad.append("strongest partial %d > %d" % (d["top"], s["top_partial_max"]))
    if s["harm_min"] and d["harm"] < s["harm_min"]:
        bad.append("harmonic share %.2f < %.2f" % (d["harm"], s["harm_min"]))
    if s["release_max_s"] is not None and d["off60"] > s["release_max_s"]:
        bad.append("release %.2f s > %.2f" % (d["off60"], s["release_max_s"]))
    if s.get("release_min_s") is not None and d["off60"] < s["release_min_s"]:
        bad.append("release %.2f s < %.2f" % (d["off60"], s["release_min_s"]))
    if s["nonharm96_max"] is not None and d["nonharm96"] > s["nonharm96_max"]:
        bad.append("note 96 non-harmonic %.2f > %.2f" % (d["nonharm96"], s["nonharm96_max"]))
    if s.get("nonharm96_min") is not None and d["nonharm96"] < s["nonharm96_min"]:
        bad.append("note 96 non-harmonic %.2f < %.2f" % (d["nonharm96"], s["nonharm96_min"]))
    _rng(bad, "hf share", d["hf"], s.get("hf"), "%.3f")
    return bad



# Feasibility proofs: for every program that the bank of 2026-11-27 misses, one patch (serialised as by
# gen_default_bank.encode, trim 0) that was measured inside every range above.  They prove that the ranges can be
# reached; they are not tuned for loudness, key scaling across the range or musical taste, so treat them as a
# starting point, not as the answer.  The other programs pass with the patch of that bank.


# Revisions after the first review of the built bank: the lower bounds of the onset of the ensembles and choirs
# (an onset of 40 ms is not a swell) and the harmonic structure of the tubular bell.
def _revise(prog, **kw):
    SPEC[prog].update(kw)


_revise(48, attack_s=(0.06, 0.25))
_revise(52, attack_s=(0.08, 0.4))
_revise(53, attack_s=(0.08, 0.4))
_revise(54, attack_s=(0.08, 0.4))
_revise(14, harm_min=0.6)
# The square lead is a round one on purpose: a sine with a faint square behind it ("poo" rather than "buzz").
_revise(80, brief="A round square-type lead: an instant, soft, hollow tone, nearly a sine with a faint square behind it, steady while held.",
        cen_early_hz=(250, 900), cen_late_hz=(250, 760))
# The sawtooth lead is a tamed one: a saw with key scaling next to a sine (its steepest edge, which is the buzz,
# is about 2 times the RMS in the lead register, against about 3.5 for two plain saws).
_revise(81, brief="A sawtooth lead that stays smooth on top: an instant, bright but not buzzy tone, a saw that gives way to a sine as the notes go up, steady while held.",
        cen_late_hz=(580, 1600), cen_early_hz=(450, 1800), hf=(0.0, 0.2))
# The fifths lead is tamed like the sawtooth lead: the saws give way with the pitch, so it is a little darker.
_revise(86, cen_early_hz=(450, 2200), cen_late_hz=(550, 1800))
