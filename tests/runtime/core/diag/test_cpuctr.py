"""Opening the per-thread counters of runtime/core/diag/cpuctr.c (thread_open, MKW_CPU_COUNTERS), cut from the source with
perf_event_open scripted: where the kernel refuses counting its own side (kernel.perf_event_paranoid 2, most
distributions' default) the whole group is opened for user mode only and the log says so; every column read 0 before.

Usage: uv run pytest tests/runtime/core/diag/test_cpuctr.py
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

import srccut

ROOT = Path(__file__).resolve().parents[4]
SOURCE = ROOT / "runtime/core/diag/cpuctr.c"

HARNESS = r"""
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/perf_event.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
enum { CPUCTR_CPU, CPUCTR_CYC, CPUCTR_INS, CPUCTR_MISS, CPUCTR_RQ };
#define rt_log(...) (printf(__VA_ARGS__), printf("\n"))
static int refuse, next_fd = 100;
static long scripted(long nr, struct perf_event_attr *a, int pid, int cpu, int group, int flags) {
    (void)nr, (void)pid, (void)cpu, (void)flags;
    int no = refuse == 2 || (refuse == 1 && !a->exclude_kernel);
    printf("open %d user %d group %d%s\n", (int)a->config, (int)a->exclude_kernel, group, no ? " refused" : "");
    if (no) return errno = EACCES, -1;
    return next_fd++;
}
#define syscall scripted
#define ioctl(...) 0
#include "open.inc"
int main(int argc, char **argv) {
    (void)argc;
    refuse = atoi(argv[1]);
    thread_open();
    return 0;
}
"""


@pytest.mark.skipif(sys.platform != "linux", reason="perf_event_open is Linux's")
@pytest.mark.parametrize(
    ("refuse", "opens", "says"),
    [
        (0, ["open 0 user 0 group -1", "open 1 user 0 group 100", "open 3 user 0 group 100"], "cycles, instructions"),
        (
            1,
            [
                "open 0 user 0 group -1 refused",
                "open 0 user 1 group -1",
                "open 1 user 1 group 100",
                "open 3 user 1 group 100",
            ],
            "cycles (user mode only), instructions",
        ),
        (2, ["open 0 user 0 group -1 refused", "open 0 user 1 group -1 refused"], "no counters"),
    ],
)
def test_the_group_falls_back_to_user_mode(tmp_path: Path, refuse: int, opens: list[str], says: str) -> None:
    cut = srccut.between(SOURCE, "static __thread int fd", "void cpuctr_tick(int cls) {\n    if (__builtin")
    r = srccut.run(srccut.build(tmp_path, HARNESS, {"open.inc": cut}), str(refuse))
    lines = r.stdout.splitlines()
    assert (r.returncode, lines[:-1]) == (0, opens), r.stderr
    assert says in lines[-1]
