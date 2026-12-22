"""Which samples of a recorded curve to keep, on the host (runtime/core/boot/curve_thin.c, patch set curves), cut from the
real source and run with sine and arctangent tables made here (the game's are its data; that the results are the
game's bits is checked against the lifted code with tools/cpu/lifted_fn.py).

- rebuilt by slerp from the samples kept, every sample is within the tolerance: the rule the game thins by.
- a curve that is one slerp keeps nothing, a constant one either; a random one keeps nearly all.
- each sample kept takes one from the budget, and a curve within a quarter turn stops when it is spent; a sample
  already kept takes none.
- a NaN sample does not loop or write outside the bitmap.
- values and points: the one that sticks out is kept with its two neighbours, the rest of the straight line is not; a
  spent budget keeps nothing.
- the patch tables of 1.8.0 and 1.9.0 send each bl to one of that version's three functions to that kind's slot.

Usage: uv run pytest tests/runtime/core/boot/test_curve_thin.py
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import srccut

ROOT = Path(__file__).resolve().parents[4]
SOURCE = ROOT / "runtime/core/boot/curve_thin.c"

HARNESS = r"""
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "rot.inc"

#define N 400
#define PI 3.14159265358979323846
static SinRow sines[257];
static AtanRow atans[130];
static float v[3 * N];
static uint32_t bits[N / 32 + 3];

static void quat(const float *r, double *q) {
    double n = sqrt((double)r[0] * r[0] + (double)r[1] * r[1] + (double)r[2] * r[2]), k = n > 1e-6 ? sin(n) / n : 0;
    for (int a = 0; a < 3; a++) q[a] = r[a] * k;
    q[3] = n > 1e-6 ? cos(n) : 1;
}
// how far sample i is from the slerp of the kept samples around it, as a rotation vector
static double off(int lo, int hi, int i) {
    double a[4], b[4], q[4], d = 0, e = 0;
    quat(v + 3 * lo, a), quat(v + 3 * hi, b);
    for (int k = 0; k < 4; k++) d += a[k] * b[k];
    double sign = d < 0 ? -1 : 1, angle = acos(fmin(fabs(d), 1)), u = (double)(i - lo) / (hi - lo);
    double p = angle > 1e-7 ? sin(angle * (1 - u)) / sin(angle) : 1 - u, r = sign * (angle > 1e-7 ? sin(angle * u) / sin(angle) : u);
    for (int k = 0; k < 4; k++) q[k] = a[k] * p + b[k] * r;
    double half = acos(fmax(-1, fmin(1, q[3]))), s = sin(half);
    for (int k = 0; k < 3; k++) e += pow((s > 1e-6 ? q[k] * half / s : 0) - v[3 * i + k], 2);
    return sqrt(e);
}
static int run(int n, float tol, int32_t *left) {
    Tables t = {sines, atans};
    memset(bits, 0, sizeof bits);
    rot_curve(&t, tol, bits, v, 0, n - 1, left);
    int kept = 0;
    for (int i = 0; i < N + 64; i++) {
        int on = bits[i >> 5] >> (i & 31) & 1;
        if (on && (i < 1 || i > n - 2)) printf("bit %d outside\n", i);
        kept += on;
    }
    return kept;
}
static float noise(void) { return (float)rand() / (float)RAND_MAX - 0.5f; }

