#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Measures the voice bank and checks it against the targets of its design.

usage: audit_bank.py BANK.msvb [--table] [--programs 0,1,8-15] [--diff OLD.msvb]

For every program the tool renders note 60 at velocity 100 (and notes 36, 84 and 96) with the library built
from src/, measures the spectrum and the envelope, and prints the programs that miss the targets of their family.
The exit status is 1 when a program in the selection fails.

  --table     one line of measurements for every program in the selection
  --diff OLD  list the programs whose bytes differ from another bank
"""
import os
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_default_bank as g  # noqa: E402

R = g.RATE
HERE = os.path.dirname(os.path.abspath(__file__))
FAMILY = ["piano", "chromatic", "organ", "guitar", "bass", "strings", "ensemble", "brass", "reed", "pipe",
          "lead", "pad", "fx", "ethnic", "percussive", "effects"]


def decode(data):
    """The inverse of gen_default_bank.bank_bytes: {program: patch dict}."""
    assert data[:6] == b"MSVB\x01\x00"
    n = struct.unpack("<H", data[6:8])[0]
    pos, out = 8, {}
    for _ in range(n):
        assert data[pos] == 0
        n_ops = data[pos + 2]
        out[data[pos + 1]] = g.decode_patch(data[pos + 2:pos + 6 + 6 * n_ops])
        pos += 6 + 6 * n_ops
    assert pos == len(data) and len(out) == 128
    return out


def f0_of(note):
    return 440.0 * 2 ** ((note - 69) / 12.0)


def spectrum(x):
    x = x * np.hanning(len(x))
    return np.abs(np.fft.rfft(x)) ** 2, np.fft.rfftfreq(len(x), 1 / R)


def centroid(x):
    sp, f = spectrum(x)
    return float((sp * f).sum() / (sp.sum() + 1e-9))


def harmonic_share(x, f0):
    sp, f = spectrum(x)
    tot = sp.sum() + 1e-9
    near = np.zeros(len(f), bool)
    for k in range(1, int(R / 2 / f0)):
        near |= (f > k * f0 * 0.97) & (f < k * f0 * 1.03)
    return float(sp[near].sum() / tot)


def fund_share(x, f0):
    sp, f = spectrum(x)
    return float(sp[(f > f0 * 0.97) & (f < f0 * 1.03)].sum() / (sp.sum() + 1e-9))


def frames(x, ms=10):
    n = R * ms // 1000
    return np.array([np.sqrt((x[i:i + n] ** 2).mean()) for i in range(0, len(x) - n, n)]) + 1e-9


def strongest_partial(x, f0):
    """The number (1 to 10) of the strongest partial."""
    sp, f = spectrum(x)
    e = [sp[(f > k * f0 * 0.97) & (f < k * f0 * 1.03)].sum() for k in range(1, 11) if k * f0 < R / 2 * 0.95]
    return 1 + int(np.argmax(e))


def fundamental_db(x, f0):
    """The level of the fundamental against the strongest of the first ten partials, in dB (0: the fundamental is it)."""
    sp, f = spectrum(x)
    e = [sp[(f > k * f0 * 0.97) & (f < k * f0 * 1.03)].sum() + 1e-9 for k in range(1, 11) if k * f0 < R / 2 * 0.95]
    return float(10 * np.log10(e[0] / max(e)))


def seg(x, a, b):
    return x[int(a * R):int(b * R)]


BANDS = [(60, 150), (150, 300), (300, 600), (600, 1200), (1200, 2400), (2400, 4800), (4800, 12000)]


def profile(x):
    sp, f = spectrum(x)
    p = np.array([sp[(f >= a) & (f < b)].sum() for a, b in BANDS]) + 1e-9
    return 10 * np.log10(p / p.sum())


def measure(m, p):
    p = dict(p)
    f60 = f0_of(60) * 0.9994
    x = m.render(p, note=60, vel=100, gate=1000, secs=1.7)
    env = frames(x)
    peak = env.max()
    early, late = seg(x, 0.0, 0.1), seg(x, 0.5, 0.95)
    d = dict(
        cen_early=centroid(early), cen_late=centroid(late), fund_late=fund_share(late, f60),
        harm=harmonic_share(seg(x, 0.05, 0.6), f60),
        hf=float(spectrum(seg(x, 0.05, 0.6))[0][spectrum(seg(x, 0.05, 0.6))[1] > 4000].sum() /
                 (spectrum(seg(x, 0.05, 0.6))[0].sum() + 1e-9)),
        attack=float(np.argmax(env >= 0.9 * env[:60].max()) * 0.01),   # against the first 0.6 s: an AM crest later is no part of the attack
        lev09=float(20 * np.log10(env[int(0.9 / 0.01)] / peak)),
        rms03=g.Meter.level(m, p), peak50=g.Meter.level_short(m, p), profile=profile(seg(x, 0.05, 0.6)), peak=float(abs(x).max()))
    x2 = m.render(p, note=60, vel=100, gate=300, secs=2.6)
    e2 = frames(x2)
    pk2 = e2.max()
    k = int(0.3 / 0.01) + 1
    below = np.nonzero(e2[k:] < pk2 * 1e-3)[0]
    d["off60"] = float(below[0] * 0.01) if len(below) else 9.9
    d["fund_rel"] = fundamental_db(seg(x, 0.05, 0.6), f60)
    d["top"] = strongest_partial(seg(x, 0.05, 0.6), f60)
    y = m.render(p, note=40, vel=100, gate=1000, secs=0.8)
    d["fund_rel40"] = fundamental_db(seg(y, 0.05, 0.6), f0_of(40) * 0.9994)
    for note in (36, 84):
        y = m.render(p, note=note, vel=100, gate=1000, secs=0.5)
        d["rms%d" % note] = float(np.sqrt((y[: int(0.3 * R)] ** 2).mean()))
    y = m.render(p, note=96, vel=100, gate=1000, secs=0.8)
    d["nonharm96"] = 1.0 - harmonic_share(seg(y, 0.05, 0.6), f0_of(96) * 0.9994)
    return d


def check(prog, d):
    """The targets of the family of the program: a list of failed criteria."""
    fam = FAMILY[prog // 8]
    bad = []
    tgt = g.TARGET_RMS * 10 ** (g.LEVEL_OFFSET_DB.get(prog, 0) / 20)
    db = lambda a, b: 20 * np.log10((a + 1e-9) / (b + 1e-9))   # noqa: E731

    if fam in ("piano", "guitar", "ethnic", "chromatic", "strings", "bass") and prog % 8 not in SUSTAINED.get(fam, ()):
        if d["cen_late"] < 300:
            bad.append("late centroid %.0f < 300" % d["cen_late"])
        if d["fund_late"] > 0.9:
            bad.append("late fundamental share %.0f%% > 90%%" % (100 * d["fund_late"]))
        if d["cen_early"] < 1.5 * d["cen_late"] and d["cen_early"] < 900:
            bad.append("no brighter attack (%.0f vs %.0f)" % (d["cen_early"], d["cen_late"]))
    if fam == "organ":
        if d["attack"] > 0.03:
            bad.append("attack %.2f s > 0.03" % d["attack"])
        if d["lev09"] < -8:   # an AM trough can fall on the measuring point
            bad.append("sustain %.1f dB" % d["lev09"])
        if not 450 <= d["cen_late"] <= 1300:
            bad.append("centroid %.0f outside 450-1300" % d["cen_late"])
    # a pitched sound has its fundamental among the strongest partials; bells, effects and percussion are exempt
    if fam not in ("fx", "percussive", "effects") and prog not in (9, 14, 31, 55):   # bells, harmonics and a hit have no fundamental to speak of
        limit = {"bass": -6.5, "pipe": -9, "brass": -10, "reed": -10}.get(fam, -12)
        for note, key in ((60, "fund_rel"), (40, "fund_rel40")):
            if d[key] < limit:
                bad.append("fundamental %.0f dB under the strongest partial at note %d" % (-d[key], note))
    if fam in ("strings", "ensemble") and prog not in (55,):
        if d["harm"] < 0.9:
            bad.append("harmonic share %.0f%% < 90%%" % (100 * d["harm"]))
    if fam == "brass":
        low = 400 if prog == 58 else 700   # the tuba sits an octave below the others
        if not low <= d["cen_late"] <= 1600:
            bad.append("sustain centroid %.0f outside %d-1600" % (d["cen_late"], low))
    if fam == "reed" and not 450 <= d["cen_late"] <= 1500:
        bad.append("centroid %.0f outside 450-1500" % d["cen_late"])
    if fam == "pipe":
        if d["top"] > 3:
            bad.append("the strongest partial is number %d" % d["top"])
        if d["hf"] > 0.01:
            bad.append(">4 kHz share %.1f%%" % (100 * d["hf"]))
    if fam == "lead" and d["harm"] < 0.9:
        bad.append("harmonic share %.0f%% < 90%%" % (100 * d["harm"]))
    if fam == "pad" and not 0.12 <= d["attack"] <= 0.7:
        bad.append("attack %.2f s outside 0.12-0.7" % d["attack"])
    # saws and squares are not band-limited, so only the families built from sines and half sines are held to this
    if fam in ("piano", "organ", "guitar", "bass", "strings") and d["nonharm96"] > 0.25 and prog not in LOUD_NOISE:
        bad.append("note 96 non-harmonic %.0f%%" % (100 * d["nonharm96"]))
    if fam not in ("percussive", "effects"):
        if d["lev09"] < -20:   # over before 0.3 s are: the loudest 50 ms
            short = g.SHORT_LEVEL * 10 ** (g.LEVEL_OFFSET_DB.get(prog, 0) / 20)
            if abs(db(d["peak50"], short)) > 2.0:
                bad.append("50 ms level %+.1f dB" % db(d["peak50"], short))
        elif abs(db(d["rms03"], tgt)) > 2.0:
            bad.append("0.3 s level %+.1f dB" % db(d["rms03"], tgt))
    limit = 1.2 if fam in ("chromatic", "pad", "ensemble", "strings") else 0.9
    if fam not in ("effects",) and d["off60"] > limit + 0.1 and prog not in LONG:
        bad.append("release to -60 dB takes %.1f s" % d["off60"])
    for note in (36, 84):
        if fam not in ("percussive", "effects") and abs(db(d["rms%d" % note], d["rms03"])) > 4.5:
            bad.append("note %d level %+.1f dB against note 60" % (note, db(d["rms%d" % note], d["rms03"])))
    return bad


# programs that are sustained by design inside a family that is mostly plucked, and so on
SUSTAINED = {"strings": (0, 1, 2, 3, 4, 5, 7), "bass": (3, 6, 7), "ethnic": (5, 6, 7), "chromatic": ()}
LOUD_NOISE = ()
LONG = ()


def band_distance(pa, pb):
    return float(np.sqrt(((pa - pb) ** 2).mean()))


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 2
    path = args.pop(0)
    bank = decode(open(path, "rb").read())
    sel = list(range(128))
    show_table = "--table" in args
    status = 0
    if "--programs" in args:
        sel = []
        for part in args[args.index("--programs") + 1].split(","):
            a, _, b = part.partition("-")
            sel += list(range(int(a), int(b or a) + 1))
    if "--diff" in args:
        old = decode(open(args[args.index("--diff") + 1], "rb").read())
        changed = [p for p in range(128) if g.encode(old[p]) != g.encode(bank[p])]
        print("changed programs:", ",".join(map(str, changed)) or "none")
        return status
    g.build_lib("/tmp/libmss_default_bank.so")
    m = g.Meter("/tmp/libmss_default_bank.so")
    meas = {p: measure(m, bank[p]) for p in sel}
    fails = 0
    for p in sel:
        d = meas[p]
        bad = check(p, d)
        if show_table:
            print("%3d %-10s cen %4.0f/%4.0f fund %3.0f%% harm %3.0f%% att %.2f lev0.9 %5.1f rms %5.0f off %.1f nh96 %3.0f%%" %
                  (p, FAMILY[p // 8], d["cen_early"], d["cen_late"], 100 * d["fund_late"], 100 * d["harm"], d["attack"],
                   d["lev09"], d["rms03"], d["off60"], 100 * d["nonharm96"]))
        if bad:
            fails += 1
            print("FAIL %3d (%s): %s" % (p, FAMILY[p // 8], "; ".join(bad)))
    for fam in range(16):   # programs of a family that sound alike
        ps = [p for p in range(fam * 8, fam * 8 + 8) if p in meas]
        for i, a in enumerate(ps):
            for b in ps[i + 1:]:
                if fam == 9 and g.encode(bank[a]) != g.encode(bank[b]):   # near-sines: the band profile cannot tell them apart
                    continue
                if g.encode(bank[a]) == g.encode(bank[b]) or band_distance(meas[a]["profile"], meas[b]["profile"]) < 1.5 \
                        and bank[a]["n_ops"] == bank[b]["n_ops"]:
                    print("ALIKE %d and %d (%s)%s" % (a, b, FAMILY[fam], " identical" if g.encode(bank[a]) == g.encode(bank[b]) else ""))
                    fails += 1
    print("%d failures in %d programs" % (fails, len(sel)))
    return 1 if fails or status else status


if __name__ == "__main__":
    sys.exit(main())
