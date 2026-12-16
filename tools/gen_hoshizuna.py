# SPDX-License-Identifier: MIT
"""Hoshizuna / 星砂. Original GM voices and synthetic percussion for micro-smaf-synth."""
import argparse
import tempfile
from pathlib import Path

import numpy as np
from scipy import signal

from fm_patch import op, patch
from gen_default_bank import Meter, bank_bytes, build_lib
from gen_default_profile import tables
from pack_drum_pcm import encode, pack
from profile_lib import write_blob


def strike(ratio, depth, fade, ring, overtone, shine, wave=0, tail=9, detune=1):
    """Two clocks: a receding colour on the body and a separate, glassy point of light."""
    return patch(3, [
        op(m=ratio, tl=depth, dr=fade, sl=6, rr=11, ksl=1),
        op(w=wave, dr=ring, sl=15, rr=tail),
        op(m=overtone + 1, tl=33, dr=10, sl=15, rr=12, ksl=2),
        op(m=overtone, tl=shine, dr=max(7, ring + 1), sl=15, rr=tail, dt=detune, ksl=1)
    ])


def air(wave, ratio, depth, attack, second, shade, drift=2, tail=9, pulse=1):
    """A focused front voice and a delayed, slightly out-of-tune reflection."""
    return patch(3, [
        op(m=ratio, tl=depth, ar=attack, dr=8, sl=2, rr=10, ksl=1),
        op(w=wave, ar=attack, dr=8, sl=1, rr=tail),
        op(m=2, tl=37, ar=attack, dr=6, sl=3, rr=10, dt=drift),
        op(m=second, tl=shade, ar=max(6, attack-2), rr=tail, dt=drift, am=pulse)
    ], lfo=2)


