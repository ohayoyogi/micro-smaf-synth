#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build Nijishizuku using the loaded MSPF itself for calibration and audit."""
import argparse
import tempfile
from pathlib import Path

import numpy as np

from audit_nijishizuku import RATE, RINGING_KEYS, continuity, drum_timing, duplicates, probes, sustained
from nijishizuku_voices import V
from gen_default_bank import bank_bytes
from measure_drums import measure
from pack_drum_pcm import encode, pack
from profile_lib import SILENT, write_blob

ROOT = Path(__file__).resolve().parents[1]


def tables():
    t = np.pi * (np.arange(512) + .5) / 256
    waves = []
    for i in range(32):
        # Partial slopes within each group, alternating odd and full spectra.
        slope = (2.5, 1.6, 1.25, 1.05, .85, .65, 1.1, .95)[i % 8]
        step = 2 if i % 8 in (2, 4, 6) else 1
        x = np.sin(t)
        if i:
            for h in range(1 + step, 10 + 2*(i//8), step):
                x += np.sin(h*t + i//8 * (h-1)*.65) * np.sinc(h/17) / h**slope
        waves.append(np.rint(x * (0 if i in SILENT else 32767/max(abs(x)))))
    return dict(
        wave=waves,
        atk_us=[0]+[max(1, round(2250000 / 1.74**r)) for r in range(31)],
        dec_us=[0]+[max(1, round(6400000 / 1.76**r)) for r in range(31)],
        sl_level=[round(32767*10**(-2.7*k/20)) for k in range(15)]+[0],
        vel_gain=[round(32767*(v/127)**1.72) for v in range(128)],
        drum_vel_gain=[round(32767*(v/127)**1.43) for v in range(128)],
        ksl_att=[[round(d*max(0, n-42)/9) for n in range(128)] for d in (1.2, 2.6, 5)],
        am_gain=[[round(32768*10**(-db*p/640)) for p in range(33)] for db in (0, 1, 2.4, 5, 10)],
        lfo_hz_q8=[round(h*256) for h in (3.4, 4.7, 5.6, 6.3)],
        dt_q20=[round((2**(c/1200)-1)*2**20) for c in (0, 2.5, 5, 9)],
        pitch_q16=65536, emb_gain_q14=8800, output_gain_q15=62500,
        drum_gain_q12=7350, ksr_base=30, ksr_span=13)


# 300 ms RMS by GM family, in program order.
TARGET = (2116, 2034, 1868, 1610, 2366, 1909, 1743, 2034,
          2017, 1992, 2200, 1577, 1784, 1992, 1262, 1452)


# Resonator Hz, exponential time constant in ms, noise mix. In GM key order.
KIT = [
    (55, 52, .13), (63, 43, .18), (830, 22, .32), (195, 45, .75), (970, 38, .92),
    (228, 39, .8), (90, 79, .09), (6300, 16, .84), (107, 75, .11), (5600, 22, .88),
    (127, 71, .13), (5100, 89, .79), (151, 70, .12), (179, 65, .14), (3600, 225, .85),
    (215, 60, .13), (2950, 170, .63), (2650, 145, .76), (1180, 120, .21), (4300, 45, .91),
    (4700, 132, .83), (595, 57, .08), (3200, 205, .79), (355, 77, .25), (2740, 154, .64),
    (410, 48, .14), (308, 57, .12), (361, 21, .21), (281, 67, .16), (210, 72, .15),
    (320, 63, .31), (239, 70, .29), (780, 52, .24), (540, 61, .19), (4850, 47, .98),
    (6100, 29, .97), (1960, 39, .02), (1710, 112, .03), (2600, 35, .89), (2350, 90, .9),
    (2050, 18, .08), (1040, 31, .11), (694, 36, .1), (698, 42, .27), (522, 94, .29),
    (4820, 28, .11), (4180, 169, .12)
]


def hit(k, layer):
    hz, ms, mix = KIT[k-35]
    t = np.arange(round(ms*6*RATE/1000))/RATE
    n = np.random.default_rng(200500+k).standard_normal(len(t))
    bright = k in (42, 44, 46) or hz > 2300
    noise = np.diff(n, prepend=0)*.53 if bright else n*.6
    if k == 39:
        noise *= 1 + .7*np.sin(2*np.pi*83*t)
    if k in (73, 74):
        noise *= np.sin(2*np.pi*52*t)**6
    sweep = 1.65 if k in (35, 36) else .24 if hz < 500 else 0
    if k in (71, 72, 78, 79):
        sweep = -.3
    phase = 2*np.pi*hz*(t + sweep*.012*(1-np.exp(-t/.012)))
    body = np.sin(phase) + (.19+.08*layer)*np.sin(phase*(1.47 if bright else 2.03))
    x = ((1-mix)*body + mix*noise + (.09+.07*layer)*noise*np.exp(-t/.005))
    x *= np.exp(-1000*t/ms)*np.minimum(1, t*1800)
    # Leave open and sustained sounds on their natural exponential decay.
    if ms >= 60 and k not in RINGING_KEYS:
        x *= np.exp(-max(0, 20 - 1000/ms)*np.minimum(t, .09))
    return np.rint(x * (26000/max(abs(x))))


def drums():
    data, index, gains = bytearray(), [], []
    for k in range(35, 82):
        row = []
        for layer in (range(3) if k in (35, 36, 38, 40, 42) else [1]):
            nibs, _ = encode(hit(k, layer))
            row.append((len(data), len(nibs)))
            data.extend(pack(nibs))
        index.append(row if len(row) == 3 else row*3)
        gains.append(1040 if k in (38, 39, 40) else 510 if k in (42, 44, 46) else 840 if k in (35, 36) else 590)
    return dict(drum_idx=index, drum_pcm=data, drum_rate_hz=[RATE]*47, drum_key_gain_q10=gains)


def levels(x):
    return np.sqrt(np.mean(x[:, :, :7200]**2, axis=2))


def audit(profile):
    errors = []

    def check(label, value, low, high):
        if not low <= value <= high:
            errors.append(f'{label} {value:.2f} outside {low}..{high}')

    x = probes(profile)
    for i, rms in enumerate(levels(x)):
        f = i//8
        target = TARGET[f]
        label = f'GM{i}'
        for value in rms:
            check(label+' RMS', value/target, .55, 1.55)
        check(label+' median', np.median(rms)/target, .93, 1.07)
        check(label+' peak', abs(x[i]).max(), 1000, 24000)
        y = x[i, -1 if f == 4 else 1]
        env = np.sqrt(np.mean(y.reshape(100, -1)**2, axis=1))
        attack = np.argmax(env >= .65*max(env))
        check(label+' attack (10 ms)', attack, 0, 15 if f in (5, 6, 11, 12) else 5)
        check(label+' tail', max(env[85:])/max(env), 0, .12)
        power = abs(np.fft.rfft(y[:2400]*np.hanning(2400)))**2
        center = np.average(np.arange(len(power))*10, weights=power)
        check(label+' centroid', center, 550 if f in (1, 10) else 250, 2300 if f == 4 else 5500)
        print(label, *np.rint(rms).astype(int), attack, round(center))
    duplicates(x, check)
    sustained(profile, check)
    continuity(profile, check)
    kit = measure(str(profile))
    for k, d in kit.items():
        label = f'D{k}'
        check(label+' peak', d['peak'], 1500, 30000)
        check(label+' level', d['rel_bd_db'], -17, 6)
        check(label+' attack', d['attack_ms'], 0, 35)
        check(label+' decay', d['t20'], 5, 600)
        check(label+' end', d['end_db'], -200, -30)
        if k in (35, 36):
            check(label+' pitch', d['f_mid'], 48, 75)
            check(label+' kick', d['t20'], 65, 150)
        if k in (38, 40, 42, 44):
            check(label+' brightness', d['cen_a'], 3500 if k < 42 else 6000, 11000)
            check(label+' decay', d['t20'], 15, 125 if k < 42 else 60)
        print(label, *(round(d[m], 1) for m in ('peak', 'rel_bd_db', 't20', 'cen_a')))
    drum_timing(profile, kit, check)
    print(f'128 programs, 47 drums, {len(errors)} failures')
    if errors:
        raise SystemExit('\n'.join(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, nargs='?', default=ROOT/'profiles/nijishizuku.mspf')
    parser.add_argument('--audit-only', action='store_true')
    args = parser.parse_args()
    if not args.audit_only:
        bank = [V[i].copy() for i in range(128)]
        params = dict(**tables(), **drums())
        with tempfile.TemporaryDirectory() as tmp:
            draft = Path(tmp)/'draft.mspf'
            write_blob(draft, gm_bank=bank_bytes(bank), **params)
            for i, rms in enumerate(levels(probes(draft))):
                trim = 24*np.log2(TARGET[i//8]/np.median(rms))
                bank[i]['trim'] = int(np.clip(round(trim), -96, 0))
        write_blob(args.output, gm_bank=bank_bytes(bank), **params)
    audit(args.output)


if __name__ == '__main__':
    main()
