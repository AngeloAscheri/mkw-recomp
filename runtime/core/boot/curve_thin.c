// Which samples of a recorded curve to keep, on the host (patch set curves): the frames where a race's thread stops the
// others while it thins curves out. In a 1.9.0 Grand Prix's profile (paths3, Radeon 660M, 22/12/2026) these functions and
// their callers were most of five frames of 73-102 ms, spread over both races.
//
// Each marks in a bitmap the samples needed to stay within a tolerance of the curve when the rest are rebuilt from them:
// the sample farthest from its range's ends splits the range, over and over (Ramer-Douglas-Peucker), and a budget in
// *left limits how many. Of 1.9.0 (1.8.0's are the same code):
// - main+0x513500 (main+0x303680): rotation vectors, rebuilt by slerp.
// - main+0x5109b0 (main+0x300b10): values, by the distance to the line through the ends in the plane (sample, value).
// - main+0x512050 (main+0x3021b0): points, by the distance to the one at its share of the way between the ends.
// They write the bitmap and the budget only. The game's sine and arctangent tables and its operations in its order, fused
// where the console's compiler fused them: the same bits, over 35,000 made-up curves of each against the lifted code
// (tools/cpu/lifted_fn.py), NaNs and infinities among them, 0 different, 5.4 to 6.7 times as fast for rotations and 7.4
// to 9.2 for the other two. In 150 s of a 1.9.0 race with MKW_CURVE_CHECK=1: 200,000 calls, 0 different, 119 ms for the
// game's 875 (curves1, 22/12/2026).
// MKW_CURVE_NATIVE=0 leaves the set out; MKW_CURVE_CHECK=1 runs both, keeps the game's result and logs what differs.
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "cfg.h"
#include "host.h"
#include "platform/platform.h"
#include "version.h"

#pragma STDC FP_CONTRACT OFF   // only the fused operations written as such

typedef struct { float s, ds, c, dc; } SinRow;     // sine and cosine at k / 256 of a turn, and their step to the next
typedef struct { uint32_t angle; float step; } AtanRow;   // arctangent at k / 128, a turn in 2^32
typedef struct { const SinRow *sin; const AtanRow *atan; } Tables;
typedef struct { float x, y, z, w; } Quat;

#define TO_TURN 0x1.45f306p+29f   // 2^32 / 2 pi
#define SMALL 0x1.0c6f7ap-20f     // 1e-6

static inline int64_t trunc64(float v) {   // fcvtzs: saturates, 0 for a NaN
    if (v != v) return 0;
    return v >= 0x1p63f ? INT64_MAX : v < -0x1p63f ? INT64_MIN : (int64_t)v;
}
static inline float sine(const Tables *t, uint32_t angle) {
    const SinRow *r = &t->sin[angle >> 24];
    return r->s + r->ds * (float)(angle & 0xffffff) * 0x1p-24f;
}
// from +- the arctangent of scaled / 128
static inline uint32_t arctan(const Tables *t, float scaled, int32_t sign, uint32_t from) {
    int32_t i = (int32_t)scaled;
    float more = (scaled - (float)i) * t->atan[i].step;
    uint32_t a = t->atan[i].angle + (more > 0 ? (uint32_t)more : 0);
    return sign > 0 ? from + a : from - a;
}
// The arccosine of c, |c| <= 1, a turn in 2^32
static inline uint32_t arccos(const Tables *t, float c) {
    float s = sqrtf(__builtin_fmaf(-c, c, 1.0f));
    if (c < -0x1.6a09e6p-1f) return arctan(t, s / c * -128.0f, -1, 0x80000000u);
    if (c < 0) return arctan(t, -c / s * 128.0f, 1, 0x40000000u);
    return c > 0x1.6a09e6p-1f ? arctan(t, s / c * 128.0f, 1, 0) : arctan(t, c / s * 128.0f, -1, 0x40000000u);
}
static inline Quat quat_of(const Tables *t, const float *v) {   // of a rotation vector, half the angle its length
    float n = sqrtf(__builtin_fmaf(v[2], v[2], __builtin_fmaf(v[0], v[0], v[1] * v[1])));
    if (n <= SMALL) return (Quat){0, 0, 0, 1};
    int64_t a = trunc64(n * TO_TURN);
    const SinRow *r = &t->sin[a >> 24 & 255];
    float part = (float)(a & 0xffffff) * 0x1p-24f, k = __builtin_fmaf(r->ds, part, r->s) / n;
    return (Quat){v[0] * k, v[1] * k, v[2] * k, __builtin_fmaf(r->dc, part, r->c)};
}