def voices():
    # Programs in GM order. Keep the top octave of the music box mostly sinusoidal.
    p = [strike(*a) for a in [
        (1, 28, 8, 5, 3, 11), (1, 24, 7, 5, 4, 9), (2, 30, 7, 5, 2, 9, 24),
        (1, 26, 7, 6, 1, 3, 24, 9, 3), (3, 34, 8, 5, 5, 12, 0, 8),
        (2, 32, 8, 5, 3, 8, 0, 8, 6), (2, 27, 7, 6, 3, 7, 16, 11),
        (3, 26, 10, 7, 2, 10, 8, 11),
        (4, 34, 8, 6, 2, 9, 0, 8), (5, 31, 7, 5, 3, 7, 0, 7, 3),
        (3, 36, 9, 6, 2, 6, 0, 8, 2), (3, 38, 7, 5, 4, 12, 0, 7),
        (4, 30, 10, 7, 3, 13), (5, 29, 10, 8, 4, 9, 8, 10),
        (2, 27, 6, 4, 5, 6, 0, 7, 7), (6, 28, 9, 7, 2, 5, 24),
    ]]
    # Drawbars: 1x, 2x, 3x and a quieter moving rank.
    for a, b, rank, level, attack in [
        (6, 11, 4, 16, 14), (3, 8, 6, 12, 15), (7, 4, 5, 8, 14),
        (5, 13, 1, 6, 9), (10, 7, 4, 15, 11), (9, 6, 1, 5, 12),
        (16, 8, 5, 14, 10), (6, 9, 1, 3, 13)
    ]:
        p.append(patch(0, [op(ar=attack, rr=10), op(m=2, tl=a, ar=attack, rr=10),
                           op(m=3, tl=b, ar=attack, rr=10, ksl=1),
                           op(m=rank, tl=level, ar=attack, dt=2, am=2, rr=10)], lfo=2))
    # Pick, string and bass. Give bass a strong second harmonic on small speakers.
    p += [strike(*a) for a in [
        (1, 30, 9, 6, 3, 15), (2, 27, 8, 6, 4, 10, 24),
        (1, 33, 8, 5, 2, 11), (2, 32, 9, 5, 2, 8, 24, 9, 6),
        (3, 28, 10, 8, 2, 12, 8, 12),
    ]]
    p += [air(16, 1, 27, 14, 2, 8), air(16, 2, 26, 15, 3, 9),
          strike(4, 35, 8, 5, 2, 2, 0, 8)]
    for wave, ratio, tl, fade, level in [
        (0, 1, 36, 8, 8), (24, 1, 35, 9, 8), (8, 2, 28, 8, 5), (0, 1, 39, 7, 7),
        (8, 3, 27, 10, 5), (16, 4, 29, 10, 7), (16, 1, 34, 8, 6), (24, 2, 30, 7, 4)
    ]:
        p.append(patch(3, [op(m=ratio, tl=tl, dr=fade, sl=4, rr=12),
                           op(w=wave, dr=6, sl=4, rr=11),
                           op(m=1, tl=31, dr=8, sl=3, rr=12),
                           op(m=2, tl=level, dr=6, sl=5, rr=11)]))
    p += [air(*a) for a in [
        (8, 1, 28, 10, 1, 6), (8, 1, 30, 10, 2, 9), (24, 2, 28, 9, 1, 6),
        (16, 1, 30, 10, 2, 8), (8, 1, 29, 9, 1, 2, 3, 8, 4)
    ]]
    p += [strike(2, 29, 10, 8, 3, 13), strike(1, 33, 8, 5, 2, 10, 0, 7),
          strike(2, 23, 10, 6, 3, 7, 0, 8)]
    # Ensemble, brass, reeds, pipe, leads and pads.
    p += [air(*a) for a in [
        (8, 1, 29, 10, 1, 3, 3, 8), (24, 1, 31, 8, 1, 4, 6, 8),
        (16, 1, 33, 10, 1, 5, 7, 8), (8, 2, 34, 9, 2, 8, 3, 8),
        (0, 2, 32, 9, 3, 11, 2, 8), (0, 1, 39, 9, 1, 5, 7, 8),
        (8, 3, 37, 10, 1, 4, 3, 8), (16, 1, 24, 15, 2, 2, 2, 10),
        (24, 1, 24, 12, 2, 9), (24, 1, 26, 11, 1, 8), (0, 1, 27, 10, 2, 7),
        (8, 3, 29, 13, 2, 6), (0, 1, 29, 10, 1, 5), (16, 1, 27, 11, 1, 3, 7),
        (8, 1, 25, 12, 2, 7), (16, 2, 30, 11, 2, 5),
        (8, 1, 29, 12, 2, 12), (16, 1, 31, 11, 2, 9), (24, 2, 30, 11, 2, 7),
        (8, 1, 27, 10, 2, 6), (8, 3, 31, 12, 2, 14), (8, 2, 32, 11, 2, 11),
        (24, 3, 30, 11, 3, 10), (8, 2, 35, 12, 1, 9),
        (0, 2, 43, 13, 2, 16), (0, 1, 41, 11, 2, 17), (0, 2, 38, 13, 3, 17),
        (0, 1, 39, 10, 1, 9), (24, 1, 36, 10, 2, 14), (0, 3, 40, 11, 2, 15),
        (0, 1, 48, 12, 1, 13, 1), (0, 2, 45, 11, 2, 20),
        (16, 2, 42, 15, 1, 11, 1, 11), (24, 1, 27, 14, 2, 8, 2, 10),
        (0, 2, 36, 14, 2, 8), (8, 3, 31, 15, 1, 6, 3, 10),
        (16, 1, 28, 13, 1, 6, 7), (0, 3, 36, 11, 1, 3, 3),
        (16, 2, 36, 13, 3, 5), (24, 1, 29, 14, 2, 3),
        (0, 4, 36, 12, 2, 8, 2, 7), (0, 1, 36, 8, 1, 4, 7, 8),
        (24, 1, 30, 8, 2, 9, 3, 8), (0, 3, 35, 8, 1, 5, 6, 7),
        (8, 2, 36, 9, 1, 6, 3, 8), (0, 5, 37, 9, 3, 11, 6, 7),
        (0, 2, 37, 8, 2, 7, 1, 7), (16, 1, 35, 8, 1, 5, 7, 8, 3),
    ]]
    # Effects, world instruments, percussion and stylised UI-like sound effects.
    p += [strike(6, 33, 9, 6, 3, 11, 0, 7), air(0, 4, 38, 7, 1, 6, 7, 7),
          strike(5, 35, 8, 5, 2, 5, 0, 7), air(8, 3, 35, 8, 2, 9, 6, 7),
          strike(7, 30, 7, 5, 4, 9, 0, 8), air(24, 5, 32, 8, 1, 4, 7, 7, 4),
          strike(3, 33, 8, 4, 3, 9, 0, 7), air(16, 4, 29, 9, 3, 5, 3, 8, 4)]
    p += [strike(*a) for a in [(3, 25, 7, 6, 4, 8, 8), (2, 26, 9, 7, 3, 8, 24),
                               (3, 27, 8, 7, 2, 7, 16), (1, 25, 8, 6, 3, 8),
                               (4, 32, 10, 7, 2, 11)]]
    p += [air(16, 2, 28, 12, 2, 5), air(8, 1, 27, 11, 1, 7), air(8, 3, 27, 13, 2, 8)]
    p += [strike(*a) for a in [(7, 32, 7, 5, 5, 7), (4, 31, 9, 7, 2, 7),
                               (2, 29, 8, 6, 3, 9), (3, 24, 11, 9, 4, 7),
                               (1, 21, 10, 6, 2, 8), (2, 24, 10, 7, 3, 7),
                               (1, 18, 10, 6, 2, 5)]]
    for ratio, tl, attack, decay, fb in [(13, 12, 7, 9, 6), (9, 17, 14, 8, 5),
                                         (11, 13, 10, 7, 6), (7, 10, 7, 6, 7),
                                         (3, 31, 13, 8, 2), (4, 28, 15, 5, 1),
                                         (0, 9, 10, 6, 6), (13, 11, 9, 7, 7), (5, 8, 15, 8, 7)]:
        p.append(patch(0, [op(m=ratio, tl=tl, ar=attack, dt=3, rr=10),
                           op(ar=attack, dr=decay, sl=15, rr=9, am=3)], fb=fb, lfo=3))
    assert len(p) == 128
    return p


