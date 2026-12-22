"""The game's memset on the host (runtime/sdk/ov/ov_mem.c), cut from the real source.

- it fills exactly the n bytes with the argument's low byte, at any alignment, and returns the destination.
- what it wrote is marked for the write tracking (mem_mark), as the lifted code's stores are: unmarked, the GPU would
  keep the bytes from before.

Usage: uv run pytest tests/runtime/sdk/ov/test_ov_mem.py
"""

from __future__ import annotations

from pathlib import Path

import srccut

ROOT = Path(__file__).resolve().parents[4]
SOURCE = ROOT / "runtime/sdk/ov/ov_mem.c"

HARNESS = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef struct { uint64_t x[31]; } Cpu;
static uint64_t arg_x(Cpu *c, int i) { return c->x[i]; }
static void ret_x(Cpu *c, uint64_t v) { c->x[0] = v; }
static uint64_t marked, marked_n;
static void mem_mark(uint64_t a, uint64_t n) { marked = a, marked_n = n; }
#include "mem.inc"

int main(void) {
    static uint8_t a[512], want[512];
    int bad = 0;
    for (int n = 0; n < 300; n++)
        for (int at = 32; at < 49; at++) {
            memset(a, 1, sizeof a), memset(want, 1, sizeof want);
            for (int i = 0; i < n; i++) want[at + i] = 0xa5;
            Cpu c = {.x = {(uint64_t)(uintptr_t)(a + at), 0xffffff00000003a5u, (uint64_t)n}};
            uint64_t to = c.x[0];
            ov_memset(&c);
            bad += memcmp(a, want, sizeof a) != 0 || c.x[0] != to || marked != to || marked_n != (uint64_t)n;
        }
    printf("%d\n", bad);
    return 0;
}
"""


def test_memset_fills_marks_and_returns(tmp_path: Path) -> None:
    cut = srccut.function(SOURCE, "static void ov_memset(")
    exe = srccut.build(tmp_path, HARNESS, {"mem.inc": cut}, "mem", ("-std=gnu11", "-O2", "-Wall", "-Werror"))
    assert srccut.run(exe).stdout.strip() == "0"
