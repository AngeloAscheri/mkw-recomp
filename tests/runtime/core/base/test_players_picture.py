"""A player's own pictures (runtime/core/base/players.c player_picture, player_picture_set), cut from the source with
the platform's file calls on the host's stdio: the copy lands in the player's folder, an unreadable, empty or huge file
is refused without touching the one kept, and NULL takes it away.

Usage: uv run pytest tests/runtime/core/base/test_players_picture.py
"""

from __future__ import annotations

from pathlib import Path

import pytest

import srccut

ROOT = Path(__file__).resolve().parents[4]
SOURCE = ROOT / "runtime/core/base/players.c"

HARNESS = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define PLAT_PATH_MAX 512
#define PLAYER_PICTURE_MAX 64u   // the real one is 32 MiB
#define rt_log(...) ((void)0)
static int plat_file_exists(const char *p) {
    FILE *f = fopen(p, "rb");
    return f ? (fclose(f), 1) : 0;
}
static void plat_file_delete(const char *p) { remove(p); }
static int plat_file_mkdir_p(const char *p) { (void)p; return 1; }
static uint8_t *plat_file_read(const char *p, uint64_t *n) {
    FILE *f = fopen(p, "rb");
    if (!f) return NULL;
    uint8_t *d = (uint8_t *)malloc(4096);
    *n = fread(d, 1, 4096, f);
    fclose(f);
    return d;
}
static int plat_file_write_atomic(const char *p, const void *d, size_t n) {
    FILE *f = fopen(p, "wb");
    if (!f) return 0;
    const int ok = fwrite(d, 1, n, f) == n;
    fclose(f);
    return ok;
}

#include "picture.inc"

int main(int argc, char **argv) {   // FOLDER [SOURCE|-]: sets or takes away, then says what is kept
    char path[1200];
    int set = argc > 2 ? player_picture_set(argv[1], "avatar", strcmp(argv[2], "-") ? argv[2] : NULL) : 1;
    int have = player_picture(argv[1], "avatar", path, sizeof path);
    printf("%d %d %s\n", set, have, path);
    return 0;
}
"""


@pytest.fixture(scope="module")
def exe(tmp_path_factory: pytest.TempPathFactory) -> Path:
    code = SOURCE.read_text()
    picture = code[code.index("int player_picture(const char *dir") :]
    return srccut.build(tmp_path_factory.mktemp("picture"), HARNESS, {"picture.inc": picture})


def test_the_picture_is_copied_refused_and_taken_away(exe: Path, tmp_path: Path) -> None:
    good, empty, huge = tmp_path / "me.png", tmp_path / "empty.png", tmp_path / "huge.png"
    good.write_bytes(b"pixels")
    empty.write_bytes(b"")
    huge.write_bytes(b"x" * 65)
    player = tmp_path / "player"
    player.mkdir()

    def run(*args: str) -> list[str]:
        return srccut.run(exe, str(player), *args).stdout.split()[:2]

    assert run() == ["1", "0"]
    assert run(str(good)) == ["1", "1"]
    assert (player / "avatar.img").read_bytes() == b"pixels"
    for bad in (empty, huge, tmp_path / "missing.png"):
        assert run(str(bad)) == ["0", "1"]
    assert (player / "avatar.img").read_bytes() == b"pixels"
    assert run("-") == ["1", "0"]
