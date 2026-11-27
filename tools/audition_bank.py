#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Writes Standard MIDI Files that play the 128 General MIDI programs one after the other, for listening.

usage: audition_bank.py OUTDIR

OUTDIR gets audition_all.mid (every program) and audition_fNN.mid (the eight programs of family NN). Each
program plays note 60 for 0.8 s, note 72 for 0.4 s and note 48 for 0.4 s, then rests for 0.6 s.
"""
import os
import struct
import sys

PPQ = 480  # 120 BPM: a tick is 1/960 s


def vlq(n):
    out = [n & 127]
    n >>= 7
    while n:
        out.append((n & 127) | 128)
        n >>= 7
    return bytes(reversed(out))


def smf(programs):
    ev = b""
    t = 0
    for prog in programs:
        ev += vlq(0) + bytes([0xC0, prog])
        for note, ms in ((60, 800), (72, 400), (48, 400)):
            ev += vlq(0) + bytes([0x90, note, 100]) + vlq(ms * PPQ * 2 // 1000) + bytes([0x80, note, 0])
        ev += vlq(600 * PPQ * 2 // 1000) + bytes([0xB0, 123, 0])
    ev += vlq(0) + b"\xff\x2f\x00"
    return b"MThd" + struct.pack(">IHHH", 6, 0, 1, PPQ) + b"MTrk" + struct.pack(">I", len(ev)) + ev


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "audition_all.mid"), "wb").write(smf(range(128)))
    for f in range(16):
        open(os.path.join(out, "audition_f%02d.mid" % f), "wb").write(smf(range(f * 8, f * 8 + 8)))


if __name__ == "__main__":
    main()
