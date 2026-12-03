# SPDX-License-Identifier: MIT
"""What each General MIDI drum key of a kit should sound like, as ranges of the metrics of
tools/measure_drums.py (one hit per key at velocity 100, channel volume 100), plus the relations of a kit.

    import drum_spec, measure_drums
    m = measure_drums.measure("bank.mspf", 100, sorted(drum_spec.SPEC))
    fails = drum_spec.check_all(m)          # {key: [messages]}, [] = pass; key "kit" holds the KIT relations

Ranges are (lo, hi); None on either side = no bound; a metric absent from a spec = no requirement.

Design principles
  * No saturation.  The engine clips each key (173500 before the velocity and the drum gain of the profile); at the
    unity drum gain (drum_gain_q12 4096) and velocity 100 that clip comes out as a peak of about 25414.  peak_pre
    (the peak scaled back to the unity drum gain) above SAT_PEAK means the sample x key gain touched the clip.  A
    plateau baked into the sample (tanh, softclip) is caught by `flat` / `flat_run` (samples within 0.5 % of the
    peak in 0-150 ms).  A clean sine has a natural near-peak run of about 0.032 * 48000 / f0 samples (30 at 50 Hz,
    7 at 220 Hz), so the flat limits depend on the fundamental of the key.
  * No master limiting.  The output peak of a single hit at velocity 100 stays under MASTER_PEAK, so that the
    engine's master limiter (32000) does not duck the mix at every hit.  The drum gain of the profile may be raised
    to get a clean sample louder than the clip allows; this bound is what limits it.
  * Punch before loudness.  A hit keeps its transient: ab_db (0-10 ms over 30-100 ms) has a floor per instrument.
    A limiter or a raised tail that buys loudness by squashing the attack fails here (a hit with its transient
    has 6-14 dB, a squashed tom ~0-2 dB).
  * Levels are judged as heard, at the default drum gain of the library (4 times): lk_db is the K-weighted RMS of 0-100 ms, and the relations of the kit use it.  An
    unweighted RMS would count a long sub-bass tail as loud and a short transient (the snare) as quiet.  hp_db (150 Hz
    high-pass) stands for a small speaker: the bass drum must not vanish there.
  * Each instrument is judged on what the listener hears: onset (attack_ms, ab_db), pitch (f_early, f_late,
    f_mid, glide_mid), colour (cen_a, cen_b, band_*, hf), length (t20, t40), ends (end_db, l132_db).
  * end_db: a sample must not stop while it still sounds (the engine only adds a 2 ms ramp).  l132_db: the toms of
    a fill repeats a tom a sixteenth apart (132 ms at 114 BPM) and the engine chokes a same-key hit with a 2 ms fade; if
    the first hit is still loud then, the two hits fuse into one note and the cut is heard.
  * Note on the tool: cen_*, band_* and hf use a Hann window over 0-50 ms (0-300 ms for hf), so the first ~5 ms
    weigh almost nothing.  A 2-ms beater click is invisible to band_a_*; the click/knock must last 10-20 ms to count.
  * attack_ms is the time to 90 % of the sample peak.  On noise-like keys (open hat, cymbals) whose envelope is a
    plateau for tens of ms, the largest sample can come late (a crash can rise in 5 ms and still read attack_ms = 48), so
    those keys only get a loose bound that catches a real swell.
  * Keys stored at 12 kHz have nothing above 6 kHz: their band_a_8000 is ~-45 dB or less, hf is ~0.

Tom pitches.  The toms ring with a clear, steady pitch, so they are heard as notes.  The windows of f_mid below
(A3, F#3, D3, B2, F#2, each +-3 %, a quarter of a tone) are the notes of a D major chord set, so that a fill sits on
the chord of a song in D (a tom at B-flat 3 against an A chord makes a minor second).  The kit is shared by all
songs; the windows are a design choice for songs in D and no claim about other keys.
"""

SR_OUT = 48000
SAT_PEAK = 25160.0          # 99 % of the clip level as it comes out at velocity 100 with drum_gain_q12 4096
MASTER_PEAK = 31000.0       # under the engine's master limiter (32000) with a small margin

# the D-major tom notes (Hz) and the tolerance of the windows
TOM_NOTES = {50: 220.0, 48: 185.0, 47: 146.8, 45: 123.5, 41: 92.5}
TOM_TOL = 0.03


