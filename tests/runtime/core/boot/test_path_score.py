"""The score of a stretch of the course against its paths, on the host (runtime/core/boot/path_score.c, patch set paths),
cut from the real source and run over a made-up course.

- the results are the game's: PRINT is the FNV-1a of 20,000 scores that were the same bits as the lifted code of
  1.9.0's main+0x2183410 on this same course (22/12/2026); the game's code is not in the repository.
- a stretch along a path scores its length, one against it minus its length, one far from every path 0 or less.
- a NaN and an endless segment are left to the game's code, the result untouched.
- the patch tables of 1.8.0 and 1.9.0 send the function's one call to host_path_score's slot of the patch page, and
  the bl they replace goes to the function of that version's row in version.c.

Usage: uv run pytest tests/runtime/core/boot/test_path_score.py
"""

from __future__ import annotations

import platform
import re
from pathlib import Path

import pytest

import srccut

ROOT = Path(__file__).resolve().parents[4]
SOURCE = ROOT / "runtime/core/boot/path_score.c"
PRINT = "6760541789e85414"

HARNESS = r"""
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define RD(T, p) (*(const T *)(uintptr_t)(p))
#include "powf_usual.inc"
#include "path_score.inc"

typedef struct { uint8_t pad[0xc]; float at[3]; uint8_t gap[0x14a - 0x18], back, end[5]; } Point;
typedef struct { uint8_t pad[0x10]; int32_t n, room; uint64_t points; uint8_t gap[10], active, end[5]; } Path;
typedef struct { uint8_t pad[0x10]; int32_t n, room; uint64_t paths; } List;
_Static_assert(offsetof(Point, back) == 0x14a && offsetof(Path, active) == 0x2a && offsetof(List, paths) == 0x18, "");

static uint64_t seed;
static float rnd(float lo, float hi) {   // splitmix64
    uint64_t z = seed += 0x9e3779b97f4a7c15u;
    z = (z ^ z >> 30) * 0xbf58476d1ce4e5b9u, z = (z ^ z >> 27) * 0x94d049bb133111ebu;
    return lo + (hi - lo) * ((float)((z ^ z >> 31) >> 40) * 0x1p-24f);
}
static uint64_t path_new(int n, const float *o, float dx, float dz, int back, int active, float bend) {
    Path *p = calloc(1, sizeof *p);
    uint64_t *pts = calloc((size_t)n, 8);
    float x = o[0], y = o[1], z = o[2];
    p->n = n, p->points = (uint64_t)(uintptr_t)pts, p->active = (uint8_t)active;
    for (int i = 0; i < n; i++) {
        Point *q = calloc(1, sizeof *q);
        q->at[0] = x, q->at[1] = y, q->at[2] = z, q->back = (uint8_t)back, pts[i] = (uint64_t)(uintptr_t)q;
        if (bend == 0) {
            x += dx;
            continue;
        }
        if (rnd(0, 1) < 0.97f) x += dx, z += dz;   // the rest twice: a piece with no length
        float t = bend * rnd(-1, 1), ox = dx;
        dx += t * dz, dz -= t * ox, y += bend * rnd(-60, 60);
    }
    return (uint64_t)(uintptr_t)p;
}

int main(int argc, char **argv) {
    static uint64_t paths[40];
    static List list;
    list.paths = (uint64_t)(uintptr_t)paths;
    uint64_t at = (uint64_t)(uintptr_t)&list;
    float out = 7;
#ifdef GAME_INIT
    GAME_INIT(at);
#endif
    if (argc > 1 && !strcmp(argv[1], "simple")) {   // one straight path along x
        const float o[3] = {0, 0, 0};
        paths[0] = path_new(30, o, 100, 0, 0, 1, 0), list.n = 1;
        const float seg[][6] = {{200, 0, 0, 250, 0, 0}, {250, 0, 0, 200, 0, 0}, {200, 0, 9000, 250, 0, 9000},
                                {NAN, 0, 0, 1, 0, 0}, {-3e38f, 0, 0, 3e38f, 0, 0}};
        for (int i = 0; i < 5; i++) {
            int done = path_score(at, seg[i], &out);
            printf("%d %g\n", done, out);
        }
        return 0;
    }
    uint64_t h = 0xcbf29ce484222325u;
    int left = 0;
    for (int course = 0; course < 10; course++) {
        seed = (uint64_t)course;
        float w = 2000.0f * (float)(1 + course * 3);
        list.n = 40;
        for (int k = 0; k < 40; k++) {
            float r[8];
            const float lim[8] = {w, w * 0.1f, w, 300, 300, 1, 1, 1};
            for (int a = 0; a < 8; a++) r[a] = rnd(-lim[a], lim[a]);
            paths[k] = path_new(1 + (int)((r[5] + 1) * 45), r, r[3], r[4], r[6] < 0, r[7] < 0.9f, 0.3f);
        }
        for (int i = 0; i < 2000; i++) {
            const Path *p = (const Path *)(uintptr_t)paths[(int)rnd(0, 39.9f)];
            const Point *q = (const Point *)(uintptr_t)RD(uint64_t, p->points + 8 * (uint64_t)rnd(0, (float)p->n - 0.1f));
            float s[6];
            for (int a = 0; a < 3; a++) {
                s[a] = q->at[a] + (i % 9 ? rnd(-300, 300) : 0);
                s[a + 3] = s[a] + (i % 50 ? rnd(-100, 100) : 0);
            }
            uint32_t b = 0;
            if (path_score(at, s, &out)) memcpy(&b, &out, 4);
            else left++;
#ifdef GAME
            GAME(s, b);
#endif
            for (int k = 0; k < 4; k++) h = (h ^ (b >> 8 * k & 255)) * 0x100000001b3u;
        }
    }
    printf("%d %016llx\n", left, (unsigned long long)h);
    return 0;
}
"""


