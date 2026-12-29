#!/usr/bin/env python3
"""Tests for temp_sandbox default paths (NIN-922).

Run: python3 -m unittest scripts/test_temp_sandbox.py
(or python3 scripts/test_temp_sandbox.py)
"""
import contextlib
import io
import os
import re
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import temp_sandbox
from mutation_runner import resolve_log_dir
from temp_sandbox import (
    default_temp_sandbox_dir,
    ensure_temp_sandbox_dir,
    project_path_key,
)


class TempSandboxTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name) / "temp-root"
        self.base.mkdir()
        self.proj_a = Path(self._tmp.name) / "proj-a"
        self.proj_b = Path(self._tmp.name) / "proj-b"
        self.proj_a.mkdir()
        self.proj_b.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def test_same_project_same_key_and_folder(self):
        self.assertEqual(project_path_key(self.proj_a),
                         project_path_key(self.proj_a))
        self.assertRegex(project_path_key(self.proj_a),
                         r"^v1-[0-9a-f]{16}$")
        folder = default_temp_sandbox_dir(self.proj_a, base=self.base)
        self.assertEqual(folder.parent, self.base)
        self.assertEqual(folder.name, project_path_key(self.proj_a))

    def test_different_projects_different_folders(self):
        self.assertNotEqual(project_path_key(self.proj_a),
                            project_path_key(self.proj_b))
        self.assertNotEqual(
            default_temp_sandbox_dir(self.proj_a, base=self.base),
            default_temp_sandbox_dir(self.proj_b, base=self.base))

    def test_path_normalisation(self):
        key = project_path_key(self.proj_a)
        # Trailing slash and .. segments.
        self.assertEqual(
            project_path_key(str(self.proj_a) + "/"), key)
        self.assertEqual(
            project_path_key(self.proj_b / ".." / "proj-a"), key)
        # Relative vs absolute (relative to the caller's cwd).
        cwd = os.getcwd()
        try:
            os.chdir(self._tmp.name)
            self.assertEqual(project_path_key("proj-a"), key)
            self.assertEqual(project_path_key("./proj-a/"), key)
        finally:
            os.chdir(cwd)

    def test_symlink_to_same_project_same_key(self):
        link = Path(self._tmp.name) / "proj-a-link"
        try:
            link.symlink_to(self.proj_a, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        self.assertEqual(project_path_key(link),
                         project_path_key(self.proj_a))

    def test_missing_or_file_project_path_rejected(self):
        with self.assertRaises(FileNotFoundError):
            project_path_key(Path(self._tmp.name) / "no-such-project")
        a_file = Path(self._tmp.name) / "a-file"
        a_file.write_text("x")
        with self.assertRaises(NotADirectoryError):
            project_path_key(a_file)

    def test_concurrent_projects_do_not_collide(self):
        projects = []
        for i in range(4):
            proj = Path(self._tmp.name) / f"proj-{i}"
            proj.mkdir()
            projects.append(proj)

        def work(proj):
            folder = ensure_temp_sandbox_dir(proj, base=self.base)
            (folder / "marker.txt").write_text(proj.name)
            return folder

        jobs = [proj for proj in projects for _ in range(4)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            folders = list(pool.map(work, jobs))
        self.assertEqual(len(set(folders)), len(projects))
        for proj in projects:
            folder = default_temp_sandbox_dir(proj, base=self.base)
            self.assertEqual(
                (folder / "marker.txt").read_text(), proj.name)

    @unittest.skipUnless(os.name == "posix", "POSIX modes only")
    def test_ensure_creates_0700_and_is_idempotent(self):
        folder = ensure_temp_sandbox_dir(self.proj_a, base=self.base)
        self.assertTrue(folder.is_dir())
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        self.assertEqual(
            ensure_temp_sandbox_dir(self.proj_a, base=self.base),
            folder)

    def test_ensure_refuses_preplaced_symlink(self):
        elsewhere = Path(self._tmp.name) / "elsewhere"
        elsewhere.mkdir()
        target = default_temp_sandbox_dir(self.proj_a, base=self.base)
        try:
            target.symlink_to(elsewhere, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        with self.assertRaises(RuntimeError):
            ensure_temp_sandbox_dir(self.proj_a, base=self.base)
        self.assertEqual(list(elsewhere.iterdir()), [])

    @unittest.skipUnless(hasattr(os, "getuid"), "POSIX owner only")
    def test_ensure_refuses_other_owner(self):
        ensure_temp_sandbox_dir(self.proj_a, base=self.base)
        with mock.patch.object(os, "getuid",
                               return_value=os.getuid() + 1):
            with self.assertRaises(RuntimeError):
                ensure_temp_sandbox_dir(self.proj_a, base=self.base)

    def test_default_base_is_system_temp(self):
        folder = default_temp_sandbox_dir(self.proj_a)
        self.assertEqual(folder.parent, Path(tempfile.gettempdir()))

    def test_key_length_validation(self):
        with self.assertRaises(ValueError):
            project_path_key(self.proj_a, length=4)
        self.assertRegex(project_path_key(self.proj_a, length=32),
                         r"^v1-[0-9a-f]{32}$")

    def test_explicit_log_dir_unchanged_default_is_hashed(self):
        sandbox_a = self.proj_a / "sandbox"
        sandbox_b = self.proj_b / "sandbox"
        sandbox_a.mkdir()
        sandbox_b.mkdir()
        explicit = Path(self._tmp.name) / "my-logs"
        self.assertEqual(
            resolve_log_dir({"log_dir": str(explicit)}, sandbox_a),
            explicit)
        default_a = resolve_log_dir({}, sandbox_a)
        default_b = resolve_log_dir({}, sandbox_b)
        self.assertNotEqual(default_a, default_b)
        self.assertEqual(default_a.name, "mutation-logs")
        self.assertEqual(default_a.parent.name,
                         project_path_key(sandbox_a))

    def test_cli_prints_and_creates(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = temp_sandbox.main(
                [str(self.proj_a), "--base", str(self.base),
                 "--mkdir"])
        self.assertEqual(code, 0)
        printed = Path(out.getvalue().strip())
        self.assertEqual(
            printed,
            default_temp_sandbox_dir(self.proj_a, base=self.base))
        self.assertTrue(printed.is_dir())

    def test_cli_missing_project_exits_2(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = temp_sandbox.main(
                [str(Path(self._tmp.name) / "nope")])
        self.assertEqual(code, 2)
        self.assertIn("does not exist", err.getvalue())


if __name__ == "__main__":
    unittest.main()
