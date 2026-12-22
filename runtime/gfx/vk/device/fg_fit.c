// How many frames MKW_FRAMEGEN=auto may make beside the game without slowing it.
//
// Why: auto took its factor from the screen and the game's interval alone. On a GPU without the time for it the
// generation made the game late, MKW_FPS=auto answered with a longer interval, more refreshes fitted in it and auto made
// more frames still (lhz120tt2: 4x on a 60 Hz screen). A GTX 1050 Ti at 1080p and 15 fps ran at 0.98x without it and
// at 0.85-0.96x with 2x (wfg15d).
//
// Tested, not computed: a GPU lowers its clock when it has time to spare, so what a frame costs now does not say what
// one more would. When the game loses time while frames are made, they stop for TEST_N frames. If the game's frame
// gets shorter by a good part of the generation's own time (or of all it was late), the generation held it and stays
// off, even where the game is late without it too; if not (the CPU has no time) it comes back and the next test waits
// longer. From off, a trial of 2x and then of the full factor, each after a wait that doubles when the trial fails.
// Most of the cost is the motion search, made once per game frame (Radeon 660M at 1080p: 6.0, 7.2 and 8.6 ms at 2x,
// 3x and 4x), so a test goes to none and not one frame down.
//
// MKW_FPS=auto can still answer first, and at its longer interval nothing is late: the game stays at 20 fps where it
// had 30. An interval that grows while frames are made and are late (a hitch alone does not count), where the typical
// frame less the generation fits the shorter one, is blamed on it: none are made for PROBE_MS, which the way down needs
// (fps_auto.c: a hold of 5 s, then a median over 2), and they stay off if it comes down. Below 30 fps it comes down by
// a trial of its own: a return to an interval the generation was blamed at starts without made frames.
//
// LOST_MS is under what moves MKW_FPS=auto up (fps_auto.c: 2 % of two seconds, 40 ms): the generation gives way first.
#include "fg_fit.h"

#include <string.h>

#define LOST_MS 24.0
#define TAU_MS 2000.0
#define LATE 1.01          // a frame this far past its interval is late; 5 of the last 8, so a hitch alone is not
#define LATE_OF_8 5
#define BLAME_OF_8 3       // late when the interval grew: more than a hitch's
#define FRAME_LOST_MS 30.0 // what one frame can add: a hitch's 80 ms are not the generation's
#define GEN_SHARE 0.02     // a generation under this share of the frame cannot be what slows it
#define SETTLE_N 6         // frames after a change that still carry the level before
#define TEST_N 16
#define BASE_N 128         // frames over which the last test's measure stops excusing a late game
#define TRIAL_MS 1000.0
#define TRIAL_LOST 0.01    // the share of its time a trial may lose: a steady 2 % is under LOST_MS in one second
#define WAIT_MS 2000.0
#define WAIT_MAX_MS 64000.0
#define TEST_WAIT_MS 8000.0
#define HELD_MS 4000.0     // given up again sooner than this (or twice the wait): the trial had not held
#define PROBE_MS 8000.0

enum { ST_HOLD, ST_TEST, ST_TRIAL, ST_PROBE };

static double twice(double w) { return w * 2 > WAIT_MAX_MS ? WAIT_MAX_MS : w * 2; }

void fg_fit_reset(FgFit *f) {
    memset(f, 0, sizeof *f);
    f->level = FG_FIT_FULL;
    f->wait = WAIT_MS, f->test_wait = f->probe_wait = TEST_WAIT_MS;
}

static void enter(FgFit *f, int state, int level) {
    f->state = state, f->level = level;
    f->n = 0, f->late = 0;
    f->lost = f->sum = 0;
}

void fg_fit_gap(FgFit *f) {
    if (f->state != ST_HOLD) {   // undecided: as before it, and again after the wait
        enter(f, ST_HOLD, f->back);
        f->next = f->clock + f->wait;
    }
    f->n = 0, f->late = 0, f->lost = 0;
}

// Made frames given up at interval iv. A trial that had just brought them failed after all: the next one waits longer
static void give_up(FgFit *f, int iv, int failed) {
    double least = 2 * f->wait > HELD_MS ? 2 * f->wait : HELD_MS;
    f->wait = failed || (f->held_from > 0 && f->clock - f->held_from < least) ? twice(f->wait)
              : f->wait / 2 > WAIT_MS ? f->wait / 2 : WAIT_MS;
    f->off_iv = iv;
    f->next = f->clock + f->wait;
}

static int late_frames(const FgFit *f) {
    int n = 0;
    for (int b = f->late & 0xff; b; b &= b - 1) n++;
    return n;
}

// The time the frame lost against base, into the decayed sum; 1 when it is more than the generation may cost
static int losing(FgFit *f, double real, double base) {
    double d = real - base, keep = 1 - real / TAU_MS;
    if (d > FRAME_LOST_MS) d = FRAME_LOST_MS;
    f->lost = f->lost * (keep > 0 ? keep : 0) + d;
    if (f->lost < 0) f->lost = 0;
    f->late = f->late << 1 | (real > base * LATE);
    return f->lost >= LOST_MS && late_frames(f) >= LATE_OF_8;
}

