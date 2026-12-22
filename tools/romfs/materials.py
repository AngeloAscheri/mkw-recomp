# /// script
# requires-python = ">=3.14"
# dependencies = ["xxhash"]
# ///
"""The materials of the game's models (Model/*.bfres) with the texture and sampler of each slot, and the textures'
(Tex/*.bntx) shape and content hash, read from the RomFS without running the game.

Why: a picture fault of one surface asks what sets it apart from the rest. #1314 (tiled water at 16x filtering): this
census showed the water's sampler parameters on some 18 000 other textures, so it had to be told apart by its content
(runtime/gfx/vk/tex/vk_tex_water.c, whose table is what `textures` prints). All 4 803 models take about 20 s.

Usage: uv run tools/romfs/materials.py bindings REGEX [--model REGEX] [--romfs DIR|FILE.nup]
           every material with a texture matching REGEX: model, material, slot, texture, anisotropy, filter, wrap, LOD
       uv run tools/romfs/materials.py samplers REGEX [--romfs ...]
           the sampler parameters of the textures matching REGEX, and how many other textures share each
       uv run tools/romfs/materials.py textures REGEX [--romfs ...]
           format, size, levels and XXH3 of the first 16 KiB of level 0 (vk_texpre_hash of the storage's start)
REGEX is searched in the name, e.g. "Special_Water_". Default RomFS: $MKW_GAME/romfs, game/romfs.
"""

from __future__ import annotations

import argparse
import os
import re
import struct
import sys
from collections import defaultdict
from collections.abc import Iterator
from compression import zstd
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/prepare"))
from nup import Nup, is_nup  # noqa: E402

HASHED = 16384


class Sampler(NamedTuple):
    """ResSamplerInfo of a material: wrap modes, compare, border, anisotropy, filter bits, LOD range and bias."""

    wrap_u: int
    wrap_v: int
    wrap_w: int
    compare: int
    border: int
    aniso: int
    filters: int
    lod_min: float
    lod_max: float
    lod_bias: float


class Binding(NamedTuple):
    model: str
    material: str
    slot: str
    texture: str
    sampler: Sampler


def u64(d: bytes, at: int) -> int:
    return struct.unpack_from("<Q", d, at)[0]


def text(d: bytes, at: int) -> str:
    n = struct.unpack_from("<H", d, at)[0]
    return d[at + 2 : at + 2 + n].decode("utf-8")


def slots(d: bytes, at: int) -> list[str]:
    """The keys of a ResDic, in order: a 16-byte node each after the root's."""
    n = struct.unpack_from("<I", d, at + 4)[0] if at else 0
    return [text(d, u64(d, at + 8 + 16 * (i + 1) + 8)) for i in range(n)]


def bindings(d: bytes, model: str) -> Iterator[Binding]:
    """Every texture slot of every material (FMAT) of a BFRES."""
    at = d.find(b"FMAT")
    while at >= 0:
        name, _, _, textures, _, samplers, names = struct.unpack_from("<7Q", d, at + 8)
        for i, slot in enumerate(slots(d, names)):
            s = Sampler(*struct.unpack_from("<6BH3f", d, samplers + 32 * i))
            yield Binding(model, text(d, name), slot, text(d, u64(d, textures + 8 * i)), s)
        at = d.find(b"FMAT", at + 4)


def bntx(d: bytes) -> tuple[int, int, int, int, bytes]:
    """The first texture of a BNTX: format, width, height, levels and the first HASHED bytes of its level 0."""
    at = u64(d, u64(d, 0x28))
    levels = struct.unpack_from("<H", d, at + 0x16)[0]
    fmt, _, w, h = struct.unpack_from("<4I", d, at + 0x1C)
    data = u64(d, u64(d, at + 0x70))
    return fmt, w, h, levels, d[data : data + HASHED]


class Romfs:
    """The files of a RomFS folder or .nup, decompressed when read."""

    def __init__(self, path: Path):
        self.path = path
        self.nup = Nup(path) if is_nup(path) else None
        self.entries = self.nup.files("romfs") if self.nup else {}

    def names(self, folder: str, ext: str) -> list[str]:
        if self.nup:
            return [n for n in self.entries if n.startswith(folder + "/") and ext in n]
        return [p.relative_to(self.path).as_posix() for p in (self.path / folder).rglob(f"*{ext}*") if p.is_file()]

    def read(self, name: str) -> bytes:
        d = self.nup.read(self.entries[name]) if self.nup else (self.path / name).read_bytes()
        return zstd.decompress(d) if d[:4] == b"\x28\xb5\x2f\xfd" else d


def read_models(job: tuple[Path, list[str]]) -> list[Binding]:
    fs = Romfs(job[0])
    return [b for n in job[1] for b in bindings(fs.read(n), n.removeprefix("Model/").split(".bfres")[0])]


def census(romfs: Path, model: str = "") -> list[Binding]:
    """The bindings of every model whose name matches, read on every core."""
    names = [n for n in Romfs(romfs).names("Model", ".bfres") if ".anim." not in n and re.search(model, n)]
    parts = min(len(names), 8 * (os.cpu_count() or 1))
    with ProcessPoolExecutor() as pool:
        return [b for part in pool.map(read_models, [(romfs, names[i::parts]) for i in range(parts)]) for b in part]


def shared(rows: list[Binding], pattern: str) -> dict[Sampler, tuple[set[str], set[str]]]:
    """For each sampler of the textures matching pattern: those textures, and the others with the same parameters."""
    by: defaultdict[Sampler, set[str]] = defaultdict(set)
    for b in rows:
        by[b.sampler].add(b.texture)
    out = {}
    for s, names in by.items():
        if mine := {n for n in names if re.search(pattern, n)}:
            out[s] = (mine, names - mine)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("bindings", "samplers", "textures"))
    ap.add_argument("regex")
    ap.add_argument("--model", default="", help="bindings: only the models matching this")
    ap.add_argument("--romfs", type=Path, default=Path(os.environ.get("MKW_GAME") or ROOT / "game") / "romfs")
    a = ap.parse_args()
    if a.what == "textures":
        import xxhash  # only here: the tests' environment does not have it

        fs = Romfs(a.romfs)
        for n in sorted(n for n in fs.names("Tex", ".bntx") if re.search(a.regex, n)):
            fmt, w, h, levels, head = bntx(fs.read(n))
            print(
                f"0x{xxhash.xxh3_64_hexdigest(head)}  {w}x{h} levels {levels} fmt {fmt:#x}  {Path(n).name.split('.bntx')[0]}"
            )
        return
    rows = census(a.romfs, a.model)
    if a.what == "bindings":
        for b in sorted(b for b in rows if re.search(a.regex, b.texture)):
            s = b.sampler
            print(f"{b.model}  {b.material}  {b.slot}  {b.texture}  aniso {s.aniso} filter {s.filters:#x} "
                  f"wrap {s.wrap_u}/{s.wrap_v}/{s.wrap_w} lod {s.lod_min:g}..{s.lod_max:g} bias {s.lod_bias:g}")  # fmt: skip
        return
    for s, (mine, others) in shared(rows, a.regex).items():
        print(f"{s}\n  matching: {len(mine)} ({', '.join(sorted(mine)[:8])})")
        print(f"  others with the same: {len(others)} ({', '.join(sorted(others)[:8])})")


if __name__ == "__main__":
    main()
