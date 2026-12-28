#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Measure Classic GM patches against the Classic targets.

usage: audit_bank.py [classic.mspf | BANK.msvb] [--table] [--programs 0,1,8-15] [--diff OLD.msvb]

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
import bank_spec  # noqa: E402
import gen_classic_bank as g  # noqa: E402

R = g.RATE
HERE = os.path.dirname(os.path.abspath(__file__))
FAMILY = ["piano", "chromatic", "organ", "guitar", "bass", "strings", "ensemble", "brass", "reed", "pipe",
          "lead", "pad", "fx", "ethnic", "percussive", "effects"]


def decode(data):
    """The inverse of gen_classic_bank.bank_bytes: {program: patch dict}."""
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


def edge(x):
    """The steepest step of the wave against its RMS. A sine has about 0.1 to 0.2; a saw or a square carries a jump
    of its full height once per period, and a modulator driven too hard gives the same ragged edges: that is the buzz."""
    return float(np.abs(np.diff(x)).max() / (np.sqrt((x ** 2).mean()) + 1e-9))


def partials_db(x, f0, n=8):
    """The level of the first n partials against the strongest of them, in dB."""
    sp, f = spectrum(x)
    e = np.array([sp[(f > k * f0 * 0.97) & (f < k * f0 * 1.03)].sum() + 1e-9 for k in range(1, n + 1)])
    return [float(v) for v in 10 * np.log10(e / e.max())]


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
    f60 = f0_of(60)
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
    d["fund_rel40"] = fundamental_db(seg(y, 0.05, 0.6), f0_of(40))
    d["lev50"] = float(20 * np.log10(env[5] / env[:60].max()))   # 50 ms after the start, against the loudest of the first 0.6 s
    d["parts"] = partials_db(seg(x, 0.5, 0.95), f60)
    d["edge_lo"] = max(edge(seg(m.render(p, note=n, vel=100, gate=500, secs=0.7), 0.1, 0.5)) for n in (40, 52, 64))
    d["edge76"] = edge(seg(m.render(p, note=76, vel=100, gate=500, secs=0.7), 0.1, 0.5))
    h = m.render(p, note=60, vel=100, gate=3200, secs=3.6)   # a long hold: drift and sub-audio content show up here
    hold = seg(h, 0.5, 3.0)
    sp_h = np.abs(np.fft.rfft(hold)) ** 2
    fr_h = np.fft.rfftfreq(len(hold), 1 / R)
    d["infra"] = float(np.sqrt(sp_h[(fr_h > 0.1) & (fr_h < 20)].sum() / (sp_h.sum() + 1e-9)))   # the share of the amplitude between 0.1 and 20 Hz
    he = frames(hold, 50)
    d["ripple"] = float(20 * np.log10(he.max() / he.min()))   # the level swing over the hold, dB
    loud = np.abs(hold).max()
    cs = [centroid(hold[i:i + R // 2]) for i in range(0, len(hold) - R // 2, R // 2)
          if np.abs(hold[i:i + R // 2]).max() > 0.05 * loud]   # the windows where something still sounds
    d["cen_swing"] = float(max(cs) / (min(cs) + 1e-9)) if cs else 1.0
    for note in (40, 52):   # the fundamental late in the note, where a decaying modulator can null it
        z = m.render(p, note=note, vel=100, gate=1000, secs=1.0)
        d["late_fund%d" % note] = fundamental_db(seg(z, 0.3, 0.9), f0_of(note))
    for note in (36, 84):
        y = m.render(p, note=note, vel=100, gate=1000, secs=0.5)
        d["rms%d" % note] = float(np.sqrt((y[: int(0.3 * R)] ** 2).mean()))
    y = m.render(p, note=96, vel=100, gate=1000, secs=0.8)
    d["nonharm96"] = 1.0 - harmonic_share(seg(y, 0.05, 0.6), f0_of(96))
    return d


def check(prog, d):
    """The failed targets of a program: those of its entry in tools/bank_spec.py, and its level."""
    fam = FAMILY[prog // 8]
    bad = list(bank_spec.check_spec(prog, d))
    tgt = g.TARGET_RMS * 10 ** (g.LEVEL_OFFSET_DB.get(prog, 0) / 20)
    db = lambda a, b: 20 * np.log10((a + 1e-9) / (b + 1e-9))   # noqa: E731

    kind = bank_spec.SPEC[prog]["kind"]
    lo, hi = EDGE_LIMITS.get(fam, (None, None))   # a voice that buzzes: its wave has edges far steeper than its family's
    if lo is not None and d["edge_lo"] > lo:
        bad.append("the wave is ragged (steepest edge %.1f x RMS at notes 40-64, limit %.1f)" % (d["edge_lo"], lo))
    if hi is not None and d["edge76"] > hi:
        bad.append("the wave is ragged (steepest edge %.1f x RMS at note 76, limit %.1f)" % (d["edge76"], hi))
    if kind in ("plucked", "struck") and fam in ("piano", "guitar", "bass") and prog != 31:
        for note in (40, 52):
            if d["late_fund%d" % note] < (-18 if fam == "piano" else -14):
                bad.append("the fundamental falls %.0f dB under the strongest partial late in note %d" % (-d["late_fund%d" % note], note))
    onset = bank_spec.SPEC[prog]["attack_s"]
    if onset and onset[0] >= 0.05:   # a swell, by the spec: it must not be at full level after 50 ms
        if d["lev50"] > -3:
            bad.append("the onset is too fast for a swell: %.1f dB at 50 ms" % d["lev50"])
    if fam not in ("fx", "effects", "percussive"):
        steady = bank_spec.SPEC[prog]["lev09_db"] is not None and bank_spec.SPEC[prog]["lev09_db"][0] >= -6   # held at a constant level
        if steady and CURRENT[prog]["lfo"] == 0 and fam not in ("ensemble", "pad", "chromatic"):
            if d["ripple"] > 6:
                bad.append("the level swings %.0f dB while the note is held" % d["ripple"])
            if d["cen_swing"] > 2.2:
                bad.append("the centroid wanders by a factor %.1f while the note is held" % d["cen_swing"])
            if d["infra"] > 0.15:
                bad.append("%.0f %% of the amplitude lies between 0.1 and 20 Hz (a carrier detuned against its modulator?)" % (100 * d["infra"]))
    if prog in LFO_MIN and patch_lfo(prog) < LFO_MIN[prog]:
        bad.append("the modulation rate is too slow (LFO %d, needs %d)" % (patch_lfo(prog), LFO_MIN[prog]))
    if prog == 73 and not -20 <= d["parts"][1] <= -4:
        bad.append("a flute has a weak second partial (-20 to -4 dB), not %.0f dB" % d["parts"][1])
    if fam not in ("percussive", "effects"):
        if d["lev09"] < -20:   # over before 0.3 s are: the loudest 50 ms
            short = g.SHORT_LEVEL * 10 ** (g.LEVEL_OFFSET_DB.get(prog, 0) / 20)
            if abs(db(d["peak50"], short)) > 2.0:
                bad.append("50 ms level %+.1f dB" % db(d["peak50"], short))
        elif abs(db(d["rms03"], tgt)) > 2.0:
            bad.append("0.3 s level %+.1f dB" % db(d["rms03"], tgt))
        for note in (36, 84):
            if abs(db(d["rms%d" % note], d["rms03"])) > 4.5:
                bad.append("note %d level %+.1f dB against note 60" % (note, db(d["rms%d" % note], d["rms03"])))
    return bad


# the steepest edge of the wave against its RMS (notes 40-64, note 76) that a family may have
EDGE_LIMITS = {"bass": (2.0, 3.2), "pipe": (2.0, 2.5), "organ": (2.5, 3.0), "pad": (3.0, 3.6), "piano": (3.0, None),
               "lead": (3.0, 3.0)}


# programs whose tremolo or throb must be fast enough to be heard as one (the LFO has four rates)
LFO_MIN = {44: 3, 125: 2}
CURRENT = {}


def patch_lfo(prog):
    return CURRENT[prog]["lfo"]


def continuity(m, p):
    """The worst step between adjacent notes 45 to 96 in the centroid (octaves of the pitch) and in the level of
    the fundamental against the strongest partial (dB): a jump is a timbre that changes at a key-scaling border."""
    cen, h1 = [], []
    for note in range(45, 97):   # below note 45 a 0.4 s window cannot resolve the partials of the fundamental
        x = m.render(p, note=note, vel=100, gate=500, secs=0.6)
        w = seg(x, 0.1, 0.5)
        f0 = f0_of(note)
        cen.append(np.log2(centroid(w) / f0))
        h1.append(fundamental_db(w, f0))
    return float(np.abs(np.diff(cen)).max()), float(np.abs(np.diff(h1)).max())


def band_distance(pa, pb):
    return float(np.sqrt(((pa - pb) ** 2).mean()))


def load_bank(path):
    with open(path, "rb") as f:
        data = f.read()
    if data.startswith(b"MSPF"):
        size = struct.unpack_from("<I", data, 34328)[0]
        data = data[34332:34332+size]
    return decode(data)


def main():
    args = sys.argv[1:]
    path = args.pop(0) if args and not args[0].startswith("--") else os.path.join(g.ROOT, "profiles", "classic.mspf")
    bank = load_bank(path)
    sel = list(range(128))
    show_table = "--table" in args
    status = 0
    if "--programs" in args:
        sel = []
        for part in args[args.index("--programs") + 1].split(","):
            a, _, b = part.partition("-")
            sel += list(range(int(a), int(b or a) + 1))
    if "--diff" in args:
        old = load_bank(args[args.index("--diff") + 1])
        changed = [p for p in range(128) if g.encode(old[p]) != g.encode(bank[p])]
        print("changed programs:", ",".join(map(str, changed)) or "none")
        return status
    CURRENT.update(bank)
    m = g.classic_meter()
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
    for p in sel:   # a timbre that jumps at a key-scaling border
        if FAMILY[p // 8] in ("fx", "percussive", "effects", "chromatic") or p == 31:
            continue
        dc, dh = continuity(m, bank[p])
        plucked = bank_spec.SPEC[p]["kind"] in ("plucked", "struck")   # their modulators decay at note-dependent rates
        if dc > 0.45 or dh > (15 if plucked else 9):
            print("FAIL %3d (%s): timbre jumps between adjacent notes (centroid %.2f oct, fundamental %.0f dB)" % (p, FAMILY[p // 8], dc, dh))
            fails += 1
    melodic = [p for p in sel if FAMILY[p // 8] not in ("fx", "percussive", "effects")]
    for i, a in enumerate(melodic):   # the same voice under two names, in whatever family
        for b in melodic[i + 1:]:
            if a // 8 == b // 8:
                continue
            da, db_ = meas[a], meas[b]
            if (np.abs(np.array(da["parts"]) - np.array(db_["parts"])).max() < 3 and abs(da["lev09"] - db_["lev09"]) < 3
                    and abs(np.log2(da["cen_late"] / db_["cen_late"])) < 0.1 and abs(da["attack"] - db_["attack"]) < 0.03
                    and abs(np.log2(da["cen_early"] / db_["cen_early"])) < 0.15
                    and bank[a]["n_ops"] == bank[b]["n_ops"]):
                print("ALIKE %d and %d (%s, %s)" % (a, b, FAMILY[a // 8], FAMILY[b // 8]))
                fails += 1
    for fam in range(16):   # programs of a family that sound alike
        ps = [p for p in range(fam * 8, fam * 8 + 8) if p in meas]
        for i, a in enumerate(ps):
            for b in ps[i + 1:]:
                if fam == 9 and g.encode(bank[a]) != g.encode(bank[b]):   # near-sines: told apart by their partials and envelopes below
                    pa, pb = meas[a], meas[b]
                    if np.abs(np.array(pa["parts"]) - np.array(pb["parts"])).max() > 3 or abs(pa["attack"] - pb["attack"]) > 0.03 \
                            or abs(pa["cen_early"] / pb["cen_early"] - 1) > 0.15:
                        continue
                if g.encode(bank[a]) == g.encode(bank[b]) or band_distance(meas[a]["profile"], meas[b]["profile"]) < 1.5 \
                        and bank[a]["n_ops"] == bank[b]["n_ops"]:
                    print("ALIKE %d and %d (%s)%s" % (a, b, FAMILY[fam], " identical" if g.encode(bank[a]) == g.encode(bank[b]) else ""))
                    fails += 1
    print("%d failures in %d programs" % (fails, len(sel)))
    return 1 if fails or status else status


if __name__ == "__main__":
    sys.exit(main())
