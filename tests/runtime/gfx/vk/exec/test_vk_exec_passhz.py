"""What a pass without a barrier remembers of the textures it samples (runtime/gfx/vk/exec/vk_exec_passhz.c ph_sample,
MKW_PASS_HAZARDS), cut from the source: over random draws, barriers and full lists it answers and leaves the same lists
as the plain scan of every range sampled since the barrier, which it only makes for a range it has not placed yet.

Usage: uv run pytest tests/runtime/gfx/vk/exec/test_vk_exec_passhz.py
"""

from __future__ import annotations

from pathlib import Path

import pytest

import srccut

ROOT = Path(__file__).resolve().parents[5]
SOURCE = ROOT / "runtime/gfx/vk/exec/vk_exec_passhz.c"

HARNESS = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef struct Img *VkImage;
typedef struct VkExec VkExec;
typedef int VkCommandBuffer;
typedef struct { VkImage image; uint32_t l0, l1, a0, a1, bound; } PhRange;
#include "state.inc"
static int meets(const PhRange *a, const PhRange *b) {
    return a->image == b->image && a->l0 < b->l1 && b->l0 < a->l1 && a->a0 < b->a1 && b->a0 < a->a1;
}
#include "sample.inc"

static PhRange w[PH_W], r[PH_R];   // the reference: the same lists, always scanned
static int nr, dirty, bound_r;
static int plain(const PhRange *s) {
    if (!s->image) return 0;
    for (int i = 0; i < P->w0; i++) if (meets(s, &w[i])) return 1;
    if (s->bound && P->bound_w)
        for (int i = 0; i < P->w0; i++) if (w[i].bound && w[i].image != s->image) return 1;
    for (int i = nr; i--;)
        if (r[i].image == s->image && r[i].l0 <= s->l0 && r[i].l1 >= s->l1 && r[i].a0 <= s->a0 && r[i].a1 >= s->a1) return 0;
    if (nr == PH_R) dirty = 1;
    else r[nr++] = *s;
    bound_r |= s->bound;
    return 0;
}
static uint64_t x = 88172645463325252ull;
static unsigned rnd(unsigned n) { return x ^= x << 13, x ^= x >> 7, x ^= x << 17, (unsigned)(x >> 20) % n; }

int main(int argc, char **argv) {
    (void)argc;
    unsigned images = (unsigned)atoi(argv[1]);
    P = calloc(1, sizeof *P);
    int hits = 0, fulls = 0;
    for (int n = 0; n < 400000; n++) {
        if (!rnd(3000)) {   // a barrier, then the targets of a pass: seen keeps its places from before
            fulls += dirty;
            P->nr = nr = 0, P->dirty = 0, dirty = 0, P->bound_r = 0, bound_r = 0, P->bound_w = 0;
            P->w0 = (int)rnd(4);
            for (int i = 0; i < P->w0; i++) {
                w[i] = P->w[i] = (PhRange){(VkImage)(uintptr_t)(0x1000 + 0x40 * rnd(images)), 0, 1, 0, 1, !rnd(8)};
                P->bound_w |= (uint8_t)w[i].bound;
            }
        }
        unsigned l = rnd(3), a = rnd(3);
        PhRange s = {rnd(200) ? (VkImage)(uintptr_t)(0x1000 + 0x40 * rnd(images)) : NULL, l, l + 1 + rnd(3), a, a + 1 + rnd(2), !rnd(50)};
        int g = ph_sample(&s), e = plain(&s);
        hits += g;
        if (g != e || P->nr != nr || P->dirty != dirty || P->bound_r != bound_r || memcmp(P->r, r, sizeof *r * (size_t)nr))
            return printf("differs at %d\n", n), 1;
    }
    printf("same hits %d fulls %d\n", hits > 0, fulls > 0);
    return 0;
}
"""


@pytest.mark.parametrize(("images", "want"), [(5, "same hits 1 fulls 0"), (900, "same hits 1 fulls 1")])
def test_the_answers_and_lists_are_the_plain_scans(tmp_path: Path, images: int, want: str) -> None:
    cuts = {
        "state.inc": srccut.between(SOURCE, "#define PH_W 48", "_Thread_local uint32_t ph_gen"),
        "sample.inc": srccut.function(SOURCE, "static int covers(") + srccut.function(SOURCE, "int ph_sample("),
    }
    r = srccut.run(srccut.build(tmp_path, HARNESS, cuts), str(images))
    assert (r.returncode, r.stdout.strip()) == (0, want), r.stderr
