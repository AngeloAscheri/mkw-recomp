"""Where the start screen's shortcut card goes (runtime/ui/launcher/launcher.cpp card_fits), cut from the source: in the
column only when it ends above the lines fixed at the window's bottom. In the window the start screen opens
(1152x648) its last button lay on the game files' line.

Usage: uv run pytest tests/runtime/ui/launcher/test_launcher_cards.py
"""

from __future__ import annotations

from pathlib import Path

import pytest

import srccut

ROOT = Path(__file__).resolve().parents[4]
SOURCE = ROOT / "runtime/ui/launcher/launcher.cpp"

HARNESS = r"""
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include "cut.inc"
int main(int argc, char **argv) {   // Y HEIGHT TOP GAP
    (void)argc;
    puts(card_fits(atof(argv[1]), atof(argv[2]), atof(argv[3]), atof(argv[4])) ? "column" : "aside");
    return 0;
}
"""


@pytest.mark.parametrize(
    ("geometry", "says"),
    [
        (("527", "111", "600", "8"), "aside"),  # the start screen's own window, from its screenshot
        (("527", "111", "860", "8"), "column"),  # a taller window
        (("527", "111", "646", "8"), "column"),  # just enough
        (("527", "111", "645", "8"), "aside"),
    ],
)
def test_the_card_never_covers_the_bottom_lines(tmp_path: Path, geometry: tuple[str, ...], says: str) -> None:
    line = next(ln for ln in SOURCE.read_text(encoding="utf-8").splitlines() if ln.startswith("static bool card_fits("))
    r = srccut.run(srccut.build(tmp_path, HARNESS, {"cut.inc": line + "\n"}), *geometry)
    assert r.returncode == 0 and r.stdout.strip() == says, r.stderr
