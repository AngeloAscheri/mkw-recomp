"""The effects' view copied to the GPU by the host (runtime/core/boot/patches.c host_fx_view), cut from the source: the
game's memcpy it stands in for marked the pages it wrote, so the host's copy marks them too, after its last write
(MKW_PAGE_MARKS): at 16:9, on a wide output and when the copy is widened for a screen effect.

Usage: uv run pytest tests/runtime/core/boot/test_patches_fx_view.py
"""

from __future__ import annotations

from pathlib import Path

import pytest

import srccut

SOURCE = Path(__file__).resolve().parents[4] / "runtime/core/boot/patches.c"

HARNESS = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef struct { uint64_t x[31]; } Cpu;
typedef struct { uint64_t fx_group_lr, fx_screen_group; int fx_group_frame, fx_group_word; } RtVersion;
static const RtVersion version = {0x100, 7, 1, 3};
static const RtVersion *rt_version(void) { return &version; }
static uint64_t rt_main_addr(uint64_t a) { return a; }
static uint64_t frame_step_ticks(void) { return 0; }
static int seqwatch_probe(void) { return 0; }
static const char *cfg_get(const char *k) { (void)k; return NULL; }
#define rt_log(...) ((void)0)
static float aspect_scale, src[148], dst[148], at_mark[148];
static int marks;
static uint64_t mark_at, mark_n;
static void mem_mark(uint64_t a, uint64_t n) { marks++, mark_at = a, mark_n = n, memcpy(at_mark, dst, sizeof dst); }
#include "fx.inc"
int main(int argc, char **argv) {
    (void)argc;
    aspect_scale = strtof(argv[1], NULL);
    for (int i = 0; i < 148; i++) src[i] = (float)(i + 1);
    // the frame records: the copy's caller, whose return address is the group draw's, with the group beside it
    uint64_t f2[4] = {0, 0x100}, f1[4] = {(uint64_t)(uintptr_t)f2, 0, 0, strtoull(argv[2], NULL, 0)};
    Cpu c = {.x = {(uint64_t)(uintptr_t)dst, (uint64_t)(uintptr_t)src, sizeof dst}};
    c.x[29] = (uint64_t)(uintptr_t)f1;
    host_fx_view(&c);
    printf("%d %d %d %g\n", marks, mark_at == (uint64_t)(uintptr_t)dst && mark_n == sizeof dst,
           !memcmp(at_mark, dst, sizeof dst), dst[16] / src[16]);
    return 0;
}
"""


@pytest.mark.parametrize(("scale", "group", "widened"), [("1", "7", "1"), ("1.5", "2", "1"), ("1.5", "7", "1.5")])
def test_the_copy_marks_its_pages_after_its_last_write(tmp_path: Path, scale: str, group: str, widened: str) -> None:
    cut = srccut.between(SOURCE, "static int fx_wide_all = -1;", "static int has_set(")
    r = srccut.run(srccut.build(tmp_path, HARNESS, {"fx.inc": cut}), scale, group)
    assert r.stdout.split() == ["1", "1", "1", widened], r.stderr
