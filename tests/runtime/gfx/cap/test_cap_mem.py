"""What a capture replay writes into the guest's memory (runtime/gfx/cap/cap_mem.c), cut from the real source:

- a page restored or zeroed is released from its trap first, written, and marked after its bytes (MKW_PAGE_MARKS):
  without the mark the GPU kept its copy, and a replay drew frames two behind the game's (22/12/2026).

Usage: uv run pytest tests/runtime/gfx/cap/test_cap_mem.py
"""

from __future__ import annotations

from pathlib import Path

import srccut

SOURCE = Path(__file__).resolve().parents[4] / "runtime/gfx/cap/cap_mem.c"

HARNESS = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
static uint8_t page[64];
static uint64_t base(void) { return (uint64_t)(uintptr_t)page; }
static void mem_untrap(uint64_t a, uint64_t n) { printf("untrap %d+%d ", (int)(a - base()), (int)n); }
static void cap_mem_commit(uint64_t a, uint64_t n) { printf("commit %d+%d ", (int)(a - base()), (int)n); }
static void mem_mark(uint64_t a, uint64_t n) { printf("mark %d+%d holds %d\n", (int)(a - base()), (int)n, page[8]); }
#include "mem.inc"
int main(void) {
    static const uint8_t data[16] = {7, 7, 7, 7};
    page[8] = 1;
    cap_mem_restore(data, base() + 8, 16);
    cap_mem_zero(base() + 8, 16);
    return 0;
}
"""


def test_restored_and_zeroed_pages_are_marked_after_their_bytes(tmp_path: Path) -> None:
    cut = "".join(srccut.function(SOURCE, f"void {f}(") for f in ("cap_mem_restore", "cap_mem_zero"))
    out = srccut.run(srccut.build(tmp_path, HARNESS, {"mem.inc": cut}))
    assert out.stdout.splitlines() == [
        "untrap 8+16 commit 8+16 mark 8+16 holds 7",
        "untrap 8+16 commit 8+16 mark 8+16 holds 0",
    ], out.stderr
