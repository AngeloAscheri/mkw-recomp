"""The model and texture reader of tools/romfs/materials.py, over a BFRES and a BNTX made here: each material's slots
with their texture and sampler, which other textures share a sampler's parameters, and a texture's shape and the bytes
its hash is made of.

Usage: uv run pytest tests/tools/romfs/test_materials.py
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools/romfs"))
import materials


class Blob:
    def __init__(self, size: int):
        self.d = bytearray(size)

    def add(self, b: bytes) -> int:
        at = len(self.d)
        self.d += b + b"\0" * (-len(b) % 8)
        return at

    def text(self, s: str) -> int:
        return self.add(struct.pack("<H", len(s)) + s.encode())


def fmat(b: Blob, at: int, name: str, rows: list[tuple[str, str, int]]) -> None:
    """A material at `at` with (slot, texture, anisotropy) rows."""
    textures = b.add(b"".join(struct.pack("<Q", b.text(t)) for _, t, _ in rows))
    samplers = b.add(b"".join(struct.pack("<6BH3f12x", 0, 1, 2, 0, 0, an, 41, 0, 13, -0.5) for _, _, an in rows))
    keys = [b.text(s) for s, _, _ in rows]
    names = b.add(struct.pack("<4sI", b"_DIC", len(rows)) + b"\0" * 16 + b"".join(struct.pack("<8xQ", k) for k in keys))
    struct.pack_into("<4sI7Q", b.d, at, b"FMAT", 0, b.text(name), 0, 0, textures, 0, samplers, names)


def model() -> bytes:
    b = Blob(256)
    fmat(b, 0, "Mt_Water", [("_n0", "Water_Nrm", 1), ("bake0", "Bake", 2)])
    fmat(b, 128, "Mt_Rock", [("_a0", "Rock_Alb", 1)])
    return bytes(b.d)


def test_bindings() -> None:
    rows = list(materials.bindings(model(), "Lake"))
    assert [(r.model, r.material, r.slot, r.texture, r.sampler.aniso) for r in rows] == [
        ("Lake", "Mt_Water", "_n0", "Water_Nrm", 1),
        ("Lake", "Mt_Water", "bake0", "Bake", 2),
        ("Lake", "Mt_Rock", "_a0", "Rock_Alb", 1),
    ]
    s = rows[0].sampler
    assert (s.wrap_u, s.wrap_v, s.wrap_w, s.filters, s.lod_max, s.lod_bias) == (0, 1, 2, 41, 13, -0.5)


def test_shared_samplers() -> None:
    found = materials.shared(list(materials.bindings(model(), "Lake")), "Water")
    assert list(found.values()) == [({"Water_Nrm"}, {"Rock_Alb"})]


def test_bntx() -> None:
    b = Blob(0x30)
    info = b.add(bytes(0x80))
    struct.pack_into("<Q", b.d, 0x28, b.add(struct.pack("<Q", info)))
    struct.pack_into("<H", b.d, info + 0x16, 10)
    struct.pack_into("<4I", b.d, info + 0x1C, 0x3401, 0, 512, 256)
    data = b.add(b"\x5a" * 20000)
    struct.pack_into("<Q", b.d, info + 0x70, b.add(struct.pack("<Q", data)))
    assert materials.bntx(bytes(b.d)) == (0x3401, 512, 256, 10, b"\x5a" * materials.HASHED)
