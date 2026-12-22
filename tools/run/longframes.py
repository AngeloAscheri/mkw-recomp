#!/usr/bin/env python3
"""What a run's long frames were waiting for: for each, the busiest of the game's threads and the functions it ran.

Why: a profile of a whole race hides them. In fgfit1 (1.0.0, Radeon 660M, 22/12/2026) no function of the game passed
0.75 % of the samples, while single frames of 80-320 ms had one thread working with the others waiting; #1326's frame,
178 ms once a race, was one function and the powf it calls. Those are where a native function pays, and this lists them.

It joins a perf record of build/mkw with the run's MKW_FRAMES file by their clock (both CLOCK_MONOTONIC: perf record
-k mono). A frame counts as one thread's work when its replay took under half of it and one guest thread had samples
through a good part of it (--solo of the record's own rate). Kernel addresses show as [kernel]: page faults, mapping
and freeing memory; the record needs call stacks to say for whom.

Usage: uv run tools/run/longframes.py PERF FRAMES.tsv [--db build/bindb-190.sqlite] [--over 40] [--from FRAME]
           [--solo 0.5] [--top 12]
       --db: the binary DB of the version that ran (its names; f_<address> without one)
"""

from __future__ import annotations

import argparse
import bisect
import re
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

MAIN = 0x7000000000
SAMPLE = re.compile(r"^\s*(.+?)\s+(\d+)\s+(\d+\.\d+):\s+([0-9a-f]+)\s+(.*)$")


@dataclass(frozen=True)
class Sample:
    ms: float
    thread: str
    tid: int
    symbol: str


@dataclass(frozen=True)
class Frame:
    number: int
    end_ms: float
    ms: float
    replay_ms: float


@dataclass(frozen=True)
class Long:
    frame: Frame
    thread: str
    samples: int
    second: int
    symbols: Counter[str]


def parse_samples(text: str) -> list[Sample]:
    """`perf script -G -F comm,tid,time,ip,sym`, sorted by time."""
    out = []
    for line in text.splitlines():
        if m := SAMPLE.match(line):
            kernel = m[4].startswith("ffff") and len(m[4]) == 16
            out.append(Sample(float(m[3]) * 1e3, m[1], int(m[2]), "[kernel]" if kernel else m[5].strip()))
    return sorted(out, key=lambda s: s.ms)


def parse_frames(text: str) -> list[Frame]:
    """An MKW_FRAMES file (runtime/core/diag/frames.c), by its header's names."""
    head, *rows = (line.split("\t") for line in text.splitlines() if line)
    at = {name: i for i, name in enumerate(head)}
    return [
        Frame(int(r[at["frame"]]), float(r[at["host_ms"]]), float(r[at["interval_us"]]) / 1e3, float(r[at["replay_us"]]) / 1e3)
        for r in rows
    ]  # fmt: skip


def rate(samples: list[Sample]) -> float:
    """Samples a millisecond of a thread that never stops: the busiest thread-second's."""
    seconds = Counter((s.tid, int(s.ms // 1000)) for s in samples)
    return max(seconds.values(), default=0) / 1000


def long_frames(samples: list[Sample], frames: list[Frame], over: float, solo: float) -> list[Long]:
    times = [s.ms for s in samples]
    full = rate(samples)
    out = []
    for f in frames:
        if f.ms <= over or f.replay_ms >= f.ms / 2:
            continue
        threads: dict[int, Counter[str]] = defaultdict(Counter)
        names: dict[int, str] = {}
        for s in samples[bisect.bisect_left(times, f.end_ms - f.ms) : bisect.bisect_right(times, f.end_ms)]:
            if s.thread.startswith("guest"):
                threads[s.tid][s.symbol] += 1
                names[s.tid] = s.thread
        order = sorted(threads, key=lambda t: -threads[t].total())
        if order and threads[order[0]].total() >= solo * full * f.ms:
            second = threads[order[1]].total() if len(order) > 1 else 0
            out.append(Long(f, names[order[0]], threads[order[0]].total(), second, threads[order[0]]))
    return sorted(out, key=lambda x: -x.frame.ms)


def total_ms(found: list[Long]) -> Counter[str]:
    """Milliseconds of long frame per function: each frame's length shared by its thread's samples."""
    out: Counter[str] = Counter()
    for x in found:
        for symbol, n in x.symbols.items():
            out[symbol] += x.frame.ms * n / x.samples
    return out


def namer(db: Path | None):
    if not db:
        return lambda s: s
    rows = sorted(sqlite3.connect(db).execute("SELECT addr, module, coalesce(name, '') FROM func"))
    starts = [r[0] for r in rows]

    def name(symbol: str) -> str:
        m = re.match(r"f_([0-9a-f]{10})$", symbol)
        if not m:
            return symbol
        addr, module, known = rows[bisect.bisect_right(starts, int(m[1], 16)) - 1]
        return known or (f"main+{addr - MAIN:#x}" if module == "main" else f"{module} {addr:#x}")

    return name


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("perf", type=Path)
    p.add_argument("frames", type=Path)
    p.add_argument("--db", type=Path)
    p.add_argument("--over", type=float, default=40, help="ms a frame must pass (default 40)")
    p.add_argument("--from", type=int, default=0, dest="first", help="the first frame to look at")
    p.add_argument("--solo", type=float, default=0.5, help="part of the frame one thread must fill (default 0.5)")
    p.add_argument("--top", type=int, default=12)
    a = p.parse_args()
    cmd = ["perf", "script", "-i", str(a.perf), "-G", "-F", "comm,tid,time,ip,sym"]
    samples = parse_samples(subprocess.run(cmd, capture_output=True, text=True, errors="replace").stdout)
    frames = [f for f in parse_frames(a.frames.read_text(encoding="utf-8")) if f.number >= a.first]
    if not samples or not frames:
        sys.exit("no samples or no frames: is it a perf record of build/mkw, and its run's MKW_FRAMES file?")
    if samples[-1].ms < frames[0].end_ms or samples[0].ms > frames[-1].end_ms:
        sys.exit("the record and the frames share no time: another run's, or perf record without -k mono")
    name = namer(a.db)
    found = long_frames(samples, frames, a.over, a.solo)
    print(f"{len(found)} of {len(frames)} frames over {a.over:g} ms are one thread's work")
    for x in found[: a.top]:
        what = ", ".join(f"{name(s)} {100 * n // x.samples}%" for s, n in x.symbols.most_common(4))
        print(f"frame {x.frame.number}: {x.frame.ms:.0f} ms, {x.thread} {x.samples} samples (next {x.second}): {what}")
    print("ms of those frames by function:")
    for s, ms in total_ms(found).most_common(a.top):
        print(f"{ms:7.0f}  {name(s)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
