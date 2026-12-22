#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["unicorn", "numpy", "lz4"]
# ///
"""A float function of the SDK that the host computes instead (runtime/sdk/ov/ov_math.c), against the SDK's own code in
Unicorn, over millions of inputs, for each version of the game.

Why: the game computes on these results, so the host's have to be the console's bit for bit, and a sum fused where the
console's compiler did not fuse it moves one result in about 10^8: a unit test with fixed results does not see it.
#1326 (powf) had been compared with 1.9.0's SDK only; the game also runs here as 1.0.0 and 1.8.0. The runtime's file is
built as it is, with a stand-in host.h, and its observer called as the game would; what it leaves to rt_original is
counted, not compared. Inputs by turns: x in [0, 1) with y = 1.5 (the game's), any normal x with y in +-4, x near 1 with
a large y, and any bits at all.

What it sees, on copies of powf with one coefficient off (12 million inputs, 22/12/2026): 260 results differ at one part
in 2^30, 26 at 2^33, 2 at 2^36; at 2^40, none in 16 million. More inputs see smaller errors.

Usage: uv run --script tools/cpu/sdk_math_diff.py --sdk GAME/exefs/sdk [--sdk ...] [--fn powf] [--args 2]
           [--millions 32] [--seed 1] [--source runtime/sdk/ov/ov_math.c]
Needs clang on an x86-64 host with FMA. Exit 1 when a result differs, with the first ones.
"""

from __future__ import annotations

import argparse
import ctypes
import struct
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from unicorn import Uc, UcError
from unicorn import arm64_const as uca
from unicorn.unicorn_const import UC_ARCH_ARM64, UC_MODE_ARM

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "recomp"))
from nso import R_AARCH64_ABS64, R_AARCH64_GLOB_DAT, R_AARCH64_JUMP_SLOT, R_AARCH64_RELATIVE, Nso  # noqa: E402

BATCH = 1 << 20
BASE, CODE, IN, OUT, STACK = 0x10000000, 0x1000, 0x40000000, 0x50000000, 0x60000000
# loop: ldp s0, s1, [x19], #8; blr x20; str s0, [x21], #4; subs x22, x22, #1; b.ne loop
LOOP = struct.pack("<5I", 0x2CC10660, 0xD63F0280, 0xBC0046A0, 0xF10006D6, 0x54FFFF81)
HOST_H = """
#pragma once
#include <stdint.h>
typedef struct { float s[2], ret; int original; } Cpu;
static inline float arg_s(Cpu *c, int i) { return c->s[i]; }
static inline void ret_s(Cpu *c, float v) { c->ret = v; }
static inline uint64_t rt_original(Cpu *c) { c->original = 1; return 0; }
#define HOST_OBSERVER(sym, fn) __attribute__((unused)) static void (*const seen_##fn)(Cpu *) = fn
"""
MAIN_C = """
#include "%s"
void run(const float *in, float *out, uint8_t *host, long n) {
    for (long i = 0; i < n; i++) {
        Cpu c = {.s = {in[2 * i], in[2 * i + 1]}};
        obs_%s(&c);
        out[i] = c.ret, host[i] = !c.original;
    }
}
"""


def build(tmp: Path, source: Path, fn: str) -> Path:
    (tmp / "host.h").write_text(HOST_H, encoding="utf-8")
    (tmp / "main.c").write_text(MAIN_C % (source.resolve(), fn), encoding="utf-8")
    lib = tmp / "host.so"
    flags = ["-std=gnu11", "-O2", "-march=x86-64-v3", "-shared", "-fPIC", "-I", str(tmp)]
    subprocess.run(["clang", *flags, "-o", str(lib), str(tmp / "main.c")], check=True)
    return lib


