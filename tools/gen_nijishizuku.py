#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build Nijishizuku using the loaded MSPF itself for calibration and audit."""
import argparse
import struct
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

from audition_bank import vlq
from fm_patch import op, patch
from gen_default_bank import bank_bytes
from measure_drums import measure
from pack_drum_pcm import encode, pack
from profile_lib import SILENT, write_blob

ROOT = Path(__file__).resolve().parents[1]
RATE = 24000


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


# Carrier wave per program, modulator ratios, modulator TL, attack, decay,
# sustain attenuation, second carrier multiple, target 300 ms RMS.
FAMILIES = [
    ('13010023', '12314532', 27, 15, 6, 8, 2, 2116),  # piano
    ('00100012', '57634775', 28, 15, 7, 12, 3, 2034),  # mallets
    ('63421053', '21342532', 33, 13, 8, 1, 2, 1868),  # organ
    ('11327754', '23452312', 26, 15, 7, 9, 2, 1610),  # guitar
    ('13173347', '21234612', 27, 15, 8, 4, 2, 2366),  # bass
    ('73512315', '23214332', 32, 9, 7, 1, 1, 1909),   # strings
    ('73542113', '21231243', 34, 8, 6, 1, 1, 1743),   # ensemble
    ('73547537', '11232123', 26, 11, 7, 2, 1, 2034),  # brass
    ('32317416', '12213232', 29, 10, 7, 1, 2, 2017),  # reeds
    ('10012001', '21345312', 34, 10, 8, 1, 1, 1992),  # pipes
    ('67053147', '21342112', 29, 14, 8, 2, 1, 2200),  # lead
    ('13742136', '23132412', 34, 7, 6, 1, 1, 1577),   # pad
    ('01237415', '72463751', 26, 9, 6, 4, 3, 1784),   # FX
    ('73123467', '54326312', 24, 14, 7, 9, 2, 1992),  # ethnic
    ('20311054', '64231578', 23, 15, 8, 14, 2, 1262), # percussion
    ('57345674', '87593476', 18, 11, 7, 6, 3, 1452),  # effects
]


def voice(i):
    f, j = divmod(i, 8)
    waves, ratios, tl, ar, dr, sl, octave, _ = FAMILIES[f]
    # Two independent modulator/carrier pairs. The softer pair blooms later.
    if i in (45, 46, 55):
        ar, dr, sl = 15, 8, 11
    if i in (4, 5, 10, 14):
        octave, tl, dr = (3 if i < 8 else 4), 24, 6
    if i in (36, 37):
        tl, dr, sl = 19, 7, 5
    if i in (38, 39):
        tl, octave, sl = 22, 1, 2
    if i in (13, 80, 82, 84, 85):
        tl, octave = 26, 5 if i == 13 else 3
    ring = sl >= 7
    drift = 1 + j % 3 if f != 4 else 0
    return patch(3, [
        op(m=int(ratios[j]), tl=tl+j%3, dr=dr+2, sl=9 if ring or f == 4 else 2, ksl=1),
        op(w=int(waves[j]), ar=ar, dr=dr, sl=sl, sr=5 if ring else 0, rr=10),
        op(m=2+j, tl=29-j%4, dr=dr+1, sl=7, ksl=2),
        op(m=octave, tl=7+j%4, ar=max(6, ar-3), dr=dr, sl=sl+1,
           sr=6 if ring else 0, rr=10 if f == 4 else 9, dt=drift, am=1 if ar < 11 else 0)
    ], fb=5 if f == 15 or i in (29, 30, 119) else j%3, lfo=j%4)


# Resonator Hz, exponential time constant in ms, noise mix. In GM key order.
KIT = [
    (55, 52, .13), (63, 43, .18), (830, 22, .32), (195, 45, .75), (970, 38, .92),
    (228, 39, .8), (90, 79, .09), (6300, 16, .84), (107, 75, .11), (5600, 22, .88),
    (127, 71, .13), (5100, 89, .79), (151, 70, .12), (179, 65, .14), (3600, 225, .85),
    (215, 60, .13), (2950, 170, .63), (2650, 145, .76), (1180, 120, .21), (4300, 45, .91),
    (4700, 105, .83), (595, 57, .08), (3200, 205, .79), (355, 77, .25), (2740, 154, .64),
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


def probes(profile):
    # 960 ticks/s, 600 ms gate, 400 ms for release.
    events = bytearray()
    for i in range(128):
        events.extend([0, 0xc0, i])
        for key in ((36, 48, 60) if i//8 == 4 else (48, 60, 72)):
            events.extend(bytes([0, 0x90, key, 100])+vlq(576)+bytes([0x80, key, 0])+vlq(384)+bytes([0xb0, 123, 0]))
    events.extend(b'\0\xff\x2f\0')
    with tempfile.TemporaryDirectory() as tmp:
        mid, wav = Path(tmp)/'probe.mid', Path(tmp)/'probe.wav'
        mid.write_bytes(b'MThd'+struct.pack('>IHHH', 6, 0, 1, 480)+b'MTrk'+struct.pack('>I', len(events))+events)
        subprocess.run([ROOT/'build/mss2wav', '--rate', str(RATE), '--profile', profile, mid, wav],
                       check=True, stdout=subprocess.DEVNULL)
        with wave.open(str(wav)) as w:
            return np.frombuffer(w.readframes(384*RATE), '<i2').astype(float).reshape(128, 3, RATE)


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
        target = FAMILIES[f][-1]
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
    print(f'128 programs, 47 drums, {len(errors)} failures')
    if errors:
        raise SystemExit('\n'.join(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, nargs='?', default=ROOT/'profiles/nijishizuku.mspf')
    parser.add_argument('--audit-only', action='store_true')
    args = parser.parse_args()
    if not args.audit_only:
        bank = [voice(i) for i in range(128)]
        params = dict(**tables(), **drums())
        with tempfile.TemporaryDirectory() as tmp:
            draft = Path(tmp)/'draft.mspf'
            write_blob(draft, gm_bank=bank_bytes(bank), **params)
            for i, rms in enumerate(levels(probes(draft))):
                trim = 24*np.log2(FAMILIES[i//8][-1]/np.median(rms))
                bank[i]['trim'] = int(np.clip(round(trim), -96, 0))
        write_blob(args.output, gm_bank=bank_bytes(bank), **params)
    audit(args.output)


if __name__ == '__main__':
    main()
