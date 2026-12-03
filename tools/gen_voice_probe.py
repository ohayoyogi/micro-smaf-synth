#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Writes SMAF (.mmf) probe files that carry FM voices in Mobile Standard Exclusive messages.

Each file plays one note per voice in sequence (Bank Select MSB 124, LSB 0, Program Change n), so
that rendering it with any SMAF player and cutting the WAV at the segment boundaries in
manifest.json shows how each voice field is interpreted. The Exclusive layout is
43 79 07 7F 01 msb lsb pc key 00 followed by a VM5 FM voice (docs/voice-format.md).

usage: gen_voice_probe.py OUTDIR [NAME ...]  (NAME: write only these probes, manifest_NAME.json)
"""
import json
import os
import sys

TICK_MS = 4  # TimeBase 0x02


def crc16(b):
    r = 0xFFFF
    for x in b:
        r ^= x << 8
        for _ in range(8):
            r = ((r << 1) ^ 0x1021) & 0xFFFF if r & 0x8000 else (r << 1) & 0xFFFF
    return (~r) & 0xFFFF


def vlq(v):
    out = [v & 0x7F]
    v >>= 7
    while v:
        out.append(0x80 | (v & 0x7F))
        v >>= 7
    return bytes(reversed(out))


OPDA = bytes.fromhex(
    "446368ff0000002f45530001f8524600030100004153000501717f170d4d4400020000413000065976323034384132000659763230313150726f050000000c000000000000000000004c13")


def opda(total_ms):
    """OPDA with the playback end position (Pro\\x05, in 4 ms units); the reference renderer stops there."""
    return OPDA[:-4] + (total_ms // TICK_MS).to_bytes(4, "big")


def chunk(tag, body):
    return tag + len(body).to_bytes(4, "big") + body


OP_DEFAULT = dict(sr=0, xof=0, sus=0, ksr=0, rr=8, dr=0, ar=15, sl=0, tl=0, ksl=0,
                  dam=0, eam=0, dvb=0, evb=0, multi=1, dt=0, ws=0, fb=0)


def op(**kw):
    d = dict(OP_DEFAULT)
    d.update(kw)
    return d


OFF = dict(tl=63)  # an operator that is effectively silent


def voice_bytes(alg, ops, bo=1, lfo=0, pe=0, pan=16):
    n = 2 if alg < 2 else 4
    assert len(ops) == n
    g = bytes([0, (pan << 3) | bo, (lfo << 6) | (pe << 5) | alg])
    body = b""
    for o in ops:
        body += bytes([
            (o["sr"] << 4) | (o["xof"] << 3) | (o["sus"] << 1) | o["ksr"],
            (o["rr"] << 4) | o["dr"],
            (o["ar"] << 4) | o["sl"],
            (o["tl"] << 2) | o["ksl"],
            (o["dam"] << 5) | (o["eam"] << 4) | (o["dvb"] << 1) | o["evb"],
            (o["multi"] << 4) | o["dt"],
            (o["ws"] << 3) | o["fb"],
        ])
    return g + body


def exclusive(pc, vb, msb=124, lsb=0):
    data = bytes([0x43, 0x79, 0x07, 0x7F, 0x01, msb, lsb, pc, 0, 0x00]) + vb + b"\xF7"
    return b"\xF0" + vlq(len(data)) + data


class Probe:
    def __init__(self, name, seg_ms=2000, gate_ms=1000):
        self.name, self.seg_ms, self.gate_ms = name, seg_ms, gate_ms
        self.segs = []

    def add(self, label, alg, ops, note=60, vel=127, gate_ms=None, seg_ms=None, **kw):
        self.segs.append(dict(label=label, alg=alg, ops=ops, note=note, vel=vel, kw=kw,
                              gate_ms=gate_ms or self.gate_ms, seg_ms=seg_ms or self.seg_ms))

    def build(self):
        assert len(self.segs) <= 128
        setup = b"".join(exclusive(i, voice_bytes(s["alg"], s["ops"], **s["kw"]))
                         for i, s in enumerate(self.segs))
        seq = b""
        manifest = []
        t = 0
        pending = 0  # ticks since the last event
        for i, s in enumerate(self.segs):
            seq += vlq(pending) + bytes([0xB0, 0, 124])
            seq += vlq(0) + bytes([0xB0, 32, 0])
            seq += vlq(0) + bytes([0xC0, i])
            seq += vlq(0) + bytes([0x90, s["note"], s["vel"]]) + vlq(s["gate_ms"] // TICK_MS)
            manifest.append(dict(index=i, label=s["label"], start_ms=t, gate_ms=s["gate_ms"],
                                 seg_ms=s["seg_ms"], note=s["note"], vel=s["vel"], alg=s["alg"],
                                 ops=s["ops"], **s["kw"]))
            pending = s["seg_ms"] // TICK_MS
            t += s["seg_ms"]
        seq += vlq(pending) + bytes([0xFF, 0x2F, 0x00])
        status = bytes([0x40] * 9 + [0x00] + [0x40] * 6)
        mtr = bytes([2, 0, 2, 2]) + status + chunk(b"Mtsu", setup) + chunk(b"Mtsq", seq)
        body = chunk(b"CNTI", bytes([0x00, 0x34, 0x01, 0xFD, 0x00])) + chunk(b"OPDA", opda(t)) + chunk(b"MTR\x06", mtr)
        out = b"MMMD" + (len(body) + 2).to_bytes(4, "big") + body
        out += crc16(out).to_bytes(2, "big")
        return out, manifest, t


def carrier_only(alg, i, **kw):
    n = 2 if alg < 2 else 4
    return [op(**kw) if k == i else op(tl=63) for k in range(n)]


def make_all():
    probes = []

    p = Probe("alg", seg_ms=1200, gate_ms=800)
    for alg in range(8):
        n = 2 if alg < 2 else 4
        for i in range(n):
            p.add(f"alg{alg}-only-op{i}", alg, carrier_only(alg, i))
    for alg in range(8):
        n = 2 if alg < 2 else 4
        p.add(f"alg{alg}-all-tl0", alg, [op() for _ in range(n)])
    for alg in range(8):
        n = 2 if alg < 2 else 4
        p.add(f"alg{alg}-all-tl12-mult1234", alg, [op(tl=12, multi=m + 1) for m in range(n)])
    probes.append(p)

    p = Probe("tl", seg_ms=1000, gate_ms=700)
    for tl in (0, 1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 40, 48, 56, 63):
        p.add(f"carrier-tl{tl}", 1, [op(tl=tl), op(tl=63)])
    for tl in (0, 1, 2, 4, 8, 12, 16, 20, 24, 32, 40, 48, 63):
        p.add(f"mod-tl{tl}", 0, [op(tl=tl), op(tl=0)])
    for tl in (0, 8, 16, 24):
        p.add(f"mod-tl{tl}-mult2", 0, [op(tl=tl, multi=2), op(tl=0)])
    for vel in (127, 112, 96, 80, 64, 48, 32, 16, 8):
        p.add(f"vel{vel}", 1, [op(), op(tl=63)], vel=vel)
    probes.append(p)

    p = Probe("wave", seg_ms=1000, gate_ms=700)
    for w in range(32):
        p.add(f"wave{w}", 1, [op(ws=w), op(tl=63)])
    probes.append(p)

    p = Probe("pitch", seg_ms=1200, gate_ms=800)
    for m in range(16):
        p.add(f"multi{m}", 1, [op(multi=m), op(tl=63)])
    for bo in range(4):
        p.add(f"bo{bo}", 1, [op(), op(tl=63)], bo=bo)
    for dt in range(8):
        p.add(f"dt{dt}-vs-dt0", 1, [op(dt=dt), op()], gate_ms=1500, seg_ms=2000)
    for n in (24, 36, 48, 60, 72, 84, 96, 108):
        p.add(f"note{n}", 1, [op(), op(tl=63)], note=n)
    probes.append(p)

    p = Probe("fb", seg_ms=1200, gate_ms=800)
    for fb in range(8):
        p.add(f"alg1-op0-fb{fb}", 1, [op(fb=fb), op(tl=63)])
    for fb in range(8):
        p.add(f"alg1-op1-fb{fb}", 1, [op(tl=63), op(fb=fb)])
    for fb in (0, 3, 5, 7):
        p.add(f"alg2-op0-fb{fb}-only", 2, [op(fb=fb), op(tl=63), op(tl=63), op(tl=63)])
        p.add(f"alg2-op2-fb{fb}-only", 2, [op(tl=63), op(tl=63), op(fb=fb), op(tl=63)])
        p.add(f"alg5-op0-fb{fb}", 5, [op(fb=fb), op(), op(tl=63), op(tl=63)])
        p.add(f"alg5-op2-fb{fb}", 5, [op(tl=63), op(tl=63), op(fb=fb), op()])
    probes.append(p)

    p = Probe("ksl", seg_ms=1000, gate_ms=700)
    for ksl in range(4):
        for n in (36, 60, 84, 108):
            p.add(f"ksl{ksl}-note{n}", 1, [op(ksl=ksl, tl=8), op(tl=63)], note=n)
    for ksr in (0, 1):
        for n in (36, 60, 84):
            p.add(f"ksr{ksr}-note{n}", 1, [op(ksr=ksr, ar=8, dr=8, sl=8, rr=8), op(tl=63)], note=n,
                  gate_ms=1500, seg_ms=2500)
    probes.append(p)

    for name, field, base, kw in (
        ("ar", "ar", dict(dr=0, sl=0), dict(gate_ms=4000, seg_ms=6000)),
        ("dr", "dr", dict(ar=15, sl=15), dict(gate_ms=4000, seg_ms=4500)),
        ("sr", "sr", dict(ar=15, dr=15, sl=8), dict(gate_ms=4000, seg_ms=5000)),
        ("rr", "rr", dict(ar=15, dr=0, sl=0), dict(gate_ms=1000, seg_ms=7000)),
    ):
        p = Probe("env-" + name)
        for v in range(16):
            o = dict(base)
            o[field] = v
            p.add(f"{field}{v}", 1, [op(**o), op(tl=63)], **kw)
        probes.append(p)

    p = Probe("env-sl", seg_ms=4500, gate_ms=4000)
    for sl in range(16):
        p.add(f"sl{sl}-dr10-sr0", 1, [op(ar=15, dr=10, sl=sl, sr=0), op(tl=63)])
    probes.append(p)

    p = Probe("env-flags", seg_ms=6000, gate_ms=3000)
    for sus in (0, 1):
        for sr in (0, 4, 8):
            p.add(f"sus{sus}-sr{sr}", 1, [op(ar=15, dr=15, sl=8, sr=sr, sus=sus), op(tl=63)])
    for xof in (0, 1):
        p.add(f"xof{xof}-rr4", 1, [op(rr=4, xof=xof), op(tl=63)], gate_ms=800, seg_ms=5000)
    probes.append(p)

    p = Probe("lfo", seg_ms=2500, gate_ms=2000)
    for lfo in range(4):
        p.add(f"lfo{lfo}-none", 1, [op(), op(tl=63)], lfo=lfo)
        for d in (1, 2, 3):
            p.add(f"lfo{lfo}-vib-dvb{d}", 1, [op(evb=1, dvb=d), op(tl=63)], lfo=lfo)
        for d in (1, 2, 3):
            p.add(f"lfo{lfo}-am-dam{d}", 1, [op(eam=1, dam=d), op(tl=63)], lfo=lfo)
    probes.append(p)

    p = Probe("velmulti", seg_ms=1200, gate_ms=800)
    for alg in (1, 2, 3, 4, 5, 7):
        n = 2 if alg < 2 else 4
        for vel in (16, 32, 64, 96, 127):
            ops = [op(tl=12) for _ in range(n)]
            ops[-1] = op()
            p.add(f"alg{alg}-vel{vel}", alg, ops, vel=vel)
    probes.append(p)

    # the feedback with the output level of the operator lowered, as a modulator and as a carrier, and a voice with a
    # feedback modulator of 7 that feeds a square wave (the regime where a small change of the feedback law flips the tone)
    p = Probe("fbtl", seg_ms=1200, gate_ms=800)
    for fb in (3, 5, 6, 7):
        for tl in (0, 6, 12, 18, 26, 32, 40):
            p.add(f"alg1-op0-fb{fb}-tl{tl}", 1, [op(fb=fb, tl=tl), op(tl=63)])
    for fb in (5, 6, 7):
        for tl in (0, 12, 20, 26, 32):
            p.add(f"alg0-mod-fb{fb}-tl{tl}-carrier-sine", 0, [op(fb=fb, tl=tl), op()])
            p.add(f"alg0-mod-fb{fb}-tl{tl}-carrier-square", 0, [op(fb=fb, tl=tl), op(ws=6, tl=6)])
    for note in (48, 60, 72):
        p.add(f"alg0-mod-fb7-tl26-carrier-square-note{note}", 0, [op(fb=7, tl=26), op(ws=6, tl=6)], note=note)
        p.add(f"alg1-op0-fb7-tl26-note{note}", 1, [op(fb=7, tl=26), op(tl=63)], note=note)
    for ws in (0, 1, 2, 6):
        p.add(f"alg1-op0-fb7-tl26-ws{ws}", 1, [op(fb=7, tl=26, ws=ws), op(tl=63)])
    p.add("riser-voice-static", 0, [op(fb=7, tl=26), op(ws=6, tl=6, rr=8)], gate_ms=800)
    p.add("riser-voice-am-lfo3", 0, [op(fb=7, tl=26), op(ws=6, tl=6, rr=8, eam=1, dam=3)], lfo=3, gate_ms=1000, seg_ms=1500)
    probes.append(p)

    p = Probe("fbalg", seg_ms=1200, gate_ms=800)
    for alg in (2, 3, 4, 5, 6, 7):
        ops = lambda **kw: [op(tl=12, **kw) if k < 3 else op() for k in range(4)]
        p.add(f"alg{alg}-fb0", alg, ops())
        for k in range(4):
            o = [op(tl=12) for _ in range(3)] + [op()]
            o[k] = dict(o[k], fb=5)
            p.add(f"alg{alg}-op{k}-fb5", alg, o)
    probes.append(p)

    p = Probe("am0", seg_ms=2500, gate_ms=2000)
    for lfo in range(4):
        p.add(f"lfo{lfo}-eam1-dam0", 1, [op(eam=1, dam=0), op(tl=63)], lfo=lfo)
        p.add(f"lfo{lfo}-eam0-dam3", 1, [op(eam=0, dam=3), op(tl=63)], lfo=lfo)
    for d in (1, 2, 3):
        p.add(f"mod-eam-dam{d}", 1, [op(eam=1, dam=d, tl=12), op()], lfo=2)
        p.add(f"car-eam-dam{d}", 1, [op(tl=12), op(eam=1, dam=d)], lfo=2)
    probes.append(p)

    p = Probe("rr", seg_ms=7000, gate_ms=1000)
    for v in range(1, 16):
        p.add(f"rr{v}", 1, [op(ar=15, dr=0, sl=0, rr=v), op(tl=63)])
    probes.append(p)
    return probes


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    man = {}
    only = sys.argv[2:]
    for p in make_all():
        if only and p.name not in only:
            continue
        data, segs, total = p.build()
        fn = f"probe_{p.name}.mmf"
        with open(os.path.join(out, fn), "wb") as f:
            f.write(data)
        man[fn] = dict(total_ms=total, segments=segs)
        print(f"{fn}: {len(segs)} segments, {total / 1000:.1f} s")
    with open(os.path.join(out, f"manifest_{'-'.join(only)}.json" if only else "manifest.json"), "w") as f:
        json.dump(man, f, indent=1)


if __name__ == "__main__":
    main()
