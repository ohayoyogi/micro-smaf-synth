# SPDX-License-Identifier: MIT
"""K-weighted program and stem comparisons for Nijishizuku, in relative dB."""
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np


import gen_canon_rock as rock
from audit_nijishizuku import ROOT, render_notes
from measure_drums import SR, k_weight


def program_levels(profile):
    notes = []
    for i in range(112):
        keys = (60, 64, 67, 72)
        if 32 <= i <= 39:
            keys = (28, 33, 38, 43)
        elif i in (29, 30):
            keys = (45, 52, 57, 64)
        notes.extend((i, k) for k in keys)
    # 600 ms held, 400 ms rest. Reset both K-weighting stages per note.
    audio = render_notes(profile, notes, 576, 384, rate=SR)
    weighted = k_weight(audio[:, :3*SR//10])
    levels = 10*np.log10(np.mean(weighted.reshape(112, 4, -1)**2, axis=(1, 2)))
    return levels - levels.mean()


def riff():
    """Same eight eighths for each bass, alternating the two distorted guitars."""
    song = rock.Song()
    tick = 0
    for bass in range(32, 40):
        song.raw(tick, bytes([0xc0 | rock.BASS, bass]))
        song.raw(tick, bytes([0xc0 | rock.GUITAR, 29 + bass % 2]))
        for root in (33, 33, 36, 31, 28, 28, 31, 35):
            song.note(tick, rock.BASS, root, 100, rock.EIGHTH)
            for interval in (12, 19):
                song.note(tick, rock.GUITAR, root+interval, 100, rock.EIGHTH)
            tick += rock.EIGHTH
    return song, tick + rock.QUARTER


def stem(profile, song, end, channels):
    from scipy.signal import butter, sosfilt

    # Keep the original control events, timing and pan of the selected parts.
    part = rock.Song()
    part.ev = [event for event in song.ev if (event[2][0] & 15) in channels]
    with tempfile.TemporaryDirectory() as tmp:
        mmf, wav = Path(tmp)/'part.mmf', Path(tmp)/'part.wav'
        mmf.write_bytes(rock.smaf(part, end))
        subprocess.run([ROOT/'build/mss2wav', '--rate', str(SR), '--voices', '16',
                        '--stereo', '--profile', profile, mmf, wav], check=True, stderr=subprocess.PIPE)
        with wave.open(str(wav)) as f:
            audio = np.frombuffer(f.readframes(f.getnframes()), '<i2').reshape(-1, 2).T
    weighted = k_weight(audio)
    small = sosfilt(butter(4, 400, 'highpass', fs=SR, output='sos'), weighted)
    return 10*np.log10([np.mean(x*x) for x in (weighted, small)])


def measure_balance(profile):
    levels = program_levels(profile)
    result = {'bass': levels[32:40].mean(), 'guitar': levels[29:31].mean(), 'saw': levels[81]}
    for name, (song, end) in [('riff', riff()), ('canon-rock', rock.arrangement())]:
        bass = stem(profile, song, end, {rock.BASS})
        guitar = stem(profile, song, end, {rock.GUITAR, rock.GUITAR2})
        result[name], result[name+' HP400'] = bass - guitar
    return result


# Centers from the selected mix, not from the RMS of the full arrangement.
CENTERS = {'bass': -2.4, 'guitar': 0.9, 'saw': 0.1,
           'riff': -6.2, 'riff HP400': -9.9, 'canon-rock': -7.9, 'canon-rock HP400': -14.7}


def audit_balance(profile, check):
    for name, value in measure_balance(profile).items():
        center = CENTERS[name]
        print(f'balance {name} {value:+.2f} dB')
        check('balance '+name, value, center-1.5, center+1.5)


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Report balance without applying Nijishizuku limits.')
    parser.add_argument('profiles', type=Path, nargs='+')
    for path in parser.parse_args().profiles:
        print(path)
        for label, db in measure_balance(path).items():
            print(f'  {label}: {db:+.2f} dB')
