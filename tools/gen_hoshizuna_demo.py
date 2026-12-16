# SPDX-License-Identifier: MIT
"""星砂 / 23:59 — original 12-bar SMAF ringtone, 4 ms ticks."""
from pathlib import Path

from gen_canon_ringtone import Song
from gen_voice_probe import TICK_MS, chunk, crc16, opda

# E major, IV V iii vi / ii V I. Durations in sixteenths.
HOOK = [
    [(76, 3), (83, 1), (81, 2), (76, 2), (73, 3), (76, 1), (80, 2), (78, 2)],
    [(75, 2), (78, 2), (83, 3), (85, 1), (83, 4), (0, 2), (78, 2)],
    [(80, 3), (83, 1), (87, 2), (83, 2), (85, 3), (80, 1), (76, 2), (73, 2)],
    [(78, 2), (76, 2), (75, 2), (71, 2), (76, 6), (0, 2)]
]
CHORDS = [(45, 61, 64, 68), (47, 63, 66, 71), (44, 59, 63, 66), (49, 61, 64, 68),
          (42, 57, 61, 64), (47, 59, 63, 66), (40, 56, 59, 64), (40, 59, 64, 68)]
STEP = 27


def compose():
    s = Song()
    for ch, prog in enumerate([10, 80, 81, 4, 38, 48, 9, 12]):
        s.raw(0, bytes([0xc0 | ch, prog]))

    def play(t, ch, key, vel, dur):
        s.note(t*STEP, ch, key, vel, round(dur*STEP))

    for part in range(3):
        start = part*64
        for bar, phrase in enumerate(HOOK):
            t = start + bar*16
            for key, length in phrase:
                if key:
                    play(t, part, key, 114 if length > 2 else 105, length*.91)
                    if part == 2 and length >= 3:
                        play(t, 6, key, 81, 1.5)
                    if part == 0 and length >= 3:
                        play(t+3, 3, key-12, 57, 2)
                t += length
        for i, (root, a, b, c) in enumerate(CHORDS):
            t = start + i*8
            if part == 0:
                for j, key in enumerate([a, b, c, b]):
                    play(t+2*j, 7, key, 76-j*4, 2)
                continue
            for off, key, dur in [(0, root, 3), (3, root+12, 1), (6, root+12, 2)]:
                play(t+off, 4, key, 103 if not off else 86, dur)
            for key in (a, b, c):
                play(t+2, 3, key, 73, 2)
                if part == 2:
                    play(t, 5, key, 61, 8)
            play(t, 9, 36, 109, 2)
            play(t+4, 9, 38 if part == 1 else 40, 100, 2)
            for off in range(0, 8, 2):
                play(t+off, 9, 46 if off == 6 and i%2 else 42, 67 if off%4 else 54, 1)
            if part == 2:
                play(t+3, 9, 36, 81, 1)
        if part == 1:
            for j, key in enumerate([50, 47, 45, 41]):
                play(start+60+j, 9, key, 84+j*5, 1)
        if part == 2:
            play(start, 9, 49, 87, 4)
    for j, key in enumerate([76, 83, 88]):
        play(192+j, 0, key, 90+j*8, 5)
    return smaf(s, 202*STEP)


def dawn():
    """05:12. Two eight-bar phrases in 6/8, then a three-note sign-off."""
    s = Song()
    for ch, program in enumerate((80, 73, 10, 4, 38, 48)):
        s.raw(0, bytes([0xc0 | ch, program]))

    def note(t, ch, key, v, length):
        s.note(round(t*40), ch, key, v, round(length*40))

    # Bass, broken chord, melody (eighth-note offsets, pitch, length).
    bars = [
        (43, (59, 62, 69), [(0, 83, 2), (2, 81, 1), (3, 79, 2), (5, 74, 1)]),
        (42, (57, 62, 66), [(0, 78, 3), (3, 74, 1), (4, 78, 1), (5, 81, 1)]),
        (40, (55, 59, 66), [(0, 83, 1.5), (1.5, 86, .5), (2, 83, 1), (3, 79, 3)]),
        (38, (54, 57, 62), [(0, 78, 2), (2, 74, 1), (3, 69, 1), (4, 74, 2)]),
        (48, (55, 59, 64), [(0, 76, 2), (2, 79, 1), (3, 83, 2), (5, 81, 1)]),
        (47, (55, 59, 62), [(0, 79, 3), (3, 74, 1), (4, 71, 1), (5, 74, 1)]),
        (45, (55, 60, 64), [(0, 76, 2), (2, 79, 1), (3, 84, 2), (5, 83, 1)]),
        (38, (54, 60, 62), [(0, 81, 3), (3, 78, 2), (5, 81, 1)])]
    for i in range(16):
        root, chord, line = bars[i % 8]
        if i == 15:
            root, chord, line = 43, (55, 59, 62), [(0, 81, 2), (2, 78, 1), (3, 79, 3)]
        t = 6*i
        for beat, key, dur in line:
            reply = i in (1, 3, 5, 9, 11, 13) and beat >= 3
            note(t+beat, int(reply), key, 111 if dur >= 2 else 100, dur)
            if i >= 8 and beat == 0:
                note(t, 2, key, 81, 1.5)
        for j, key in enumerate((*chord, chord[1], chord[2], chord[1])):
            note(t+j, 2 if i < 8 else 3, key, 68 if j%3 else 78, .92)
        if i >= 4:
            note(t, 4, root, 100, 2)
            note(t+3, 4, root+12, 81, 1.5)
            note(t, 9, 36, 99, 1)
            note(t+3, 9, 38, 91, 1)
        if i >= 8:
            for j in (0, 2, 3, 5):
                note(t+j, 9, 42, 61 if j%3 else 48, .5)
            for key in chord:
                note(t, 5, key, 57, 5)
    for j, key in enumerate((79, 86, 91)):
        note(96+j, 2, key, 94, 4)
    return smaf(s, 104*40)


def smaf(s, end):
    status = bytes([0x40]*9 + [0] + [0x40]*6)
    track = bytes([2, 0, 2, 2]) + status + chunk(b'Mtsq', s.build(end))
    body = (chunk(b'CNTI', bytes([0, 0x34, 1, 0xfd, 0])) +
            chunk(b'OPDA', opda(end*TICK_MS)) + chunk(b'MTR\x06', track))
    data = b'MMMD' + (len(body)+2).to_bytes(4, 'big') + body
    return data + crc16(data).to_bytes(2, 'big')


if __name__ == '__main__':
    Path('examples/hoshizuna.mmf').write_bytes(compose())
    Path('examples/hoshizuna-dawn.mmf').write_bytes(dawn())
