"""How much memory and swap a run's job took at its highest, against the limits the job gave it.

Why: a run held at its swap limit waits on every page it takes back, and nothing said so: paths1, paths2 and paths3
(1.9.0, 22/12/2026) all ended with "1G memory swap peak", the job's default cap, and frames of 400-650 ms of paths3
where nobody computes were read as the game's for an hour. systemd writes both peaks to the journal when the job's
unit ends; NAME.json keeps them and the last lines say it when one reached its limit.
"""

from __future__ import annotations

import json
import subprocess
import time

UNITS = {"K": 1 << 10, "M": 1 << 20, "G": 1 << 30, "T": 1 << 40}
DEFAULT = {"memory": "7G", "swap": "1G"}  # tools/runner/launch.py's JOB_MEM; the job runner's JOB_SWAP


def size(text: str) -> int | None:
    """systemd's 7G, 512M or plain bytes; None for a percentage or "infinity"."""
    text = text.strip()
    if text[-1:] in UNITS and text[:-1].replace(".", "", 1).isdigit():
        return int(float(text[:-1]) * UNITS[text[-1]])
    return int(text) if text.isdigit() else None


def parse(journal: str, name: str) -> dict[str, int]:
    """The peaks in the last journal entry (journalctl -o json) of a unit job-NAME-<pid>.scope or job-NAME.service."""
    out: dict[str, int] = {}
    for line in journal.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        unit = str(entry.get("USER_UNIT", ""))
        if unit != f"job-{name}.service" and not (
            unit.startswith(f"job-{name}-") and unit[len(f"job-{name}-") :].removesuffix(".scope").isdigit()
        ):
            continue
        for key, field in (("memory", "MEMORY_PEAK"), ("swap", "MEMORY_SWAP_PEAK")):
            if str(entry.get(field, "")).isdigit():
                out[key] = int(entry[field])
    return out


def peaks(name: str, since: float, env: dict[str, str], wait_s: float = 2.0) -> dict | None:
    """{"memory_mib", "swap_mib", "at_limit"} of the run that started at `since`; None without systemd's journal."""
    until = time.monotonic() + wait_s
    while True:
        cmd = ["journalctl", "--user", "--since", f"@{int(since)}", "-o", "json", "--no-pager"]
        try:
            found = parse(subprocess.run(cmd, capture_output=True, text=True, errors="replace").stdout, name)
        except OSError:
            return None
        if found or time.monotonic() >= until:
            break
        time.sleep(0.3)  # the entry comes just after the unit's end
    return verdict(found, env) if found else None


def verdict(found: dict[str, int], env: dict[str, str]) -> dict:
    limits = {
        "memory": size(env.get("JOB_MEM") or DEFAULT["memory"]),
        "swap": size(env.get("JOB_SWAP") or DEFAULT["swap"]),
    }
    at = [k for k, v in found.items() if limits[k] and v >= 0.98 * limits[k]]
    return {**{f"{k}_mib": v >> 20 for k, v in found.items()}, "at_limit": at}


def warning(memory: dict | None) -> str | None:
    if not memory or not memory["at_limit"]:
        return None
    which = " and ".join(f"{k} ({memory[f'{k}_mib']} MiB)" for k in memory["at_limit"])
    return (
        f"  MEMORY: the run reached its job's limit of {which}: its long frames may be waits for memory, not the game's "
        "(JOB_SWAP=4G, JOB_MEM give it more)"
    )
