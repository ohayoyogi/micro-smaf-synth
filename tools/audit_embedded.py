# SPDX-License-Identifier: MIT
"""Compare embedded-only SMAF test tones with Classic as the independent baseline."""
import subprocess
import tempfile
import wave
from pathlib import Path

from gen_voice_probe import chunk, crc16, op, voice_bytes, vlq
from profile_lib import SILENT

ROOT = Path(__file__).resolve().parents[1]


def ma3(data):
    # Inverse of embedded.c vm3_to_vm5. Each flag byte carries the high
    # bits of the last six bytes in the group. Byte one is always 7-bit.
    data = data.ljust(31, b'\0')
    out = bytearray()
    for start in range(0, 31, 7):
        group = data[start:start+7]
        assert group[0] < 128
        out.append(sum((b >> 7) << (5-i) for i, b in enumerate(group[1:])))
        out.extend(b & 127 for b in group)
    return bytes(out)


def probe(fmt, count):
    handy = fmt == 'MA-2'
    setup, seq = bytearray(), bytearray()
    waves = range(8) if handy else [w for w in range(32) if w not in SILENT]
    for pc, ws in enumerate(waves):
        alg = 0 if count == 2 else 5  # One or two FM pairs.
        wait = 120 if pc else 0
        if handy:
            body = bytes([0x43, 3, 0, 2, pc, 0x50 | alg, 1])
            body += bytes([0x24, 0x98, 0xf4, 108, 0, 0x15, 0x96, 0xe2, 9, ws | 8])
            if count == 4:
                body += bytes([0x34, 0x97, 0xf5, 120, 0, 0x24, 0x96, 0xe3, 48, 0])
            setup.extend(bytes([255, 240, len(body)+1])+body+b'\xf7')
            seq.extend([wait, 0, 0x31, 2, 0, 0, 0x30, pc, 0, 0x29, 72])
        else:
            ops = [op(multi=2, tl=27, dr=8, sl=4, fb=2),
                   op(ws=ws, ar=14, dr=6, sl=2, rr=9, ksr=1, ksl=1, eam=1, dam=1)]
            if count == 4:
                ops += [op(multi=3, tl=30), op(multi=2, tl=12, dt=2, rr=9)]
            data = voice_bytes(alg, ops, lfo=pc % 4)
            version = 7 if fmt == 'VM5' else 6
            body = bytes([0x43, 0x79, version, 127, 1, 124, 0, pc, 0, 0])
            body += (data if version == 7 else ma3(data)) + b'\xf7'
            setup.extend(b'\xf0'+vlq(len(body))+body)
            seq.extend([wait, 176, 0, 124, 0, 176, 32, 0, 0, 192, pc,
                        0, 144, 55+pc % 13, 80+pc % 40, 72])
    seq.extend(b'\x78\xff\0\0\0\0\0' if handy else b'\x78\xff\x2f\0')
    header = bytes([0, 0, 2, 2, 0, 0]) if handy else bytes([2, 0, 2, 2])+bytes([64]*16)
    track = header + chunk(b'Mtsu', setup) + chunk(b'Mtsq', seq)
    body = chunk(b'CNTI', bytes([0, 52, 1, 253, 0])) + chunk(b'MTR\x01', track)
    data = b'MMMD' + (len(body)+2).to_bytes(4, 'big') + body
    return data + crc16(data).to_bytes(2, 'big'), len(waves)


def pcm(mid, profile=None):
    wav = mid.with_suffix('.wav')
    args = ['--profile', profile] if profile else []
    subprocess.run([ROOT/'build/mss2wav', '--rate', '24000', '--stereo', *args, mid, wav],
                   check=True, stderr=subprocess.PIPE)
    with wave.open(str(wav)) as f:
        return f.readframes(f.getnframes())


def common(blob):
    # MSPF v4 layout in src/profile.c. Skip header length, drum velocity,
    # drum gain, bank and drum blocks. Include the old-class extension.
    return blob[:8], blob[12:33324], blob[33580:33974], blob[33976:34328], blob[-12:]


def audit_embedded(profile):
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        ref = ROOT/'profiles/classic.mspf'
        if common(ref.read_bytes()) != common(Path(profile).read_bytes()):
            failures.append('shared MSPF tables or constants differ')
        mobile = {}
        for fmt in ('VM5', 'MA-3', 'MA-2'):
            for count in (2, 4):
                mid = Path(tmp)/f'{fmt}-{count}.mmf'
                data, n = probe(fmt, count)
                mid.write_bytes(data)
                baseline = pcm(mid, ref)
                if fmt == 'VM5':
                    mobile[count] = baseline
                elif fmt == 'MA-3' and baseline != mobile[count]:
                    failures.append(f'{mid.name} packing differs from VM5')
                stride = 120*4*24*4  # 4 ms ticks, stereo signed 16-bit
                if not all(any(baseline[i*stride:i*stride+stride//2]) for i in range(n)):
                    failures.append(f'{mid.name} silent segment')
                for name, path in [('built-in', None), ('Nijishizuku', profile)]:
                    if baseline != pcm(mid, path):
                        failures.append(f'{mid.name} {name} PCM differs from Classic')
                print('embedded', fmt, count, n)
    return failures
