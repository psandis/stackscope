"""Loads the test cases. A case is a project folder and a hand written expected result.

tests/expected/<case>.json names the project and what scanning it must give. The tests
themselves hold no names or values, so a new case is new files only.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src"
EXTENSIONS = SOURCE / "stackscope" / "extensions"
sys.path.insert(0, str(SOURCE))

# Tests must not depend on what the person running them has in ~/.stackscope.
_HOME = tempfile.TemporaryDirectory(prefix="stackscope-tests-")
os.environ["STACKSCOPE_HOME"] = _HOME.name
os.environ.pop("STACKSCOPE_ALLOW_CODE", None)


def cases() -> list[tuple[str, dict]]:
    return [(path.stem, json.loads(path.read_text(encoding="utf-8")))
            for path in sorted((ROOT / "tests" / "expected").glob("*.json"))]


@contextlib.contextmanager
def prepared(case: dict):
    """A copy of the case's project, with the repositories and settings the case asks for."""
    previous = os.environ["STACKSCOPE_HOME"]
    with tempfile.TemporaryDirectory() as temporary:
        project = Path(temporary) / Path(case["project"]).name
        shutil.copytree(ROOT / case["project"], project)
        # Git does not allow committing a .git folder, so it is made here.
        for repository in case.get("repositories", []):
            (project / repository / ".git").mkdir()
        if "stackscope_home" in case:
            os.environ["STACKSCOPE_HOME"] = str(ROOT / case["stackscope_home"])
        try:
            yield project
        finally:
            os.environ["STACKSCOPE_HOME"] = previous