def shape_bass_and_leads(bank):
    """A short pluck below the melody, a fine bell edge above it."""
    for i in range(32, 40):
        colour, body, bite, octave = bank[i]['ops']
        colour.update(sl=7, dr=max(9, colour['dr']))
        body.update(dr=7 if i in (32, 35) else 8, sl=6, rr=12)
        bite.update(tl=33, dr=10, sl=8)
        octave.update(dr=9, sl=9, rr=12, tl=octave['tl']+2)
    # A short octave ping on the pulse lead, fading to a hollow odd-harmonic tone.
    bank[80] = patch(3, [
        op(m=2, tl=37, ksl=1, dr=9, sl=4, rr=12),
        op(w=8, ar=14, dr=8, sl=1, rr=11),
        op(m=3, tl=35, ksl=2, dr=10, sl=12, rr=12),
        op(m=2, tl=10, dt=1, dr=8, sl=12, rr=10)])
    # Give the answering voice a breath before its third harmonic comes in.
    bank[73] = patch(3, [
        op(m=1, tl=37, dr=9, sl=5, ksl=1, rr=11),
        op(ar=12, rr=10),
        op(m=2, tl=43, ksl=2, rr=10),
        op(m=3, ar=9, tl=16, am=2, dt=2, rr=10, ksl=1)], lfo=2)
    # Keep arpeggio releases clear of the next sixteenth.
    for i in (0, 1, 4, 5, 10, 12, 24, 25, 46):
        for carrier in bank[i]['ops'][1::2]:
            carrier['rr'] = max(9, carrier['rr'])
        bank[i]['ops'][3].update(dr=8, sl=15)


def synthpop_voices(bank):
    """Electronic quartet for canon-synthpop, in zero-based GM order."""
    # Stabs: a short bell above an octave pair, with a dry release.
    bank[4] = patch(3, [
        op(m=3, tl=30, dr=9, sl=6, ksl=1, rr=12),
        op(w=8, dr=7, sl=8, rr=11),
        op(m=5, tl=32, dr=10, sl=12, ksl=2, rr=12),
        op(m=2, tl=7, dr=8, sl=12, dt=1, rr=11)])
    # Rubber bass: fast sweep of odd harmonics and a vanishing octave.
    bank[39] = patch(3, [
        op(m=2, tl=25, dr=10, sl=6, rr=12),
        op(w=16, dr=8, sl=5, rr=12),
        op(m=1, tl=27, dr=9, sl=8, rr=12),
        op(m=2, tl=7, dr=9, sl=12, rr=12)])
    # A steady square with a narrow, detuned octave and a brief fifth.
    bank[81] = patch(0, [
        op(w=6, ar=14, dr=9, sl=1, rr=11),
        op(m=2, w=8, tl=9, dt=2, ar=14, dr=7, sl=3, rr=11),
        op(m=3, tl=12, dr=9, sl=14, rr=12, ksl=1),
        op(w=16, tl=11, dt=6, ar=12, am=1, rr=10)], lfo=2)
    # Slow beat between two reeds under a moving high register.
    bank[89] = patch(0, [
        op(w=8, ar=10, rr=9, dt=1),
        op(w=16, ar=9, rr=9, dt=6, tl=5),
        op(m=2, ar=10, rr=9, tl=10, am=3),
        op(m=4, ar=9, rr=9, tl=15, am=4, dt=2, ksl=1)], lfo=2)


