#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Runs the bare-metal harness under Unicorn and estimates the cycle cost on Cortex-M0+ / M33.

  run.py --cpu m0plus|m33 build-dir [--voices N] [--max-seconds S] [--stress-only] [--rate HZ]

Each executed basic block is priced with a per-instruction cycle table (ARM Cortex-M0+ and
Cortex-M33 technical reference manuals). Code and data are treated as zero-wait-state memory;
flash (XIP) cache misses, bus contention and DMA are not modelled, so the result is a lower bound.
"""
import argparse
import bisect
import re
import struct
import sys

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS, CS_OP_REG
from capstone import CS_GRP_JUMP, CS_GRP_CALL, CS_GRP_RET, CS_GRP_BRANCH_RELATIVE
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn import arm_const as A

FLASH, FLASH_SIZE = 0x10000000, 4 << 20
RAM, RAM_SIZE = 0x20000000, 512 << 10
RATE = 22050
CHUNK = 256
M_LOAD0, M_LOAD1, M_CALL0, M_CALL1, M_SONG_END, M_SONG_BEGIN = 1, 2, 3, 4, 5, 6


def reglist_count(op_str):
    m = re.search(r"\{(.*)\}", op_str)
    return len(m.group(1).split(",")) if m else 1


def load_op(mn):
    return mn.startswith(("ldr", "ldm", "pop", "tbb", "tbh")) and not mn.startswith("ldrex")


def cost_m0plus(insn, is_branch, cond):
    """(cycles when not taken / straight-line, cycles when taken)."""
    mn = insn.mnemonic
    if mn in ("push",):
        return 1 + reglist_count(insn.op_str), None
    if mn == "pop":
        n = reglist_count(insn.op_str)
        if "pc" in insn.op_str:
            return None, 3 + n
        return 1 + n, None
    if mn.startswith(("ldm", "stm")):
        return 1 + reglist_count(insn.op_str), None
    if mn.startswith(("ldr", "str")):
        return 2, None
    if mn == "bl" or mn == "blx":
        return None, 4
    if mn == "bx":
        return None, 3
    if is_branch:
        return (1, 2) if cond else (None, 2)
    if mn in ("dmb", "dsb", "isb"):
        return 4, None
    if mn == "mov" and insn.op_str.startswith("pc"):
        return None, 3
    return 1, None


def cost_m33(insn, is_branch, cond):
    mn = insn.mnemonic
    if mn == "push":
        return 1 + reglist_count(insn.op_str), None
    if mn == "pop":
        n = reglist_count(insn.op_str)
        if "pc" in insn.op_str:
            return None, 1 + n + 2
        return 1 + n, None
    if mn.startswith(("ldm", "stm")):
        return 1 + reglist_count(insn.op_str), None
    if mn.startswith("ldr"):
        return 2, None
    if mn.startswith("str"):
        return 1, None
    if mn in ("sdiv", "udiv"):
        return 6, None
    if mn in ("bl", "blx", "bx"):
        return None, 3
    if mn in ("tbb", "tbh"):
        return None, 5
    if mn in ("cbz", "cbnz"):
        return 1, 3
    if is_branch:
        return (1, 3) if cond else (None, 3)
    return 1, None


def main():
    global RATE
    ap = argparse.ArgumentParser()
    ap.add_argument("--cpu", choices=("m0plus", "m33"), required=True)
    ap.add_argument("build")
    ap.add_argument("--voices", type=int, default=16)
    ap.add_argument("--max-seconds", type=float, default=0)
    ap.add_argument("--stress-only", action="store_true")
    ap.add_argument("--clock-mhz", type=float, nargs="*")
    ap.add_argument("--rate", type=int, default=RATE, help="output rate the harness was built for (build.sh RATE=)")
    args = ap.parse_args()
    RATE = args.rate
    cost = cost_m0plus if args.cpu == "m0plus" else cost_m33
    clocks = args.clock_mhz or ([125.0, 133.0] if args.cpu == "m0plus" else [150.0])

    syms = []
    for line in open(args.build + "/symbols.txt"):
        parts = line.split()
        if len(parts) == 3 and parts[1] in "tTwW":
            syms.append((int(parts[0], 16) & ~1, parts[2]))
    syms.sort()
    sym_addr = [a for a, _ in syms]
    by_name = {n: a for a, n in syms}

    def name_at(addr):
        i = bisect.bisect_right(sym_addr, addr) - 1
        return syms[i][1] if i >= 0 else "?"

    sym_all = {}
    for line in open(args.build + "/symbols.txt"):
        parts = line.split()
        if len(parts) == 3:
            sym_all[parts[2].split(".")[0]] = int(parts[0], 16)

    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    uc.mem_map(FLASH, FLASH_SIZE)
    uc.mem_map(RAM, RAM_SIZE)
    uc.mem_write(FLASH, open(args.build + "/flash.bin", "rb").read())
    uc.mem_write(sym_all["cfg_voices"], struct.pack("<I", args.voices))
    max_frames = int(args.max_seconds * RATE) if args.max_seconds else 0xFFFFFFFF
    uc.mem_write(sym_all["cfg_max_frames"], struct.pack("<I", max_frames))
    if "cfg_stress_only" in sym_all:
        uc.mem_write(sym_all["cfg_stress_only"], struct.pack("<I", 1 if args.stress_only else 0))

    cs = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
    cs.detail = True
    from capstone import arm_const as CA

    block_cache = {}
    prof = {}  # function -> cycles

    def price(addr, size):
        key = (addr, size)
        r = block_cache.get(key)
        if r is not None:
            return r
        code = bytes(uc.mem_read(addr, size))
        base = 0
        last = None
        n = 0
        for insn in cs.disasm(code, addr):
            n += 1
            groups = insn.groups
            is_branch = any(g in groups for g in (CS_GRP_JUMP, CS_GRP_CALL, CS_GRP_RET, CS_GRP_BRANCH_RELATIVE))
            cond = is_branch and insn.cc not in (CA.ARM_CC_AL, CA.ARM_CC_INVALID)
            c_ns, c_t = cost(insn, is_branch, cond)
            last = (c_ns, c_t, insn.address + insn.size)
            if c_ns is not None and insn is not None:
                pass
            # all but the last instruction of a block are straight-line
            base_prev = base
            base += c_ns if c_ns is not None else (c_t or 1)
            last = (base_prev, c_ns, c_t, n)
        # cost split: everything before the last instruction, plus the last one's two outcomes
        if last is None:
            r = (0, 0, 0, 0)
        else:
            before, c_ns, c_t, count = last
            r = (before, c_ns if c_ns is not None else 0, c_t if c_t is not None else 0, count,
                 c_t is not None, c_ns is not None)
        block_cache[key] = r
        return r

    state = {"cycles": 0, "instr": 0, "prev": None}
    lock = state

    def flush(next_addr):
        p = state["prev"]
        if p is None:
            return
        addr, size, r = p
        before, c_ns, c_t, count, has_taken, has_ns = r
        fall = addr + size
        if has_taken and (not has_ns or next_addr != fall):
            cyc = before + c_t
        else:
            cyc = before + c_ns
        state["cycles"] += cyc
        state["instr"] += count
        fn = name_at(addr)
        prof[fn] = prof.get(fn, 0) + cyc

    def on_block(uc_, addr, size, user):
        flush(addr)
        state["prev"] = (addr, size, price(addr, size))

    uc.hook_add(UC_HOOK_BLOCK, on_block)

    marks = []

    def on_mark(uc_, addr, size, user):
        flush(0xFFFFFFFF)
        state["prev"] = None
        mid = uc_.reg_read(A.UC_ARM_REG_R0)
        arg = uc_.reg_read(A.UC_ARM_REG_R1)
        marks.append((mid, arg, state["cycles"], state["instr"], dict(prof) if mid in (M_SONG_BEGIN, M_SONG_END) else None))

    mark_addr = sym_all["bench_mark"] & ~1
    uc.hook_add(UC_HOOK_CODE, on_mark, begin=mark_addr, end=mark_addr)

    uc.reg_write(A.UC_ARM_REG_SP, RAM + RAM_SIZE - 16)
    start = sym_all["_start"] & ~1
    done = sym_all["bench_done"] & ~1
    try:
        uc.emu_start(start | 1, done)
    except Exception as e:  # noqa: BLE001
        print("emulation stopped:", e, "at pc", hex(uc.reg_read(A.UC_ARM_REG_PC)), file=sys.stderr)
        raise

    report(marks, clocks, args)


def report(marks, clocks, args):
    songs = []
    cur = None
    call0 = None
    for mid, arg, cyc, ins, snap in marks:
        if mid == M_SONG_BEGIN:
            cur = {"stress": arg, "calls": [], "snap0": snap, "cyc0": cyc, "ins0": ins}
        elif mid == M_LOAD0:
            cur["load0"] = cyc
        elif mid == M_LOAD1:
            cur["load"] = cyc - cur["load0"]
            cur["load_r"] = arg
            cur["render0"] = cyc
        elif mid == M_CALL0:
            call0 = cyc
        elif mid == M_CALL1:
            cur["calls"].append(cyc - call0)
        elif mid == M_SONG_END:
            cur["frames"] = arg
            cur["cyc1"] = cyc
            cur["ins1"] = ins
            cur["snap1"] = snap
            songs.append(cur)
    print(f"cpu {args.cpu}, {args.voices} voices, {RATE} Hz mono, {CHUNK}-frame calls")
    for i, s in enumerate(songs):
        calls = sorted(s["calls"])
        sec = s["frames"] / RATE
        total = sum(calls)
        per_frame = total / s["frames"]
        label = "stress" if s["stress"] else f"song {i}"
        print(f"\n{label}: {sec:.1f} s simulated, load {s['load']:,} cycles (result {s['load_r']})")
        print(f"  render: {per_frame:.0f} cycles/frame, {total / sec / 1e6:.2f} Mcycles per second of audio, "
              f"{s['ins1'] - s['ins0']:,} instructions (CPI {(s['cyc1'] - s['cyc0']) / max(1, s['ins1'] - s['ins0']):.2f} overall)")
        p50 = calls[len(calls) // 2] / CHUNK
        p99 = calls[int(len(calls) * 0.99)] / CHUNK
        worst = calls[-1] / CHUNK
        print(f"  per-frame cycles: median {p50:.0f}, p99 {p99:.0f}, worst call {worst:.0f}")
        for mhz in clocks:
            load = total / sec / (mhz * 1e6)
            print(f"  at {mhz:g} MHz: average {100 * load:.1f} % of one core, worst call {100 * worst * RATE / (mhz * 1e6):.1f} %")
        d = {}
        for k, v in s["snap1"].items():
            d[k] = v - s["snap0"].get(k, 0)
        top = sorted(d.items(), key=lambda kv: -kv[1])[:6]
        tot = sum(d.values())
        print("  hot spots: " + ", ".join(f"{k} {100 * v / tot:.0f}%" for k, v in top))


if __name__ == "__main__":
    main()
