// The game's score of a stretch of the course against its paths, on the host (patch set paths). From a cup's second race
// on, which starts at one course and ends at another, MKW rates the route's paths with it as it gets the race ready, on
// one thread with the others waiting: one frame of 141-151 ms before the third race of the Shell Cup (#1326, Ryzen 9
// 5900X, with powf on the host already). A cup's first race never calls it (75 s of one, 22/12/2026).
//
// main+0x2183410 (1.9.0; 1.8.0's main+0x2155ef0 is the same code, 1.0.0 has none) takes a segment in s0-s5 and gives
// its score in s0: over the pieces of every active path within 4000 units of it, the largest (1 - d / 4000)^1.5 times
// the cosine between the two directions, and the largest with the cosine's sign turned; the smaller is taken off both.
// It writes nothing of the game's. The same operations in the same order, fused where the console's compiler fused
// them, so the result is the same bit for bit: two million calls over made-up courses against the lifted code, 0
// different, in 1.6-10.5 us each for its 16-134; 768 calls before a 1.9.0 cup's second race, checked against the game's
// code in the run, 0 different, 9.6 ms for its 67.9 (22/12/2026). Two things the game computes are left out, neither
// of which changes a bit: powf and expf are called twice with the same arguments, and expf's term,
// -(1 - e^(4000 - d)) where that is not above -0, is always -0, since d is at most 4000.
// Left to the game's code: a NaN or an infinite length on the way, and a compile target without FMA.
// MKW_PATH_NATIVE=0 leaves the set out; MKW_PATH_CHECK=1 runs both, keeps the game's result and logs what differs.
#include <math.h>
#include <stdint.h>
#include <string.h>

#include "cfg.h"
#include "host.h"
#include "platform/platform.h"
#include "version.h"

#define RD(T, p) (*(const T *)(uintptr_t)(p))

#if defined(__FMA__) || defined(__aarch64__)
#include "sdk/ov/powf_usual.h"
#pragma STDC FP_CONTRACT OFF   // only the fused operations written as such

typedef struct { float x, y, z; } Vec;



static inline Vec vec_at(uint64_t p) {
    Vec v;
    memcpy(&v, (const void *)(uintptr_t)p, sizeof v);
    return v;
}
static inline float clamp01(float v) { return v < 0 ? 0 : v > 1 ? 1 : v; }
static inline Vec sub(Vec a, Vec b) { return (Vec){a.x - b.x, a.y - b.y, a.z - b.z}; }
static inline float dot(Vec a, Vec b) { return __builtin_fmaf(a.z, b.z, __builtin_fmaf(a.x, b.x, a.y * b.y)); }
static inline Vec along(Vec o, Vec d, float t) { return (Vec){o.x + d.x * t, o.y + d.y * t, o.z + d.z * t}; }

// The squared distance between the segments a0 + d1 (a: d1's squared length) and b0-b1: main+0x762ab0 (1.8.0's
// main+0x62dd90), with no place to put the two nearest points' parameters.
static inline float segments_dist2(Vec a0, Vec d1, float a, Vec b0, Vec b1) {
    const float eps = 0x1p-23f;
    Vec d2 = sub(b1, b0), r = sub(a0, b0);
    float f = dot(d2, r), e = dot(d2, d2), s = 0, t = 0;
    if (fabsf(a) <= eps) {
        if (fabsf(e) <= eps) return dot(r, r);
        t = clamp01(f / e);
    } else {
        float c = dot(d1, r);
        int at_b0 = fabsf(e) <= eps;
        if (!at_b0) {
            float b = dot(d1, d2), den = __builtin_fmaf(a, e, -(b * b));
            if (!(fabsf(den) <= eps)) s = clamp01(__builtin_fmaf(b, f, -(c * e)) / den);
            float n = __builtin_fmaf(b, s, f);
            if (n < 0) at_b0 = 1;
            else if (n > e) s = clamp01((b - c) / a), t = 1;
            else t = n / e;
        }
        if (at_b0) s = clamp01(-c / a), t = 0;
    }
    Vec v = sub(along(a0, d1, s), along(b0, d2, t));
    return dot(v, v);
}