def _flat_limits(f0):
    """(flat, flat_run) allowed for a key whose fundamental is f0 Hz (None: noise / no fundamental)."""
    if not f0:
        return 6, 4
    run = int(0.032 * SR_OUT / f0 * 1.15) + 2
    return 2 * run + 2, run


def _key(name, prio, brief, f0=None, **ranges):
    flat, run = _flat_limits(f0)
    d = dict(name=name, priority=prio, brief=brief, peak_pre=(None, SAT_PEAK), peak=(None, MASTER_PEAK),
             flat=(None, flat), flat_run=(None, run), end_db=(None, -50.0 if prio == 1 else -40.0))
    d.update(ranges)
    return d


def _tom(name, prio, brief, key, rel, t20, t40):
    f = TOM_NOTES[key]
    return _key(name, prio, brief, f0=f,
                rel_bd_lk=rel, attack_ms=(None, 5), ab_db=(4.0, None), l132_db=(None, -12.0),
                t20=t20, t40=t40, f_mid=(round(f * (1 - TOM_TOL), 1), round(f * (1 + TOM_TOL), 1)),
                glide_mid=(0.97, 1.06), band_a_2000=(-30, -14), band_a_4000=(-35, None))


SPEC = {
    36: _key("Bass Drum 1", 1,
             "A firm beater knock with some punch around 100 Hz, followed by a round low thump settling near 55 Hz "
             "(A1) that rings for about a fifth of a second; no buzz, no flat top, and still heard on a small speaker.",
             f0=50,
             lk_db=(67, 75), ab_db=(6.0, None), attack_ms=(None, 4), t20=(120, 280), t40=(200, 550),
             f_early=(45, 110), f_late=(53, 58.5), glide=(0.95, 1.9),
             cen_a=(55, 400), band_a_2000=(-36, -14), band_a_60=(-6, 0), band_a_120=(-9, 0)),
    37: _key("Side Stick", 2, "A short dry wooden click of the stick on the rim.",
             t20=(8, 60), cen_a=(1500, 10000), rel_bd_lk=(-15, -4)),
    38: _key("Acoustic Snare", 1,
             "A sharp broadband crack with a short tonal body near 200 Hz, then the snare wires hissing out in "
             "about 0.2 s.",
             f0=200,
             lk_db=(68, 77), ab_db=(8.0, None), attack_ms=(None, 4), t20=(90, 300), t40=(180, 600),
             f_early=(170, 260), cen_a=(700, 3500), cen_b=(1500, 7000), band_a_2000=(-15, -3), band_a_120=(-10, 0),
             hf=(0.08, 0.6), noisy=(0.25, None)),
    39: _key("Hand Clap", 2, "A dense burst of claps, mid-high, about 0.1 s.",
             t20=(25, 200), cen_a=(1000, 7500), rel_bd_lk=(-14, -4)),
    41: _tom("Low Floor Tom", 2, "The deepest tom: a stick attack and a clear, steady low pitch (F#2) that sings for "
             "about half a second.", 41, rel=(-3, 4), t20=(190, 520), t40=(300, None)),
    42: _key("Closed Hi-Hat", 1, "A tight, bright tick that is over in a few tens of milliseconds.",
             rel_bd_lk=(-13, -5), attack_ms=(None, 8), t20=(15, 70), t40=(None, 150),
             cen_a=(4500, 10000), hf=(0.5, 0.97), end_db=(None, -46.0)),
    44: _key("Pedal Hi-Hat", 2, "A short chick of the closing hats, duller and shorter than an open hat.",
             rel_bd_lk=(-15, -4), t20=(15, 90), cen_a=(3500, 10000), hf=(0.4, 0.97)),
    45: _tom("Low Tom", 1, "A full tom with a stick attack and a definite, steady pitch (B2), ringing about 0.4 s; "
             "lower and louder than the low-mid tom.", 45, rel=(-3, 4), t20=(185, 480), t40=(300, None)),
    46: _key("Open Hi-Hat", 2, "A quick bright onset that keeps shimmering for a few tenths of a second.",
             rel_bd_lk=(-6, 3), attack_ms=(None, 80), t20=(100, 600), cen_a=(4000, 10000), hf=(0.5, 0.97)),
    47: _tom("Low-Mid Tom", 1, "A tom with a stick attack and a steady pitch (D3), ringing about 0.35 s; between the "
             "hi tom and the low tom in pitch and loudness.", 47, rel=(-4, 3), t20=(180, 460), t40=(300, None)),
    48: _tom("Hi-Mid Tom", 2, "A tom with a stick attack and a steady pitch (F#3), ringing about 0.3 s.", 48,
             rel=(-5, 2), t20=(175, 440), t40=(280, None)),
    49: _key("Crash Cymbal 1", 1,
             "An immediate bright splash that keeps washing for a second or more, about as loud as the snare.",
             rel_bd_lk=(-4, 3), attack_ms=(None, 80), t20=(450, 1600), t40=(900, None),
             cen_a=(2000, 9000), cen_b=(3500, 9000), hf=(0.45, 0.97)),
    50: _tom("High Tom", 1, "The highest tom: a stick attack and a steady pitch (A3), ringing about 0.3 s; the "
             "quietest of the toms.", 50, rel=(-6, 1), t20=(170, 420), t40=(280, None)),
    51: _key("Ride Cymbal 1", 2, "A defined ping with a long, even wash.",
             rel_bd_lk=(-9, 1), attack_ms=(None, 80), t20=(300, 1900), cen_b=(3000, 9000), hf=(0.4, 0.97)),
    53: _key("Ride Bell", 2, "A bright bell ping that rings clearly for a few tenths of a second.",
             rel_bd_lk=(-8, 2), attack_ms=(None, 40), t20=(200, 1900), cen_a=(1500, 12000)),
    54: _key("Tambourine", 2, "A jingly, very bright shake of about 0.1-0.3 s.",
             rel_bd_lk=(-12, -2), t20=(40, 350), cen_a=(4000, 12500), hf=(0.5, 1.0)),
    55: _key("Splash Cymbal", 2, "A fast bright splash shorter than a crash.",
             rel_bd_lk=(-8, 2), attack_ms=(None, 80), t20=(150, 900), hf=(0.5, 1.0)),
    57: _key("Crash Cymbal 2", 2, "Like crash 1: immediate, bright, a long wash.",
             rel_bd_lk=(-4, 3), attack_ms=(None, 80), t20=(450, 1600), cen_b=(3500, 9000), hf=(0.45, 0.97)),
    70: _key("Maracas", 2, "A very short dry shake of beads.",
             rel_bd_lk=(-19, -8), t20=(5, 80), cen_a=(3000, 12500)),
}

