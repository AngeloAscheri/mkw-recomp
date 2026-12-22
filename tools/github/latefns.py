#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# ///
"""Which of the game's functions hold the late frames of many players, from the `late:` lines of their logs.

Why: a function worth a native version is one that keeps the other threads waiting, and one laptop's profiles only see
the modes, courses and versions played there. Since 0.1.27 every log says it (runtime/core/kernel/kernel_late.c): this
adds them up. A function's address is its game version's: each version is a table of its own (twin.py finds one in
another).

For each function: how many logs have it, its share of the time a thread ran alone in game code in late frames, and the
most it held of a single frame. In many logs with a small share is a common cost; in one with a large one, that player's
mode.

Usage: uv run tools/github/latefns.py [LOG or FOLDER]... [--top 20]
       (default: scratchpad/issues scratchpad/rl scratchpad/discussions)
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LINE = re.compile(r"late: (\d+) late frames; past their time, in ms: one thread alone in game code (\d+), several (\d+), "
                  r"none (\d+); functions that held one, ms \(frames, most in one at frame\): (.*)")  # fmt: skip
SITE = re.compile(r"([\w]+\+0x[0-9a-f]+) (\d+) \((\d+), (\d+) at \d+\)")
# main's image size, in every log's `loaded main` line
GAMES = {"0x3410000": "1.0.0", "0x37f0000": "1.8.0", "0x3820000": "1.9.0"}
MAIN = re.compile(r"loaded main\s+at 0x[0-9a-f]+ size (0x[0-9a-f]+)")


def read(text: str) -> tuple[str, Counter[str], Counter[str], Counter[str]] | None:
    """The game version, the ms by kind, by function and by function in its longest frame; None without a `late:` line."""
    kinds: Counter[str] = Counter()
    functions: Counter[str] = Counter()
    most: Counter[str] = Counter()
    for m in LINE.finditer(text):
        kinds.update(frames=int(m[1]), alone=int(m[2]), several=int(m[3]), none=int(m[4]))
        for name, ms, _, longest in SITE.findall(m[5]):
            functions[name] += int(ms)
            most[name] = max(most[name], int(longest))
    size = MAIN.search(text)
    return (GAMES.get(size[1], size[1]) if size else "?", kinds, functions, most) if kinds else None


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("paths", nargs="*", type=Path)
    p.add_argument("--top", type=int, default=20)
    a = p.parse_args()
    paths = a.paths or [ROOT / "scratchpad" / d for d in ("issues", "rl", "discussions")]
    files = [f for x in paths for f in (sorted(x.rglob("*.log")) if x.is_dir() else [x])]
    seen: set[int] = set()
    logs: dict[str, list[tuple[Counter[str], Counter[str], Counter[str]]]] = defaultdict(list)
    for f in files:
        text = f.read_text(encoding="utf-8", errors="replace")
        if (got := read(text)) and (key := hash("".join(LINE.findall(text)[0]) + str(len(text)))) not in seen:
            seen.add(key)  # the same log attached twice
            logs[got[0]].append(got[1:])
    print(f"{len(files)} logs, {sum(map(len, logs.values()))} with a `late:` line")
    for game, rows in sorted(logs.items(), reverse=True):
        kinds: Counter[str] = Counter()
        total: Counter[str] = Counter()
        count: Counter[str] = Counter()
        most: Counter[str] = Counter()
        for k, functions, longest in rows:
            kinds += k
            total += functions
            count.update(functions.keys())
            most |= longest
        late = max(1, kinds["alone"] + kinds["several"] + kinds["none"])
        print(f"\n{game}: {len(rows)} logs, {kinds['frames']} late frames; one thread alone {100 * kinds['alone'] / late:.0f} % "
              f"of their extra time, several {100 * kinds['several'] / late:.0f} %, none {100 * kinds['none'] / late:.0f} %")  # fmt: skip
        for name, ms in total.most_common(a.top):
            share = 100 * ms / max(1, kinds["alone"])
            print(f"  {name:20} {count[name]:4} logs  {share:5.1f} %  most in one frame {most[name]} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
