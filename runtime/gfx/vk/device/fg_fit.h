// Whether the GPU has time for the frames MKW_FRAMEGEN=auto makes (fg_fit.c, for vk_framegen.c)
#pragma once
#include <stdint.h>

// The levels: no made frames, one per game frame (2x), as many as the screen shows
enum { FG_FIT_OFF, FG_FIT_TWO, FG_FIT_FULL };

typedef struct {
    int level, state, back;      // back: the level before the test or the trial under way
    int late, n, iv;             // late: bits of the last frames, 1 past its interval; n: frames of the state
    int off_iv;                  // the interval at which made frames last did not fit (hundredths of a ms), 0 none
    unsigned on_n;
    double on[8];                // the last frames with made ones
    double probe_at, probe_wait; // when a longer interval may be blamed on them again
    double gen_ms;               // their last GPU time
    double lost;                 // real time past the game's, decayed over about two seconds (ms)
    double on_ms, sum;           // the average frame while generating; the sum of the test's frames
    double off_ms;               // the average frame of the last test without generation
    double clock, next;          // ms of game frames seen; when the next test or trial may start
    double held_from, wait;      // when the level now began to hold; the wait before the next trial
    double test_wait;            // the wait after a test that found another cause
} FgFit;

void fg_fit_reset(FgFit *f);
// Frames that say nothing (a load, a movie, a menu): the time lost and the test under way start over
void fg_fit_gap(FgFit *f);
// A game frame: its real period, the period it was asked for and its interval, the generation's GPU time (0 unknown),
// and whether 2x is a step of its own under the full factor. Returns the level for the next frame
int fg_fit_step(FgFit *f, double real_ms, double asked_ms, double gen_ms, int two);
