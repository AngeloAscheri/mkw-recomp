#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# ///
"""What changes over a long run of a player's mkw.log: a table by minute, and every periodic number of the log ranked
by how it moves with the frame rate.

Why: "the fps drop after 20 minutes" (#1324) names no cause, and reading one counter after another took a session:
the freed-pool waits (constant), then the preemption line. Ranking all of them at once showed in seconds that the
replay and the GPU stayed as fast while the video decoder, which shares nothing with the game's code, went from 0.25
to 3.25 ms a frame: the processors were taken, and the log did not say by whom (its `cpu:` line, runtime/core/diag/
cpuload.c, says so since).

The table, one row per `frametime: 60 s` line: mean fps, 1% low; the replay's part of the worst frame; the decoder's
ms a frame and its worst; `hostcall`, how often a thread inside a host call kept a core from a better one; and from
the `cpu:` line the machine's load, the game's, other programs' and the core clock (empty in older logs).
`--rank`: each number of each repeated line, by its Spearman correlation with the minutes' fps (-1: it rises whenever
the fps fall), with its first and last quarter. Running totals always rise: one says something only by its slope.

Usage: uv run tools/github/drift.py LOG...
       uv run tools/github/drift.py --rank [--top N] LOG...
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

MINUTE = re.compile(r"frametime: 60 s: .*?mean ([\d.]+) fps, 1% low ([\d.]+) fps")
WORST = re.compile(r"frametime:   worst frame \d+: ([\d.]+) ms; .*?replay ([\d.]+)")
DECODE = re.compile(r"codec: decode ([\d.]+) ms a frame, worst ([\d.]+) ms")
HOSTCALL = re.compile(r"asynchronous preemption: .*?refused: (\d+) in a host call")
CPU = re.compile(
    r"cpu: \d+ s: the machine (\d+)% busy: this game (\d+)%, other programs (\d+)% .*?core clock ([\d.]+) GHz"
)
NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")


def mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def minutes(text: str) -> list[dict[str, str]]:
    """One row per 60 s line; a minute's other lines are those before it, but its worst frames come after it."""
    rows: list[dict[str, str]] = []
    decode: list[tuple[float, float]] = []
    cpu: re.Match[str] | None = None
    calls = last_calls = 0
    for line in text.splitlines():
        if m := DECODE.search(line):
            decode.append((float(m[1]), float(m[2])))
        elif m := HOSTCALL.search(line):
            calls = int(m[1])
        elif m := CPU.search(line):
            cpu = m
        elif (m := WORST.search(line)) and rows and not rows[-1]["worst"]:
            rows[-1]["worst"], rows[-1]["replay"] = m[1], m[2]
        elif m := MINUTE.search(line):
            r = {"fps": m[1], "low": m[2], "worst": "", "replay": ""}
            r["decode"] = f"{mean([d for d, _ in decode]):.2f}" if decode else ""
            r["dworst"] = f"{max(w for _, w in decode):.1f}" if decode else ""
            r["hostcall"] = str(calls - last_calls)
            r |= dict(zip(("machine", "game", "others", "ghz"), cpu.groups() if cpu else ("",) * 4, strict=True))
            rows.append(r)
            decode, cpu, last_calls = [], None, calls
    return rows


def ranks(v: list[float]) -> list[float]:
    order = sorted(range(len(v)), key=v.__getitem__)
    out = [0.0] * len(v)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2
        i = j + 1
    return out


def spearman(a: list[float], b: list[float]) -> float:
    ra, rb = ranks(a), ranks(b)
    ma, mb = mean(ra), mean(rb)
    var = (sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** 0.5
    return sum((x - ma) * (y - mb) for x, y in zip(ra, rb, strict=True)) / var if var else 0.0


def ranked(text: str) -> list[tuple[float, float, float, str]]:
    """(correlation with the fps, first quarter, last quarter, the line with [@] for the number), the lowest first."""
    fps: list[float] = []
    series: dict[tuple[str, int], dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
    for line in text.splitlines():
        if m := MINUTE.search(line):
            fps.append(float(m[1]))
            continue
        shape = NUMBER.sub("#", line)
        for i, x in enumerate(NUMBER.findall(line)):
            series[shape, i][len(fps)].append(float(x))
    out = []
    for (shape, i), by_minute in series.items():
        at = [k for k in sorted(by_minute) if k < len(fps)]
        if len(at) < max(4, 0.6 * len(fps)):  # not a periodic line
            continue
        y = [mean(by_minute[k]) for k in at]
        q = max(1, len(y) // 4)
        parts = shape.split("#")
        label = "#".join(parts[: i + 1]) + "[@]" + "#".join(parts[i + 1 :])
        out.append((spearman(y, [fps[k] for k in at]), mean(y[:q]), mean(y[-q:]), label))
    return sorted(out)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("logs", nargs="+", type=Path)
    p.add_argument("--rank", action="store_true", help="every periodic number, by its correlation with the fps")
    p.add_argument("--top", type=int, default=40, help="--rank: how many (default 40)")
    a = p.parse_args()
    for path in a.logs:
        text = path.read_text(encoding="utf-8", errors="replace")
        print(f"== {path}")
        if a.rank:
            for c, first, last, label in ranked(text)[: a.top]:
                at = label.find("[@]")
                print(f"{c:5.2f} {first:11.1f} -> {last:11.1f}  {label[:40]} … {label[max(40, at - 60) : at + 40]}")
            continue
        rows = minutes(text)
        if not rows:
            print("no `frametime: 60 s` line: a run under a minute, or a log older than it")
            continue
        print(" ".join(f"{k:>8}" for k in rows[0]))
        for r in rows:
            print(" ".join(f"{v:>8}" for v in r.values()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