def load(sdk: Path, fn: str) -> tuple[Uc, int]:
    """The SDK in an emulator, relocated against itself, and the function's address."""
    nso = Nso(str(sdk))
    defined = {name: value for name, _, shndx, value, _ in nso.syms if shndx and value}
    if fn not in defined:
        sys.exit(f"{sdk}: defines no {fn}")
    image = bytearray(nso.image)
    for off, kind, sym, addend in nso.relocs:
        if kind == R_AARCH64_RELATIVE:
            value = BASE + addend
        elif kind in (R_AARCH64_ABS64, R_AARCH64_GLOB_DAT, R_AARCH64_JUMP_SLOT):
            value = BASE + defined.get(nso.syms[sym][0], 0) + addend
        else:
            continue
        struct.pack_into("<Q", image, off, value)
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    uc.ctl_set_cpu_model(uca.UC_CPU_ARM64_MAX)
    uc.mem_map(BASE, (len(image) + 0xFFFF) & ~0xFFFF)
    uc.mem_write(BASE, bytes(image))
    for at, size in ((0, 0x10000), (IN, BATCH * 8), (OUT, BATCH * 4), (STACK, 0x20000)):
        uc.mem_map(at, size)
    uc.mem_write(CODE, LOOP)
    return uc, BASE + defined[fn]


def inputs(rng: np.random.Generator, turn: int, args: int) -> np.ndarray:
    a = np.empty((BATCH, 2), np.float32)
    if turn == 0:
        a[:, 0], a[:, 1] = rng.random(BATCH), 1.5
    elif turn == 1:
        a[:, 0] = rng.integers(0x00800000, 0x7F800000, BATCH, np.uint32).view(np.float32)
        a[:, 1] = rng.random(BATCH) * 8 - 4
    elif turn == 2:
        a[:, 0], a[:, 1] = 1 + (rng.random(BATCH) - 0.5) * 1e-2, rng.normal(size=BATCH) * 2000
    else:
        a = rng.integers(0, 1 << 32, (BATCH, 2), np.uint32).view(np.float32)
    if args == 1:
        a[:, 1] = 0
    return a


def compare(sdk: Path, lib: Path, fn: str, args: int, millions: int, seed: int) -> tuple[str, int]:
    uc, address = load(sdk, fn)
    host = ctypes.CDLL(str(lib))
    rng = np.random.default_rng(seed)
    on_host = different = 0
    lines: list[str] = []
    for batch in range(millions):
        a = inputs(rng, batch % 4, args)
        uc.mem_write(IN, a.tobytes())
        for reg, value in (("X19", IN), ("X20", address), ("X21", OUT), ("X22", BATCH), ("SP", STACK + 0x10000)):
            uc.reg_write(getattr(uca, f"UC_ARM64_REG_{reg}"), value)
        try:
            uc.emu_start(CODE, CODE + len(LOOP))
        except UcError as e:
            sys.exit(f"{sdk}: {e} at sdk+{uc.reg_read(uca.UC_ARM64_REG_PC) - BASE:#x}")
        want = np.frombuffer(uc.mem_read(OUT, BATCH * 4), np.uint32)
        out, ours = np.zeros(BATCH, np.float32), np.zeros(BATCH, np.uint8)
        host.run(*(ctypes.c_void_p(x.ctypes.data) for x in (a, out, ours)), ctypes.c_long(BATCH))
        got, on = out.view(np.uint32), ours.astype(bool)
        bad = np.flatnonzero(on & (got != want))
        on_host, different = on_host + int(on.sum()), different + len(bad)
        for i in bad[: max(0, 8 - len(lines))]:
            lines.append(f"  {fn}({float(a[i, 0]).hex()}, {float(a[i, 1]).hex()}): host {got[i]:#x}, SDK {want[i]:#x}")
    head = f"{sdk}: {fn} at sdk+{address - BASE:#x}: {millions * BATCH} inputs, {on_host} on the host, {different} different"
    return "\n".join([head, *lines]), different


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sdk", type=Path, action="append", required=True, help="a version's exefs/sdk; repeat for more")
    p.add_argument("--fn", default="powf", help="the SDK's function; obs_<fn> is the host's (default powf)")
    p.add_argument("--args", type=int, choices=(1, 2), default=2, help="how many floats it takes (default 2)")
    p.add_argument("--millions", type=int, default=32, help="batches of 2^20 inputs per version (default 32)")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--source", type=Path, default=ROOT / "runtime/sdk/ov/ov_math.c")
    a = p.parse_args()
    failed = 0
    with tempfile.TemporaryDirectory() as tmp, ProcessPoolExecutor() as pool:
        lib = build(Path(tmp), a.source, a.fn)
        for job in [pool.submit(compare, sdk, lib, a.fn, a.args, a.millions, a.seed) for sdk in a.sdk]:
            text, different = job.result()
            print(text)
            failed += different
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