// After a test: whether the frames without generation are shorter by what it can explain. A third of its GPU time, as
// its timestamps count the game's work beside it too; 1 % of the frame at least, the noise of TEST_N frames.
static int held_it(const FgFit *f, double asked) {
    double gain = f->on_ms - f->off_ms, want = (f->on_ms - asked) / 2;
    if (f->gen_ms > 0 && f->gen_ms / 3 < want) want = f->gen_ms / 3;
    if (want < 0.01 * f->on_ms) want = 0.01 * f->on_ms;
    return gain >= want;
}

// The median of the last eight frames with made ones
static double typical(const FgFit *f) {
    double v[8];
    memcpy(v, f->on, sizeof v);
    for (int i = 1; i < 8; i++)
        for (int j = i; j > 0 && v[j - 1] > v[j]; j--) {
            double t = v[j];
            v[j] = v[j - 1], v[j - 1] = t;
        }
    return v[4];
}

// The game's interval went from was to iv (hundredths of a ms)
static void rate_changed(FgFit *f, int was, int iv) {
    f->off_ms = 0;   // what the frames took at the last one says nothing of this one
    if (iv < was) {
        if (f->state == ST_PROBE || (iv <= f->off_iv && f->level != FG_FIT_OFF)) {
            if (f->state == ST_PROBE) f->probe_wait = TEST_WAIT_MS;
            enter(f, ST_HOLD, FG_FIT_OFF);
            f->next = f->clock + f->wait;
            return;
        }
        fg_fit_gap(f);
        return;
    }
    int trial = f->state == ST_TRIAL;
    double ms = typical(f), short_ms = was / 100.0;
    int slowed = f->level != FG_FIT_OFF && late_frames(f) >= BLAME_OF_8 && ms - f->gen_ms <= short_ms * LATE;
    int blamed = trial || slowed || (f->state == ST_TEST && f->back != FG_FIT_OFF);
    if (blamed && (trial || f->clock >= f->probe_at)) {
        if (f->state == ST_HOLD) f->back = f->level;
        give_up(f, was, trial);
        enter(f, ST_PROBE, FG_FIT_OFF);
        return;
    }
    fg_fit_gap(f);
    if (iv > f->off_iv && f->next > f->clock + WAIT_MS) f->next = f->clock + WAIT_MS;   // more time in each frame
}

int fg_fit_step(FgFit *f, double real, double asked, double gen, int two) {
    f->clock += real;
    int iv = (int)(asked * 100 + 0.5), was = f->iv;
    f->iv = iv;
    if (was && iv != was) {
        rate_changed(f, was, iv);
        return f->level;
    }
    f->n++;
    if (f->level != FG_FIT_OFF) f->on[f->on_n++ & 7] = real, f->gen_ms = gen;
    // Late without generation too: the frames made are judged against that, not against a rate the game cannot reach
    double base = f->off_ms > asked ? f->off_ms : asked;
    switch (f->state) {
    case ST_HOLD:
        if (f->level == FG_FIT_OFF) {
            f->off_ms = f->off_ms ? f->off_ms + (real - f->off_ms) / TEST_N : real;
        } else {
            if (f->off_ms > asked) f->off_ms -= (f->off_ms - asked) / BASE_N;
            f->on_ms = f->n > 1 ? f->on_ms + (real - f->on_ms) / 8 : real;
            if (losing(f, real, base) && f->clock >= f->next && (gen <= 0 || gen >= GEN_SHARE * real)) {
                f->back = f->level;
                enter(f, ST_TEST, FG_FIT_OFF);
                break;
            }
        }
        if (f->level < FG_FIT_FULL && f->clock >= f->next && f->n >= TEST_N) {
            f->back = f->level;
            enter(f, ST_TRIAL, f->level == FG_FIT_OFF && two ? FG_FIT_TWO : FG_FIT_FULL);
        }
        break;
    case ST_TEST:
        if (f->n <= SETTLE_N) break;
        f->sum += real;
        if (f->n < SETTLE_N + TEST_N) break;
        f->off_ms = f->sum / TEST_N;
        if (held_it(f, asked)) {
            f->test_wait = TEST_WAIT_MS;
            give_up(f, iv, 0);
            enter(f, ST_HOLD, FG_FIT_OFF);
        } else {   // as late without it
            enter(f, ST_HOLD, f->back);
            f->next = f->clock + f->test_wait;
            f->test_wait = twice(f->test_wait);
        }
        break;
    case ST_PROBE:
        if (f->n * asked < PROBE_MS) break;
        enter(f, ST_HOLD, f->back);   // the game needs the longer interval without it too
        f->next = 0;
        f->probe_at = f->clock + f->probe_wait;
        f->probe_wait = twice(f->probe_wait);
        break;
    case ST_TRIAL:
        f->sum += real - base;
        if (losing(f, real, base) || (f->n * asked >= TRIAL_MS && f->sum > TRIAL_LOST * f->n * base)) {
            int back = f->back;
            give_up(f, iv, 1);
            enter(f, ST_HOLD, back);
        } else if (f->n * asked >= TRIAL_MS) {
            enter(f, ST_HOLD, f->level);
            f->held_from = f->clock;
            f->next = f->level < FG_FIT_FULL ? f->clock + f->wait : 0;
        }
        break;
    }
    return f->level;
}
