# SPDX-License-Identifier: MIT
"""Measurements on mss2wav output only, including the profile's custom tables."""
import struct
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

from audition_bank import vlq
from audit_bank import centroid, edge, f0_of, fundamental_db
from measure_drums import SR, render

ROOT = Path(__file__).resolve().parents[1]
RATE = 24000
RELEASE_MS = (440, 480, 380, 400, 310, 490, 490, 420, 410, 410, 380, 540, 520, 430, 380, 480)


def render_notes(profile, notes, gate, rest, rate=RATE):
    # 960 ticks per second. CC120 prevents a previous release entering the FFT.
    events = bytearray()
    for program, key in notes:
        events.extend([0, 0xc0, program, 0, 0x90, key, 100])
        events.extend(vlq(gate) + bytes([0x80, key, 0]) + vlq(rest) + bytes([0xb0, 120, 0]))
    events.extend(b'\0\xff\x2f\0')
    frames = (gate + rest) * rate // 960
    with tempfile.TemporaryDirectory() as tmp:
        mid, wav = Path(tmp)/'probe.mid', Path(tmp)/'probe.wav'
        mid.write_bytes(b'MThd'+struct.pack('>IHHH', 6, 0, 1, 480)+b'MTrk'+struct.pack('>I', len(events))+events)
        subprocess.run([ROOT/'build/mss2wav', '--rate', str(rate), '--profile', profile, mid, wav],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        with wave.open(str(wav)) as w:
            return np.frombuffer(w.readframes(len(notes)*frames), '<i2').reshape(len(notes), frames)


def probes(profile):
    notes = [(i, k) for i in range(128) for k in ((36, 48, 60) if i//8 == 4 else (48, 60, 72))]
    return render_notes(profile, notes, 576, 384).astype(float).reshape(128, 3, RATE)


def distances(power):
    db = np.maximum(-40, 10*np.log10(power/power.max(axis=1, keepdims=True)+1e-12))
    return np.sqrt(np.mean((db[:, None]-db)**2, axis=2))


def duplicates(x, check):
    y = x[np.arange(128), [2 if i//8 == 4 else 1 for i in range(128)]]
    spectrum = abs(np.fft.rfft(y[:, :7200]*np.hanning(7200)))**2
    edges = np.searchsorted(np.fft.rfftfreq(7200, 1/RATE), 100*2**(np.arange(21)/3))
    bands = distances(np.add.reduceat(spectrum, edges, axis=1))
    env = distances((y.reshape(128, 100, -1)**2).mean(2))
    for i, j in zip(*np.triu_indices(128, 1)):
        check(f'pair {i}/{j} ({bands[i,j]:.2f}, {env[i,j]:.2f})', max(bands[i,j], env[i,j]), 2.5, np.inf)


def release_ms(env, gate):
    above = np.flatnonzero(env[gate:] >= env.max()*.001)
    return 10*(above[-1]+1) if above.size else 0


def sustained(profile, check):
    # Measure after the transient, with a further 800 ms after note-off.
    notes = [(i, 60) for i in range(128)]
    short = render_notes(profile, notes, 288, 768)
    held = render_notes(profile, notes, 3072, 768)
    for i, samples in enumerate(held):
        x = samples.astype(float)
        label = f'GM{i}'
        env = np.sqrt(np.mean(x.reshape(-1, 240)**2, axis=1))
        early = np.sqrt(np.mean(short[i].astype(float).reshape(-1, 240)**2, axis=1))
        release = max(release_ms(early, 30), release_ms(env, 320))
        check(label+' release ms', release, 0, RELEASE_MS[i//8])
        hold = x[RATE//2:3*RATE]
        power = abs(np.fft.rfft(hold))**2
        infra = np.sqrt(power[1:50].sum()/(power.sum()+1e-9))
        check(label+' infra', infra, 0, .15)
        # Ignore natural monotone decay. Measure recovery from the quietest
        # preceding 50 ms frame, with a floor 40 dB below the note peak.
        rms = np.sqrt(np.mean(hold.reshape(-1, 1200)**2, axis=1))
        db = 20*np.log10(np.maximum(rms, env.max()*.01)+1e-9)
        ripple = max(db-np.minimum.accumulate(db))
        check(label+' ripple', ripple, 0, 6)
        print('hold', i, release, round(infra, 3), round(ripple, 2))


def continuity(profile, check):
    keys = range(45, 97)
    for start in range(0, 128, 8):
        notes = [(i, k) for i in range(start, start+8) for k in keys]
        audio = render_notes(profile, notes, 480, 0).reshape(8, len(keys), -1)
        for i, row in enumerate(audio, start):
            centers, fundamentals = [], []
            for k, samples in zip(keys, row):
                x = samples[RATE//10:].astype(float)
                f = f0_of(k)
                centers.append(np.log2(centroid(x)/f))
                fundamentals.append(fundamental_db(x, f))
                if k in (45, 52, 64, 76):
                    check(f'GM{i} edge {k}', edge(x), 0, 3.5 if k < 76 else 4.5)
            for name, values, limit in [('octaves', centers, .55), ('fund dB', fundamentals, 6)]:
                jumps = abs(np.diff(values))
                check(f'GM{i} {name} at {45+np.argmax(jumps)}', max(jumps), 0, limit)
            print('step', i, round(max(abs(np.diff(centers))), 3), round(max(abs(np.diff(fundamentals))), 2))


# Minimum 300 ms level relative to the loudest 10 ms window, in dB.
CYMBAL_FLOOR = {49: -15, 51: -20, 52: -22, 53: -25, 55: -24, 57: -15, 59: -22}
# Open hat, vibraslap, long whistle, long guiro, open cuica and open triangle.
RINGING_KEYS = set(CYMBAL_FLOOR) | {46, 58, 72, 74, 79, 81}


def drum_timing(profile, kit, check):
    toms = [41, 43, 45, 47, 48, 50]
    for a, b in zip(toms, toms[1:]):
        check(f'toms {a}/{b}', kit[b]['f_mid'] / max(1, kit[a]['f_mid']), 1.08, 1.4)
    # Same-key retriggers choke the first hit. Measure its unchoked level
    # immediately BEFORE the next onset, so the new hit cannot mask it.
    for k, x in enumerate(render(str(profile)), 35):
        rms = np.sqrt(np.mean(x.reshape(-1, SR//100)**2, axis=1))
        db = 20*np.log10(rms/(max(rms)+1e-9)+1e-10)
        if k not in RINGING_KEYS:
            check(f'D{k} repeat dB', db[9], -210, -12)
        else:
            print('ring', k, round(db[10], 2), round(db[30], 2))
            if k in CYMBAL_FLOOR:
                check(f'D{k} cymbal at 300 ms', db[30], CYMBAL_FLOOR[k], -6)
