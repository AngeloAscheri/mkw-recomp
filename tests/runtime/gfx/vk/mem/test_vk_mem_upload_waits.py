"""The replay's waits for the GPU outside vk_sync_fence_wait are counted as fence waits (perf_begin, perf_end with
PERF_FENCE), read from the source: runtime/gfx/vk/mem/vk_mem_upload.c and vk_sync.c vk_sync_part_wait.

Why: frames of 200-600 ms that were the replay thread waiting for the GPU's uploads read "replay 575.0, fence/present
wait 0.2" in the log's worst frames, so players' logs named the recording for what the GPU took (22/12/2026).

Usage: uv run pytest tests/runtime/gfx/vk/mem/test_vk_mem_upload_waits.py
"""

from __future__ import annotations

import re
from pathlib import Path

import srccut

ROOT = Path(__file__).resolve().parents[5]


def counted(body: str) -> bool:
    return bool(re.search(r"perf_begin\(\);.*vkWait\w+\(.*perf_end\(PERF_FENCE, p0\);", body, re.S))


def test_every_upload_wait_is_counted() -> None:
    source = ROOT / "runtime/gfx/vk/mem/vk_mem_upload.c"
    wait = srccut.function(source, "static void batch_wait(")
    assert counted(wait)
    rest = source.read_text(encoding="utf-8").replace(wait, "")
    assert not re.search(r"vkWait(ForFences|Semaphores)\(", rest)  # all of them through batch_wait
    assert rest.count("batch_wait(") == 2


def test_a_parts_wait_is_counted() -> None:
    assert counted(srccut.function(ROOT / "runtime/gfx/vk/device/vk_sync.c", "void vk_sync_part_wait("))