# The relations of the kit.  Levels are lk_db (K-weighted, 0-100 ms); "a - b" means the level of a minus the level
# of b at the same velocity (100).  In the song the hats play at 42-64 (-12 to -7.5 dB against 100 on this
# engine), the snare at 92 (-1.6 dB), the bass drum at 84-100 (-3.2..0 dB), the toms at 80-98 (-4..-0.3 dB), the
# crash at 88 (-2.4 dB).
TOMS = [50, 48, 47, 45, 41]          # high to low
KIT = dict(
    rel_bd_lk={k: v["rel_bd_lk"] for k, v in SPEC.items() if "rel_bd_lk" in v},
    snare_minus_bd=(-2.0, 4.0),       # the backbeat as strong as the kick as heard, a little above it at most
    kick_hp_minus_snare_hp=(-6.0, None),   # on a small speaker (150 Hz high-pass) the kick stays within 6 dB
    hat42_minus_snare=(-16, -6),      # at equal velocity; with the song's velocities this becomes -24..-12 dB
    crash_minus_snare=(-4, 2.0),      # a crash on the downbeat about as loud as the snare
    tom_step_db=(0.5, 2.2),           # each lower tom louder than the next higher one by about 1 dB
    tom_pitch_ratio=(1.12, 1.55),     # f_mid of a tom / f_mid of the next lower tom
    tom_t20_order_ms=-15,             # t20 of a lower tom >= t20 of the higher one + this (a small tolerance)
    tom_span=(2.2, 3.6),              # f_mid of 50 / f_mid of 41 (about two octaves less a step)
    tom_minus_snare=(-5, 3.0),        # every tom against the snare: a fill must not drop under the groove
)


def _fmt(v):
    return "%.3g" % v if isinstance(v, float) else str(v)


def _with_rel(key, d, all_metrics):
    if all_metrics and 36 in all_metrics and key != 36 and "lk_db" in d and "lk_db" in all_metrics[36]:
        d = dict(d)
        d["rel_bd_lk"] = d["lk_db"] - all_metrics[36]["lk_db"]
    return d


