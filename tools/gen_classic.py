#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Rebuild the complete Classic MSPF v4 from the pre-Nijishizuku designs."""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from gen_classic_bank import bank_bytes, design, normalise
from gen_default_profile import tables
from profile_lib import read_drum_inc, write_blob

HERE = Path(__file__).resolve().parent


def classic_tables():
    params = tables()
    params['drum_gain_q12'] = 16384
    params['drum_vel_gain'] = [round(32767*(v/127)**1.5) for v in range(128)]
    return params


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, nargs='?', default=HERE.parent/'profiles/classic.mspf')
    args = parser.parse_args()
    bank = bank_bytes(normalise(design()))
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, HERE/'gen_classic_drums.py', tmp], check=True)
        subprocess.run([sys.executable, HERE/'pack_drum_pcm.py', tmp, '--out-dir', tmp,
                        '--rate', '24000', '--tail-db', '-40', '--merge-layers', '--low-rate', '12000'], check=True)
        rates, index, pcm = read_drum_inc(tmp)
    write_blob(args.output, gm_bank=bank, drum_rate_hz=rates, drum_idx=index, drum_pcm=pcm, **classic_tables())


if __name__ == '__main__':
    main()
