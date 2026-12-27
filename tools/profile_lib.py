# SPDX-License-Identifier: MIT
"""Writes a profile blob (include/mss/mss.h, mss_profile_parse) from its parts."""
import os
import re
import struct

import numpy as np

SILENT = (15, 23, 31)


def write_blob(path, wave, atk_us, dec_us, sl_level, vel_gain, drum_vel_gain, ksl_att, am_gain, lfo_hz_q8, dt_q20,
               pitch_q16, emb_gain_q14, output_gain_q15, drum_gain_q12, ksr_base, ksr_span, pm_shift=19, fb_shift=6, held_note=0,
               gm_bank=b"", drum_rate_hz=None, drum_idx=None, drum_pcm=b"",
               drum_key_gain_q10=None, drum_clip=1 << 24,
               pm_scale_q8=256, old_drum_headroom_q8=1024, old_drum_ceiling_q15=18527, old_master=0):
    """wave: 32x512 int16-able; atk_us, dec_us: 32 uint32; sl_level: 16 uint16; vel_gain, drum_vel_gain: 128 uint16;
    ksl_att: 3x128 uint8; am_gain: 5x33 uint16; lfo_hz_q8, dt_q20: 4 uint16; the rest are scalars (the fields of
    mss_profile); gm_bank: the bytes of a voice bank (MSVB) or empty; drums: drum_rate_hz (47 uint16), drum_key_gain_q10 (47 uint16, default 1024), drum_clip (uint32), drum_idx (47x3x2
    uint32: byte offset, nibbles) and drum_pcm (bytes), or none of them for the drums built into the library.
    pm_scale_q8, old_drum_headroom_q8, old_drum_ceiling_q15 and old_master are the fields of version 4 (the last 12 bytes)."""
    parts = [
        np.asarray(wave, "<i2").reshape(32, 512).tobytes(),
        np.asarray(atk_us, "<u4").reshape(32).tobytes(),
        np.asarray(dec_us, "<u4").reshape(32).tobytes(),
        np.asarray(sl_level, "<u2").reshape(16).tobytes(),
        np.asarray(vel_gain, "<u2").reshape(128).tobytes(),
        np.asarray(drum_vel_gain, "<u2").reshape(128).tobytes(),
        np.asarray(ksl_att, "u1").reshape(3, 128).tobytes(),
        struct.pack("<IHHBBH", pitch_q16, emb_gain_q14, output_gain_q15, ksr_base, ksr_span, drum_gain_q12),
        bytes([pm_shift, fb_shift, held_note, 0]),
        np.asarray(lfo_hz_q8, "<u2").reshape(4).tobytes(),
        np.asarray(dt_q20, "<u2").reshape(4).tobytes(),
        np.asarray(am_gain, "<u2").reshape(5, 33).tobytes() + b"\0\0",
        struct.pack("<I", len(gm_bank)) + bytes(gm_bank) + b"\0" * (-len(gm_bank) % 4),
    ]
    if drum_rate_hz is None:
        parts.append(struct.pack("<I", 0))
    else:
        gain = [1024] * 47 if drum_key_gain_q10 is None else drum_key_gain_q10
        block = (struct.pack("<I", drum_clip) + np.asarray(drum_rate_hz, "<u2").reshape(47).tobytes() + b"\0\0" +
                 np.asarray(gain, "<u2").reshape(47).tobytes() + b"\0\0" +
                 np.asarray(drum_idx, "<u4").reshape(47, 3, 2).tobytes() + bytes(drum_pcm))
        parts.append(struct.pack("<I", len(block)) + block)
    parts.append(struct.pack("<HHHB5x", pm_scale_q8, old_drum_headroom_q8, old_drum_ceiling_q15, old_master))
    body = b"".join(parts)
    total = 12 + len(body)
    with open(path, "wb") as f:
        f.write(b"MSPF" + bytes([4, 0, 0, 0]) + struct.pack("<I", total) + body)
    return total


def c_array(text, name):
    """The numbers of the first C array called name in a C source."""
    i = text.index(name)
    i = text.index("{", i)
    depth, j = 0, i
    while True:
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                break
        j += 1
    return [int(x) for x in re.findall(r"-?\d+", text[i:j])]


def read_drum_inc(directory):
    """Return the rate, index and PCM tuple used by external bank builders."""
    kit = read_drum_block(directory)
    return kit["drum_rate_hz"], kit["drum_idx"], kit["drum_pcm"]


def read_drum_block(directory):
    """Keyword arguments for write_blob, including per-key gains when present."""
    def numbers(name):
        with open(os.path.join(directory, name)) as f:
            text = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
        return [int(x, 0) for x in re.findall(r"0x[0-9a-fA-F]+|\b\d+\b", text)]

    result = dict(drum_rate_hz=numbers("drum_pcm_rate.inc"), drum_idx=numbers("drum_pcm_idx.inc"),
                  drum_pcm=bytes(numbers("drum_pcm_data.inc")))
    if os.path.isfile(os.path.join(directory, "drum_pcm_gain.inc")):
        result["drum_key_gain_q10"] = numbers("drum_pcm_gain.inc")
    return result
