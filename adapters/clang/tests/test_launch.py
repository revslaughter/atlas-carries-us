"""Tests the ways to start the adapter: from its folder, as a release ships it, and with --libclang."""

import contextlib
import io
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

#: The adapter's folder in this repository.
HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from acu_adapter_clang import __main__ as command  # noqa: E402
from acu_adapter_clang import libclang  # noqa: E402


class PackedFolder(unittest.TestCase):
    """Runs a copy of the files that the Dockerfile puts into a release."""

    def setUp(self) -> None:
        """Makes the folder acu-adapter-clang, and a working folder that holds a trap."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        #: The packed adapter.
        self.packed = pathlib.Path(temp.name) / "acu-adapter-clang"
        self.packed.mkdir()
        shutil.copy(HERE / "__main__.py", self.packed)
        shutil.copytree(HERE / "acu_adapter_clang", self.packed / "acu_adapter_clang", ignore=shutil.ignore_patterns("__pycache__"))
        #: A working folder whose json.py stops any program that imports it.
        self.work = pathlib.Path(temp.name) / "work"
        self.work.mkdir()
        (self.work / "json.py").write_text("raise SystemExit('the working folder ran')\n", encoding="utf-8")

    def run_packed(self, *args: str, given: str = "", **env: str) -> subprocess.CompletedProcess[str]:
        """Runs the packed folder with this Python, in the working folder."""
        return subprocess.run([sys.executable, str(self.packed), *args], input=given, capture_output=True, text=True, cwd=self.work, env={**os.environ, **env})

    def test_the_folder_names_its_libclang(self) -> None:
        """The folder starts, loads libclang and names it, also under Python's safe path."""
        for env in ({}, {"PYTHONSAFEPATH": "1"}):
            got = self.run_packed("--libclang", **env)
            self.assertEqual(got.returncode, 0, got.stderr)
            self.assertRegex(got.stdout, r"^.*clang version \d+.* in .+\n$")

    def test_a_bad_request_fails(self) -> None:
        """A request that holds no JSON gives exit code 2 and one message."""
        got = self.run_packed(given="no request")
        self.assertEqual(got.returncode, 2, got.stderr)
        self.assertTrue(got.stderr.startswith("acu-adapter-clang: "), got.stderr)

    def test_the_folder_holds_the_stand_in_headers(self) -> None:
        """The headers that stand in for a test framework sit on the disk."""
        self.assertTrue((self.packed / "acu_adapter_clang" / "stubs" / "gtest" / "gtest.h").is_file())


class LibclangFlag(unittest.TestCase):
    """Tests --libclang on a machine without libclang."""

    def test_no_libclang_fails_with_the_next_step(self) -> None:
        """The flag exits with 2, prints nothing to standard output and names ACU_LIBCLANG."""
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(libclang, "candidates", return_value=[]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = command.main(["--libclang"])
        self.assertEqual((code, out.getvalue()), (2, ""))
        self.assertIn("found no libclang of LLVM 17 or later", err.getvalue())
        self.assertIn("ACU_LIBCLANG", err.getvalue())


if __name__ == "__main__":
    unittest.main()