@pytest.fixture(scope="module")
def exe(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if platform.machine().lower() not in ("x86_64", "amd64"):
        pytest.skip("built with -mfma")
    powf = (ROOT / "runtime/sdk/ov/powf_usual.h").read_text(encoding="utf-8")
    cuts = {
        "powf_usual.inc": powf[powf.index("#define POWF_N") :],
        "path_score.inc": srccut.between(SOURCE, "#pragma STDC FP_CONTRACT OFF", "#else\nstatic int path_score("),
    }
    # gcc does not know the source's FP_CONTRACT pragma (the runtime builds with clang) and would fuse more
    flags = ("-std=gnu11", "-O2", "-mfma", "-ffp-contract=off", "-Wall", "-Werror")
    return srccut.build(tmp_path_factory.mktemp("paths"), HARNESS, cuts, "paths", flags)


def test_the_scores_are_the_games_bits(exe: Path) -> None:
    out = srccut.run(exe)
    assert out.stdout.split() == ["0", PRINT], out.stdout + out.stderr


def test_along_against_far_and_left_to_the_game(exe: Path) -> None:
    lines = srccut.run(exe, "simple").stdout.splitlines()
    assert lines[:2] == ["1 50", "1 -50"]
    assert lines[2].startswith("1 ") and float(lines[2].split()[1]) <= 0
    assert lines[3:] == [f"0 {lines[2].split()[1]}"] * 2


@pytest.mark.parametrize("version", ["180", "190"])
def test_the_one_call_goes_to_the_host(version: str) -> None:
    table = (ROOT / f"recomp/patches-mkw-{version}.txt").read_text(encoding="utf-8")
    sites = re.findall(r"^site paths main ([0-9a-f]+) ([0-9a-f]{8}) ([0-9a-f]{8})", table, re.M)
    assert len(sites) == 1
    at, old, new = (int(x, 16) for x in sites[0])

    def target(word: int) -> int:
        assert word >> 26 == 0b100101
        imm = word & 0x3FFFFFF
        return at + ((imm - (1 << 26) if imm >> 25 else imm) << 2)

    row = (ROOT / "runtime/core/boot/version.c").read_text(encoding="utf-8").split(f".number = {version}")[1]
    fn = re.search(r"\.path_score = (0x[0-9a-f]+)", row)
    slot = re.search(r"#define PATH_SCORE_HOST (0x[0-9a-f]+)", (ROOT / "runtime/core/boot/patches.c").read_text())
    assert fn and slot
    assert target(old) == int(fn[1], 16)
    assert target(new) & 0xFFF == int(slot[1], 16)
