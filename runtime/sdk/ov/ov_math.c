// The C library's powf on the host. At a race's start MKW compares the paths of the course in pairs, on one thread with
// every other one waiting for it (main+0x2182b80: the distance of two segments, then powf(1 - d / 4000, 1.5) twice and
// expf): one frame of 178-193 ms in the third race of the Shell Cup and one of 59-65 ms in the second, in each of eleven
// runs, with 38 % of its samples in the SDK's powf and the round it calls. Translated instruction by instruction, powf
// keeps every register in memory; computed here, in nine runs, the second frame took 49-54 ms and the first 141-151 ms
// in eight of them and 181 in one (1.9.0, Ryzen 9 5900X, 22/12/2026).
#include "host.h"

#if defined(__FMA__) || defined(__aarch64__)   // without the instruction an fma is a slow call: the SDK's code stays
#include "powf_usual.h"

static void obs_powf(Cpu *c) {
    float r;
    if (powf_usual(arg_s(c, 0), arg_s(c, 1), &r)) ret_s(c, r);
    else rt_original(c);
}
HOST_OBSERVER("powf", obs_powf);
#endif