int main(void) {
    for (int k = 0; k < 257; k++) {
        double a = k * PI / 128, b = (k + 1) * PI / 128;
        sines[k] = (SinRow){(float)sin(a), (float)(sin(b) - sin(a)), (float)cos(a), (float)(cos(b) - cos(a))};
    }
    for (int k = 0; k < 130; k++) {
        double a = atan(k / 128.0) / (2 * PI) * 0x1p32, b = atan((k + 1) / 128.0) / (2 * PI) * 0x1p32;
        atans[k] = (AtanRow){(uint32_t)a, (float)(b - a)};
    }
    int32_t left = 100000, seven = 7;
    double worst = 0;
    for (int round = 0; round < 20; round++) {   // wandering curves, tolerance 0.02
        float x[3] = {noise(), noise(), noise()}, d[3] = {0};
        for (int i = 0; i < N; i++)
            for (int a = 0; a < 3; a++) d[a] = d[a] * 0.95f + noise() * 0.02f, x[a] = x[a] * 0.98f + d[a], v[3 * i + a] = x[a];
        run(N, 0.02f, &left);
        bits[0] |= 1, bits[(N - 1) >> 5] |= 1u << ((N - 1) & 31);
        for (int lo = 0, hi; lo < N - 1; lo = hi) {
            for (hi = lo + 1; !(bits[hi >> 5] >> (hi & 31) & 1); hi++) {}
            for (int i = lo + 1; i < hi; i++) worst = fmax(worst, off(lo, hi, i));
        }
    }
    printf("wandering: %s\n", worst > 0.001 && worst < 0.0205 ? "within" : "off");
    for (int i = 0; i < 3 * N; i++) v[i] = i % 3 ? 0 : 0.3f * sinf((float)i * 0.1f);
    int kept = run(N, 0.02f, &seven);
    printf("budget: %d kept, %d left\n", kept, seven);
    for (int i = 0; i < N; i++) v[3 * i] = 0.001f * (float)i, v[3 * i + 1] = v[3 * i + 2] = 0;
    printf("one slerp: %d\n", run(N, 0.02f, &left));
    memset(v, 0, sizeof v);
    printf("constant: %d\n", run(N, 0.02f, &left));
    for (int i = 0; i < 3 * N; i++) v[i] = noise() * 2;
    printf("random: %d\n", run(N, 0.02f, &left) > N * 9 / 10);
    int32_t some = 3;
    Tables t = {sines, atans};
    memset(bits, 0xff, sizeof bits);
    rot_curve(&t, 0.02f, bits, v, 0, 40, &some);
    printf("already kept: %d\n", some);
    float line[100], at[300];
    for (int i = 0; i < 100; i++) line[i] = (float)i, at[3 * i] = at[3 * i + 1] = at[3 * i + 2] = (float)i;
    line[37] += 9, at[3 * 61 + 1] += 9;
    for (int w = 0; w < 2; w++) {
        int32_t none = 0, many = 100;
        memset(bits, 0, sizeof bits);
        (w ? point_curve : value_curve)(0.5f, bits, w ? at : line, 0, 99, &none);
        int before = (int)(bits[0] | bits[1] | bits[2] | bits[3]);
        (w ? point_curve : value_curve)(5, bits, w ? at : line, 0, 99, &many);
        printf("%s: %d %x %x %d\n", w ? "points" : "values", before, bits[0] | bits[2] | bits[3], bits[1], many);
    }
    v[3 * 50] = NAN;
    run(N, 0.02f, &left);
    printf("done\n");
    return 0;
}
"""


def test_the_thinned_curve_stays_within_the_tolerance(tmp_path: Path) -> None:
    text = SOURCE.read_text(encoding="utf-8")
    cut = text[text.index("#pragma STDC FP_CONTRACT OFF") : text.index("static void curve_check(")]
    # gcc does not know the source's FP_CONTRACT pragma (the runtime builds with clang)
    flags = ("-std=gnu11", "-O2", "-ffp-contract=off", "-Wall", "-Werror")
    exe = srccut.build(tmp_path, HARNESS, {"rot.inc": cut}, "rot", flags)
    out = srccut.run(exe)
    assert out.stdout.splitlines() == [
        "wandering: within",
        "budget: 7 kept, 0 left",
        "one slerp: 0",
        "constant: 0",
        "random: 1",
        "already kept: 3",
        "values: 0 0 70 97",
        "points: 0 0 70000000 97",
        "done",
    ], out.stderr


@pytest.mark.parametrize("version", ["180", "190"])
def test_every_caller_goes_to_its_kinds_slot(version: str) -> None:
    table = (ROOT / f"recomp/patches-mkw-{version}.txt").read_text(encoding="utf-8")
    sites = re.findall(r"^site curves main ([0-9a-f]+) ([0-9a-f]{8}) ([0-9a-f]{8})", table, re.M)
    row = (ROOT / "runtime/core/boot/version.c").read_text(encoding="utf-8").split(f".number = {version}")[1]
    fns = re.search(r"\.curves = \{(.*?)\}", row)
    patches = (ROOT / "runtime/core/boot/patches.c").read_text(encoding="utf-8")
    slots = [re.search(rf"#define {k}_CURVE_HOST (0x[0-9a-f]+)", patches) for k in ("ROT", "VALUE", "POINT")]
    assert fns
    slot_of = {int(f, 16): int(s[1], 16) for f, s in zip(fns[1].split(","), slots, strict=True) if s}
    assert len(slot_of) == 3
    assert len(sites) == 21
    for site in sites:
        at, old, new = (int(x, 16) for x in site)

        def target(word: int, at: int = at) -> int:
            assert word >> 26 == 0b100101
            imm = word & 0x3FFFFFF
            return at + ((imm - (1 << 26) if imm >> 25 else imm) << 2)

        assert target(new) & 0xFFF == slot_of[target(old)]
