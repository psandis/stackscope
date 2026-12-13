"""Every stackscope command written in the README works. The commands are read from the README itself."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import ROOT, SOURCE


# These need the network and accepted vendor terms, or run until stopped.
NOT_RUN = ("stackscope icons fetch", "stackscope preview")


def commands() -> list[str]:
    blocks = re.findall(r"```bash\n(.*?)```", (ROOT / "README.md").read_text(encoding="utf-8"), flags=re.DOTALL)
    lines = [line.strip() for block in blocks for line in block.replace("\\\n", " ").splitlines()]
    return [line for line in lines if line.startswith("stackscope ") and not line.startswith(NOT_RUN)]


class ReadmeCommands(unittest.TestCase):
    def test_each_command_succeeds_in_order(self) -> None:
        self.assertTrue(commands(), "no commands were found in the README")
        env = {**os.environ, "PYTHONPATH": str(SOURCE), "PYTHONDONTWRITEBYTECODE": "1"}
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary) / "stackscope"
            shutil.copytree(ROOT / "examples", work / "examples")
            # "./my-repo" in the README stands for the reader's own project.
            shutil.copytree(ROOT / "examples" / "sample-app", work / "my-repo")
            for command in commands():
                with self.subTest(command=command):
                    arguments = [sys.executable, "-m", "stackscope", *shlex.split(command)[1:]]
                    done = subprocess.run(arguments, cwd=work, env=env, capture_output=True, text=True, timeout=60)

                    self.assertEqual(done.returncode, 0, done.stderr)
                    self.assertNotIn("Traceback", done.stderr)


if __name__ == "__main__":
    unittest.main()