def check_spec(key, d, all_metrics=None):
    """The failures of key `key` with metrics d (velocity 100); with all_metrics, the KIT relations of this key too."""
    out = []
    spec = SPEC.get(key)
    if spec is None:
        return ["key %d has no spec" % key]
    d = _with_rel(key, d, all_metrics)
    for m, r in spec.items():
        if m in ("name", "priority", "brief") or r is None:
            continue
        lo, hi = r
        if m not in d:
            out.append("%d %s: %s missing" % (key, spec["name"], m))
            continue
        v = d[m]
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            out.append("%d %s: %s = %s, want %s..%s" % (key, spec["name"], m, _fmt(v),
                                                         "-" if lo is None else _fmt(lo), "-" if hi is None else _fmt(hi)))
    if all_metrics:
        out += [f for f in _kit(all_metrics) if (" %d " % key) in (" " + f.split(":")[0].replace("/", " ") + " ")]
    return out


def _rng(name, v, r):
    lo, hi = r
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        return ["%s = %.2f, want %s..%s" % (name, v, "-" if lo is None else lo, "-" if hi is None else hi)]
    return []


def _kit(a):
    out = []
    L = {k: a[k]["lk_db"] for k in a if "lk_db" in a[k]}
    if 38 in L and 36 in L:
        out += ["38/36 " + s for s in _rng("snare - bass drum (dB K)", L[38] - L[36], KIT["snare_minus_bd"])]
        out += ["36/38 " + s for s in _rng("bass drum - snare, 150 Hz high-pass (dB)",
                                           a[36]["hp_db"] - a[38]["hp_db"], KIT["kick_hp_minus_snare_hp"])]
    if 42 in L and 38 in L:
        out += ["42/38 " + s for s in _rng("closed hat - snare (dB K)", L[42] - L[38], KIT["hat42_minus_snare"])]
    if 49 in L and 38 in L:
        out += ["49/38 " + s for s in _rng("crash - snare (dB K)", L[49] - L[38], KIT["crash_minus_snare"])]
    toms = [k for k in TOMS if k in a]
    for k in toms:
        if 38 in L:
            out += ["%d/38 " % k + s for s in _rng("tom %d - snare (dB K)" % k, L[k] - L[38], KIT["tom_minus_snare"])]
    for hi_k, lo_k in zip(toms, toms[1:]):
        tag = "%d/%d " % (hi_k, lo_k)
        out += [tag + s for s in _rng("loudness step tom %d -> %d (dB K)" % (hi_k, lo_k), L[lo_k] - L[hi_k],
                                      KIT["tom_step_db"])]
        fh, fl = a[hi_k].get("f_mid", 0), a[lo_k].get("f_mid", 0)
        if fh and fl:
            out += [tag + s for s in _rng("pitch ratio tom %d / %d" % (hi_k, lo_k), fh / fl, KIT["tom_pitch_ratio"])]
        else:
            out.append(tag + "no tom pitch")
        th, tl = a[hi_k].get("t20", 0), a[lo_k].get("t20", 0)
        if tl < th + KIT["tom_t20_order_ms"]:
            out.append(tag + "t20 of tom %d (%.0f ms) shorter than of tom %d (%.0f ms)" % (lo_k, tl, hi_k, th))
    if 50 in a and 41 in a and a[41].get("f_mid"):
        out += ["50/41 " + s for s in _rng("pitch span tom 50 / 41", a[50]["f_mid"] / a[41]["f_mid"], KIT["tom_span"])]
    return out


def check_all(all_metrics):
    """{key: [failures]} for every key of SPEC present in all_metrics, plus "kit": the KIT relations."""
    res = {}
    for k in sorted(SPEC):
        res[k] = check_spec(k, all_metrics[k], all_metrics) if k in all_metrics else ["not measured"]
        # the kit relations are reported once, under "kit"
        res[k] = [f for f in res[k] if f.startswith("%d " % k)]
    res["kit"] = _kit(all_metrics)
    return res


if __name__ == "__main__":
    import json
    import sys
    if sys.argv[1].endswith(".json"):
        m = {int(k): v for k, v in json.load(open(sys.argv[1])).items()}
    else:
        sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
        import measure_drums
        m = measure_drums.measure(sys.argv[1], 100, sorted(SPEC))
    r = check_all(m)
    for k, f in r.items():
        p = SPEC[k]["priority"] if k in SPEC else "-"
        print("%4s p%s %s" % (k, p, "PASS" if not f else "FAIL (%d)" % len(f)))
        for x in f:
            print("        " + x)