def shape_envelopes(bank):
    """Shape the attack and sustain independently of MIDI velocity."""
    # Let the tine flash briefly, then leave space for the next note.
    for program in (0, 1, 4, 5, 10, 12, 24, 25, 46):
        bank[program]['ops'][2].update(dr=10, sl=12)
        bank[program]['ops'][3].update(dr=9, rr=10)
    # The pulse and saw leads lean into the note, then settle back.
    bank[80]['ops'][1].update(dr=8, sl=2)
    bank[81]['ops'][0].update(dr=8, sl=2)
    # Breathe on the quieter layer only. Keep the main pitch steady.
    for program in (48, 49, 50, 51, 52, 53, 54, 73):
        voice = bank[program]
        voice['lfo'] = 1
        voice['ops'][3].update(am=2, ar=8)
        voice['ops'][0].update(dr=7, sl=3)


def hit(k, layer, rate):
    """A toy drum machine. Pitch envelopes are integrated in cycles, times in seconds."""
    t = np.arange(rate) / rate
    rng = np.random.default_rng(20040200 + k)
    noise = rng.standard_normal(len(t))
    hard = (0.55, 0.8, 1.0)[layer]

    def env(tau):
        return np.exp(-t / tau)

    def tone(f, bend=0, tau=.014):
        return np.sin(2*np.pi*(f*t + bend*tau*(1-env(tau))))

    def band(lo, hi):
        y = signal.sosfilt(signal.butter(2, (lo, hi), 'bandpass', fs=rate, output='sos'), noise)
        return y / np.std(y)

    level = .57
    if k in (35, 36):
        # Falling pitch, then a quiet wooden knock that survives a small speaker.
        f = 94 if k == 35 else 113
        y = np.tanh(1.3*tone(f, 295*hard, .009))*env(.036)
        y += .48*tone(3*f, 180*hard, .006)*env(.019)
        y += hard*.32*band(1350, 4600)*env(.003)
        level = .78
    elif k in (38, 40):
        f = 218 if k == 38 else 277
        y = .72*tone(f, 127, .008)*env(.023)
        y += hard*.66*band(1700, 7200)*env(.038 if k == 38 else .05)
        y += .25*tone(943)*env(.009)
        level = .88
    elif k == 39:
        bursts = sum(np.where(t >= d, np.exp(-(t-d)/.009), 0) for d in (0, .011, .024, .037))
        y = band(730, 3200)*(bursts + .38*env(.082))
        level = .84
    elif k in (42, 44, 46, 49, 51, 52, 53, 55, 57, 59):
        tau = {42:.018, 44:.029, 46:.094, 49:.185, 51:.147, 52:.108,
               53:.112, 55:.086, 57:.162, 59:.13}[k]
        metal = sum(tone(f * (1 + (k-50)*.011)) for f in (3109, 4217, 5021, 6133, 7283))
        y = (band(4000 if k < 49 else 2600, 9400) + .19*metal)*env(tau)
        y += (.99 if k in (51, 53, 59) else .29)*tone(1770+k*9)*env(.061)
        level = .44 if k < 49 else .65
    elif k in (54, 69, 70, 73, 74):
        y = band(2400, 8500)*env({54:.052, 69:.036, 70:.021, 73:.034, 74:.091}[k])
        if k == 54:
            y += .42*(tone(4701)+tone(5509))*env(.069)
        elif k >= 73:
            y *= (1 + tone(81, 23))**2
        else:
            y *= 1-env(.006)
        level = .51
    elif k == 58:  # vibraslap, accelerating teeth on a short resonator
        y = band(670, 3400)*np.maximum(0, tone(62, -41, .15))**4*env(.12)
    elif k in (56, 80, 81):
        f = 548 if k == 56 else 2431
        y = (tone(f)+.77*tone(f*1.49)+.39*tone(3.17*f))*env({56:.058, 80:.021, 81:.17}[k])
        level = .34
    elif k in (71, 72, 78, 79):
        y = tone(1730 if k < 73 else 460, 380 if k % 2 else -285, .065)
        y *= env(.047 if k in (71, 78) else .106)*(1+.2*tone(31))
        level = .25
    else:
        f = {37:713, 41:116, 43:138, 45:164, 47:195, 48:232, 50:276,
             60:537, 61:411, 62:365, 63:310, 64:238, 65:357, 66:259,
             67:798, 68:631, 75:1240, 76:932, 77:740}[k]
        tom = 41 <= k <= 50
        tau = .071 if tom else .016 if k in (37, 62, 75, 76, 77) else .043
        y = (tone(f, f*.47) + .49*tone(f*1.59, f*.42))*env(tau)
        y += hard*.28*band(900, 5000)*env(.006)
        level = .81 if tom else .56
    if k in (41, 43, 45, 47, 48, 50):
        y *= env(.105)
    elif k in (42, 44):
        y *= env(.048)
    y *= np.minimum(1, t/.00065)
    y /= np.max(np.abs(y))
    n = min(len(y), np.flatnonzero(abs(y) > .006)[-1] + rate//100)
    y = y[:n].copy()
    y[-rate//100:] *= np.linspace(1, 0, rate//100)
    return np.rint(y * (31000*level)).astype(int)


def drums():
    data = bytearray()
    index, rates = [], []
    for k in range(35, 82):
        rate = 12000 if k in (35, 36, 41, 43, 45, 47, 48, 50) else 24000
        rates.append(rate)
        row = []
        for layer in (range(3) if k in (35, 36, 38, 40) else [2]):
            nibs, _ = encode(hit(k, layer, rate))
            row.append((len(data), len(nibs)))
            data.extend(pack(nibs))
        index.append(row if len(row) == 3 else row*3)
    return dict(drum_idx=index, drum_rate_hz=rates, drum_pcm=data)


def balance(bank):
    # Measure several registers through the actual C renderer. Blend attack and body
    # energy, giving the low register and tune extra weight over the backing parts.
    targets = [2390, 2120, 2020, 2270, 1860, 2160, 1670, 2140,
               2180, 2350, 2450, 1840, 1950, 2180, 1930, 1490]
    with tempfile.TemporaryDirectory() as tmp:
        lib = str(Path(tmp) / 'meter.so')
        build_lib(lib)
        meter = Meter(lib)
        for i, p in enumerate(bank):
            levels = []
            for key in ((36, 43, 52) if 32 <= i < 40 else (55, 64, 76)):
                x = meter.render(p, note=key, secs=.3)
                rms = np.sqrt(np.mean(x.reshape(6, -1)**2, axis=1))
                levels.append(.65*np.sqrt(np.mean(x*x)) + .35*max(rms))
            trim = 24*np.log2(targets[i//8] / np.median(levels))
            p['trim'] = int(np.clip(round(trim), -96, 0))


def echo_wave(original):
    """Blend a band-limited double pulse into the existing wave 28."""
    t = 2 * np.pi * (np.arange(512) + .5) / 512
    pulse = .73*np.cos(t) + np.sin(2*t) + .35*np.sin(4*t) - .19*np.sin(6*t)
    spectrum = np.fft.rfft(np.tanh(2.4*pulse))
    spectrum[0] = 0
    spectrum[9:] = 0
    wave = np.fft.irfft(spectrum)
    pulse = np.rint(wave * (32767 / np.max(np.abs(wave))))
    # Advance by 36 samples to align the two pulses at maximum correlation.
    blend = .55 * np.asarray(original) + .45 * np.roll(pulse, -36)
    return np.rint(blend).astype(int).tolist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    bank = voices()
    shape_bass_and_leads(bank)
    synthpop_voices(bank)
    shape_envelopes(bank)
    balance(bank)
    params = tables()
    params['drum_gain_q12'] = 10240
    params['vel_gain'] = [round(32767 * (v / 127)**1.85) for v in range(128)]
    params['drum_vel_gain'] = [round(32767 * (v / 127)**1.65) for v in range(128)]
    params['wave'][28] = echo_wave(params['wave'][28])
    size = write_blob(args.output, gm_bank=bank_bytes(bank), **params, **drums())
    print(args.output, size, 'bytes')


if __name__ == '__main__':
    main()