// The score of the segment p[0..2]-p[3..5] against the game's path list; 0, *out untouched: the game's code must do it.
// list: count at +0x10, paths at +0x18. Path: points at +0x10 and +0x18, active at +0x2a. Point: position at +0xc,
// the path runs backwards at +0x14a (the first point's counts).
static int path_score(uint64_t list, const float *p, float *out) {
    Vec a0 = {p[0], p[1], p[2]}, a1 = {p[3], p[4], p[5]}, d1 = sub(a1, a0), u = {0, 0, 0};
    float a = dot(d1, d1), len = sqrtf(a), same = -0x1.bc16d6p+59f, against = same;   // -1e18
    if (!(len < INFINITY)) return 0;
    if (len <= 0x1.99999ap-44f) len = 0;
    else {
        float k = 1 / len;
        u = (Vec){d1.x * k, d1.y * k, d1.z * k};
    }
    int32_t count = RD(int32_t, list + 0x10);
    uint64_t paths = RD(uint64_t, list + 0x18);
    for (int32_t k = 0; k < count; k++) {
        uint64_t path = RD(uint64_t, paths + 8 * (uint64_t)k);
        int32_t n = RD(int32_t, path + 0x10);
        if (RD(uint8_t, path + 0x2a) != 1 || n < 2) continue;
        uint64_t pts = RD(uint64_t, path + 0x18), first = RD(uint64_t, pts);
        uint32_t end = (uint32_t)n - 1, step = (uint32_t)n / 24 > 1 ? (uint32_t)n / 24 : 1;
        uint8_t back = RD(uint8_t, first + 0x14a);
        Vec v0 = vec_at(first + 0xc), v1 = vec_at(RD(uint64_t, pts + 8 * (uint64_t)end) + 0xc);
        if (segments_dist2(a0, d1, a, back ? v1 : v0, back ? v0 : v1) > 25000000.0f) continue;
        for (uint32_t i = 0; i < end; i += step) {
            Vec b0 = vec_at(RD(uint64_t, pts + 8 * (uint64_t)i) + 0xc);
            Vec b1 = vec_at(RD(uint64_t, pts + 8 * (uint64_t)(i + step < end ? i + step : end)) + 0xc);
            if (back == 1) {
                Vec t = b0;
                b0 = b1, b1 = t;
            }
            float d = segments_dist2(a0, d1, a, b0, b1);
            if (d > 16000000.0f) continue;
            d = sqrtf(d);
            Vec e = sub(b1, b0);
            float l = sqrtf(dot(e, e)), x = d / -4000.0f + 1, near = 0;
            if (d != d || !(l < INFINITY)) return 0;
            if (l <= 0x1.99999ap-44f) e = (Vec){0, 0, 0};
            else l = 1 / l, e = (Vec){e.x * l, e.y * l, e.z * l};
            if (x > 0 && !powf_usual(x, 1.5f, &near)) return 0;
            float c = dot(u, e), s = __builtin_fmaf(near, c + 0.0f, -0.0f), g = __builtin_fmaf(near, 0.0f - c, -0.0f);
            if (same < s) same = s;
            if (against < g) against = g;
        }
    }
    float s = same, g = against;
    if (same > 0 && against > 0) {
        float m = same < against ? same : against;
        s = same - m, g = against - m;
    }
    *out = len * (g > s && g >= 0 ? -g : s);
    return 1;
}
#else
static int path_score(uint64_t list, const float *p, float *out) { return (void)list, (void)p, (void)out, 0; }
#endif

static void path_check(const float *p, float ours, float game, uint64_t host_ns, uint64_t game_ns) {
    static volatile int32_t calls, different;
    static volatile int64_t host_total, game_total;
    int32_t n = plat_inc32(&calls);
    int64_t h = plat_add64(&host_total, (int64_t)host_ns), g = plat_add64(&game_total, (int64_t)game_ns);
    if (memcmp(&ours, &game, 4) && plat_inc32(&different) <= 8)
        rt_log("paths: check: %a %a %a - %a %a %a: host %a, game %a", p[0], p[1], p[2], p[3], p[4], p[5], ours, game);
    if (n == 1 || !(n & 0xff))
        rt_log("paths: check: %d calls, %d different; %.1f ms on the host, %.1f ms in the game's code", n, different,
               (double)h / 1e6, (double)g / 1e6);
}

// In place of the one bl to the function: s0-s5 the segment, the score back in s0.
void host_path_score(Cpu *c) {
    static uint64_t fn, lists;
    static int check = -1;
    if (check < 0) {
        fn = rt_main_addr(rt_version()->path_score), lists = rt_main_addr(rt_version()->path_lists);
        check = cfg_bool("MKW_PATH_CHECK");
    }
    float p[6], ours = 0, game;
    for (int i = 0; i < 6; i++) p[i] = arg_s(c, i);
    uint64_t t0 = check ? plat_now_ns() : 0;
    int done = path_score(RD(uint64_t, RD(uint64_t, lists) + 0x80), p, &ours);
    uint64_t t1 = check ? plat_now_ns() : 0;
    if (done && !check) {
        ret_s(c, ours);
        return;
    }
    rt_call(c, fn, 0);   // s0-s5 are still the call's
    if (!done || !check) return;
    game = arg_s(c, 0);
    path_check(p, ours, game, t1 - t0, plat_now_ns() - t1);
}