static int keep(uint32_t *bits, int32_t i, int32_t *left) {   // 1 when the sample was not kept yet
    uint32_t bit = 1u << (i & 31);
    if (bits[i >> 5] & bit) return 0;
    bits[i >> 5] |= bit;
    if (*left > 0) --*left;
    return 1;
}

static void rot_curve(const Tables *t, float tol, uint32_t *bits, const float *v, int32_t lo, int32_t hi,
                      int32_t *left) {
    const Quat b = quat_of(t, v + 3 * (int64_t)hi);
    while (lo + 1 < hi) {
        const Quat a = quat_of(t, v + 3 * (int64_t)lo);
        float dot = __builtin_fmaf(a.w, b.w, __builtin_fmaf(a.z, b.z, __builtin_fmaf(a.x, b.x, a.y * b.y)));
        int32_t at = lo;
        if (dot != dot) return;
        if (fabsf(dot) < 0x1.47ae14p-6f) {   // 0.02: nearly opposite, no slerp to speak of
            at = (lo + hi) / 2;
        } else {
            uint32_t angle = arccos(t, fabsf(dot) > 1 ? 1 : fabsf(dot));
            float s = sine(t, angle), inv = fabsf(s) < 0x1p-23f ? 0 : 1 / s;
            float full = (float)angle, n = (float)(hi - lo), far = -1;
            for (int32_t i = lo + 1; i < hi; i++) {
                float u = (float)(i - lo) / n, p, q, x = 1, y = 1, z = 1;
                if (inv == 0) {
                    p = 1 - u, q = u;
                } else {
                    uint32_t part = (uint32_t)(int32_t)(u * full);
                    p = inv * sine(t, angle - part), q = inv * sine(t, part);
                }
                if (dot < 0) q = -q;
                float w = __builtin_fmaf(p, a.w, b.w * q);
                if (w == w) {
                    uint32_t half = arccos(t, w > 1 ? 1 : w < -1 ? -1 : w) + 0x7fffffffu;
                    float r = ((float)half * 0x1p-31f - 1) * 0x1.921fb6p+1f;
                    int64_t turn = trunc64(r * TO_TURN);
                    const SinRow *row = &t->sin[turn >> 24 & 255];
                    float sr = row->s + row->ds * (float)(turn & 0xffffff) * 0x1p-24f;
                    if (sr <= SMALL) {
                        x = y = z = 0;
                    } else {
                        r /= sr;
                        x = __builtin_fmaf(p, a.x, b.x * q) * r;
                        y = __builtin_fmaf(p, a.y, b.y * q) * r;
                        z = __builtin_fmaf(p, a.z, b.z * q) * r;
                    }
                }
                x -= v[3 * i], y -= v[3 * i + 1], z -= v[3 * i + 2];
                float d = __builtin_fmaf(z, z, __builtin_fmaf(x, x, y * y));
                if (d > far) far = d, at = i;
            }
            if (far < tol * tol || (far < 0x1.3bd3cep+1f && *left < 1)) return;   // (pi / 2)^2
        }
        keep(bits, at, left);
        rot_curve(t, tol, bits, v, lo, at, left);
        lo = at;
    }
}

// Values: the farthest from the line through the range's ends, in the plane (sample, value)
static void value_curve(float tol, uint32_t *bits, const float *v, int32_t lo, int32_t hi, int32_t *left) {
    while (*left > 0 && lo + 1 < hi) {
        float v0 = v[lo], d = v0 - v[hi], n = (float)(hi - lo), l = sqrtf(__builtin_fmaf(d, d, n * n)), nx = 0, ny = 0, far = -1;
        if (l == INFINITY) d *= 0x1.279a76p-65f, n *= 0x1.279a76p-65f, l = sqrtf(__builtin_fmaf(d, d, n * n));
        if (!(l <= 0x1.99999ap-44f)) l = 1 / l, nx = d * l, ny = l * n;
        int32_t at = lo;
        for (int32_t i = lo + 1; i < hi; i++) {
            float e = fabsf(__builtin_fmaf(nx, (float)(i - lo), ny * (v[i] - v0)));
            if (e > far) far = e, at = i;
        }
        if (!(far >= tol)) return;
        keep(bits, at, left);
        value_curve(tol, bits, v, lo, at, left);
        lo = at;
    }
}

