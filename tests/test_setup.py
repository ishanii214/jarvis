"""The setup program for Windows (installer), tried in a make-believe world: folders, a desktop and a registry of its own, and a
server on this PC in place of python.org and PyPI. A small toy stands for Jarvis, so that setting up takes seconds.

installer\\try\\trial.py has the checks themselves. The one with the real Jarvis is too large for here: see installer\\README.md."""
from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

INSTALLER = Path(__file__).resolve().parent.parent / "installer"
WITHOUT_WINDOW = ["J1", "J22", "J4", "J5", "J6", "J7", "J9", "J10", "J12", "J13", "J14", "J15", "J17", "J17B", "E1", "E2", "E3"]
WITH_WINDOW = ["J2", "J11", "J16", "J23", "J24", "W1", "W2", "P100", "P150", "P200"]

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not (INSTALLER.parent / "jarvis").is_dir(), reason="only beside Jarvis")]


@pytest.fixture(scope="module")
def trial(tmp_path_factory: pytest.TempPathFactory) -> Iterator[ModuleType]:
    """Builds four versions of the toy, and gives the checks."""
    before = list(sys.path)
    os.environ["JARVIS_SETUP_TRIAL"] = str(tmp_path_factory.mktemp("setup"))
    sys.path[:0] = [str(INSTALLER), str(INSTALLER / "try")]
    try:
        import trial
        import world

        world.toys()
        trial.begin()
        yield trial
        trial.end()
    finally:
        del os.environ["JARVIS_SETUP_TRIAL"]
        sys.path[:] = before


@pytest.mark.parametrize("name", WITHOUT_WINDOW)
def test_without_a_window(trial: ModuleType, name: str) -> None:
    getattr(trial, name)()


@pytest.mark.window
@pytest.mark.parametrize("name", WITH_WINDOW)
def test_with_its_window(trial: ModuleType, name: str) -> None:
    getattr(trial, name)()
