"""tools/runner/memory.py: a run's memory and swap peaks out of systemd's journal, and the warning at a limit.

- the entry is the run's own unit's: job-NAME-<pid>.scope or job-NAME.service, not another run whose name begins alike.
- a peak at 98 % of the job's limit is "at its limit", with the limits of JOB_MEM and JOB_SWAP or their defaults; a
  percentage or infinity is no limit to compare.
- the warning names what was reached; under the limits, or without a journal, there is none.

Usage: uv run pytest tests/tools/runner/test_memory.py
"""

from __future__ import annotations

import json

import memory

GIB = 1 << 30


def entry(unit: str, mem: int, swap: int) -> str:
    return json.dumps({"USER_UNIT": unit, "MEMORY_PEAK": str(mem), "MEMORY_SWAP_PEAK": str(swap)}) + "\n"


JOURNAL = (
    json.dumps({"USER_UNIT": "job-paths1-77.scope", "MESSAGE": "Started"})
    + "\nnot json\n"
    + entry("job-paths1-77.scope", 5 * GIB, GIB)
    + entry("job-paths1-b-78.scope", 6 * GIB, 0)
    + entry("job-paths11-79.scope", 6 * GIB, 0)
)


def test_the_runs_own_unit() -> None:
    assert memory.parse(JOURNAL, "paths1") == {"memory": 5 * GIB, "swap": GIB}
    assert memory.parse(JOURNAL, "paths") == {}
    assert memory.parse(entry("job-build.service", 7, 8), "build") == {"memory": 7, "swap": 8}


def test_at_the_limit_it_says_so() -> None:
    found = memory.parse(JOURNAL, "paths1")
    doc = memory.verdict(found, {})
    assert doc == {"memory_mib": 5120, "swap_mib": 1024, "at_limit": ["swap"]}
    assert "swap (1024 MiB)" in (memory.warning(doc) or "")
    assert memory.verdict(found, {"JOB_SWAP": "6G"})["at_limit"] == []
    assert memory.verdict(found, {"JOB_SWAP": "6G", "JOB_MEM": "5120M"})["at_limit"] == ["memory"]
    assert memory.verdict(found, {"JOB_SWAP": "50%", "JOB_MEM": "infinity"})["at_limit"] == []


def test_no_warning_without_a_reason() -> None:
    assert memory.warning(None) is None
    assert memory.warning({"memory_mib": 1, "swap_mib": 1, "at_limit": []}) is None