// Points: the farthest from the one at its share of the way between the range's ends
static void point_curve(float tol, uint32_t *bits, const float *v, int32_t lo, int32_t hi, int32_t *left) {
    const float *b = v + 3 * (int64_t)hi;
    while (*left > 0 && lo + 1 < hi) {
        const float *a = v + 3 * (int64_t)lo;
        float dx = b[0] - a[0], dy = b[1] - a[1], dz = b[2] - a[2], n = (float)(hi - lo), far = -1;
        int32_t at = lo;
        for (int32_t i = lo + 1; i < hi; i++) {
            const float *p = v + 3 * (int64_t)i;
            float u = (float)(i - lo) / n, x = a[0] + dx * u - p[0], y = a[1] + dy * u - p[1], z = a[2] + dz * u - p[2];
            float e = __builtin_fmaf(z, z, __builtin_fmaf(x, x, y * y));
            if (e > far) far = e, at = i;
        }
        if (!(far >= tol * tol)) return;
        keep(bits, at, left);
        point_curve(tol, bits, v, lo, at, left);
        lo = at;
    }
}

typedef struct { const char *name; uint64_t fn; int32_t calls, different; int64_t host_ns, game_ns; } Kind;

static void curve_check(Kind *k, int differs, int32_t samples, uint64_t host_ns, uint64_t game_ns) {
    int32_t n = plat_inc32(&k->calls);
    int64_t h = plat_add64(&k->host_ns, (int64_t)host_ns), g = plat_add64(&k->game_ns, (int64_t)game_ns);
    if (differs && plat_inc32(&k->different) <= 8) rt_log("curves: check: a curve of %d %s differs", samples, k->name);
    if (n == 1 || !(n & 0x3ff))
        rt_log("curves: check: %s: %d calls, %d different; %.1f ms on the host, %.1f ms in the game's code", k->name, n,
               k->different, (double)h / 1e6, (double)g / 1e6);
}

// In place of the bl of each function's callers (its own recursion stays inside): s0 the tolerance, x0 the bitmap, x1
// the samples, w2 and w3 the range's ends, x4 the budget.
enum { ROTATIONS, VALUES, POINTS, KINDS };
static void host_curve(Cpu *c, int kind) {
    static Kind kinds[KINDS] = {{.name = "rotations"}, {.name = "values"}, {.name = "points"}};
    static Tables t;
    static int check = -1;
    if (__atomic_load_n(&check, __ATOMIC_ACQUIRE) < 0) {   // two threads here at once write the same
        const RtVersion *v = rt_version();
        for (int k = 0; k < KINDS; k++) kinds[k].fn = rt_main_addr(v->curves[k]);
        t.sin = (const SinRow *)(uintptr_t)rt_main_addr(v->sin_table);
        t.atan = (const AtanRow *)(uintptr_t)rt_main_addr(v->atan_table);
        __atomic_store_n(&check, cfg_bool("MKW_CURVE_CHECK"), __ATOMIC_RELEASE);
    }
    float tol = arg_s(c, 0);
    uint32_t *bits = (uint32_t *)(uintptr_t)arg_x(c, 0), *into = bits;
    const float *v = (const float *)(uintptr_t)arg_x(c, 1);
    int32_t lo = (int32_t)arg_x(c, 2), hi = (int32_t)arg_x(c, 3), *left = (int32_t *)(uintptr_t)arg_x(c, 4), budget = *left;
    if (lo + 1 >= hi) return;
    size_t size = ((size_t)(hi >> 5) + 1) * 4;
    int checked = check > 0 && (into = malloc(size)) != NULL;
    if (checked) memcpy(into, bits, size);
    else into = bits;
    uint64_t t0 = checked ? plat_now_ns() : 0;
    if (kind == ROTATIONS) rot_curve(&t, tol, into, v, lo, hi, &budget);
    else if (kind == VALUES) value_curve(tol, into, v, lo, hi, &budget);
    else point_curve(tol, into, v, lo, hi, &budget);
    if (!checked) {
        *left = budget;
        mem_mark((uint64_t)(uintptr_t)bits, size);
        mem_mark((uint64_t)(uintptr_t)left, 4);
        return;
    }
    uint64_t t1 = plat_now_ns();
    rt_call(c, kinds[kind].fn, 5, c->x[0], c->x[1], c->x[2], c->x[3], c->x[4]);   // s0 is still the call's
    curve_check(&kinds[kind], memcmp(into, bits, size) || budget != *left, hi - lo + 1, t1 - t0, plat_now_ns() - t1);
    free(into);
}
void host_rot_curve(Cpu *c) { host_curve(c, ROTATIONS); }
void host_value_curve(Cpu *c) { host_curve(c, VALUES); }
void host_point_curve(Cpu *c) { host_curve(c, POINTS); }
