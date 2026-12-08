# SPDX-License-Identifier: GPL-3.0-or-later
"""The packing that makes Thor settings' "Run script as Root" run a script as one script (tools/menu_safe.py).   python -m unittest tests.test_menu_safe

That menu sends a file to AYN's root service one line at a time, each line on its own (OdinSettings 2.0, seen on the Thor on 2026-12-05). So a packed
file must have one line that runs and nothing else that does, and that line must run only the script it was made with."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import menu_safe  # noqa: E402

SOURCES = {"thor-npu-check": "scripts/thor-npu-check.in.sh", "thor-npu-on": "scripts/thor-npu-on.in.sh", "thor-npu-test": "scripts/thor-npu-test.in.sh"}


def sh():
    for c in (shutil.which("sh"), r"C:\Program Files\Git\bin\sh.exe"):
        if c and Path(c).exists():
            return c
    return None


def packed(name):
    return menu_safe.wrap(name, menu_safe.source(name), "#KO QUJD\n")


class Packing(unittest.TestCase):
    def check_packed(self, name, text):
        lines = text.rstrip("\n").split("\n")
        live = [l for l in lines if l.strip() and not l.startswith("#")]
        self.assertEqual(len(live), 1, f"{name}: lines the menu would run: {live[:3]}")
        self.assertTrue(live[0].startswith(f"for f in {menu_safe.FOLDER}/*.sh;do "))
        # every line goes to the root service, comments too: none may be longer than what it was seen to take whole
        self.assertLessEqual(max(len(l) for l in lines), menu_safe.LIMIT)
        body = menu_safe.unwrap(text)
        sha = menu_safe.body_sha(body)
        self.assertEqual(live[0].count(sha[:menu_safe.HEX]), 1)  # the launcher carries the hash of what it runs, not a marker the file declares
        self.assertTrue(any(l.startswith("#@ ") and l.endswith(sha) for l in lines))
        return body

    def test_every_script_has_one_live_line_and_its_script_whole(self):
        for name, src in SOURCES.items():
            with self.subTest(name):
                body = self.check_packed(name, packed(name))
                self.assertEqual(body, menu_safe.split(menu_safe.source(name))[1])
                self.assertNotIn("setsid sh \"$0\"", body)  # the script no longer starts itself again: the launcher does it

    def test_the_built_files_if_there(self):
        for name in SOURCES:
            f = R / "dist" / f"{name}.sh"
            if f.exists():
                with self.subTest(name):
                    self.check_packed(name, f.read_text(encoding="utf-8"))

    def test_the_payload_stays_comments(self):
        with self.assertRaises(AssertionError):
            menu_safe.wrap("thor-npu-zz", "#!/system/bin/sh\necho hi\n", "reboot\n")


@unittest.skipUnless(sh(), "no POSIX shell here")
class Shell(unittest.TestCase):
    """The launcher under a real shell: Git's sh on the PC (the Thor's own is mksh, tried on the device), with a folder of its own standing in for
    the Download folder."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        (self.d / "bin").mkdir()
        (self.d / "bin" / "setsid").write_text('#!/bin/sh\nexec "$@"\n', newline="\n")  # Git's shell has none; the Thor's toybox has
        self.env = dict(os.environ, PATH=str(self.d / "bin") + os.pathsep + os.environ.get("PATH", ""))
        p = self.d.as_posix()
        if p[1:3] == ":/":  # the shell's own form of a Windows path (C:/x is /c/x to it); on the Thor every full path starts with /
            p = "/" + p[0].lower() + p[2:]
        self.folder = p
        body = 'echo "$0|$1" > "$(dirname "$0")/ran.txt"\n'
        self.text = menu_safe.wrap("thor-npu-zz", "#!/system/bin/sh\n# a test\n" + body, folder=p)
        self.f = self.d / "thor-npu-zz.sh"
        self.f.write_text(self.text, encoding="utf-8", newline="\n")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def ran(self):
        for _ in range(50):
            if (self.d / "ran.txt").exists() and (self.d / "ran.txt").read_text().strip():
                return (self.d / "ran.txt").read_text().strip()
            time.sleep(0.1)
        return None

    def line(self):
        return next(l for l in self.text.split("\n") if l.startswith("for f in "))

    def menu(self):
        """The launcher line alone, as the menu sends it: from /, with $0 "sh"."""
        subprocess.run([sh(), "-c", self.line()], cwd="/", env=self.env, capture_output=True, timeout=30)

    def test_started_whole(self):
        subprocess.run([sh(), "thor-npu-zz.sh"], cwd=self.d, env=self.env, check=True, capture_output=True, timeout=30)
        self.assertEqual(self.ran(), f"{self.folder}/thor-npu-zz.sh|")

    def test_the_launcher_line_alone(self):
        self.menu()
        self.assertEqual(self.ran(), f"{self.folder}/thor-npu-zz.sh|")

    def test_a_changed_script_does_not_run(self):
        self.f.write_text(self.text.replace('#: echo "$0|$1"', '#: echo "$0|$1|changed"'), encoding="utf-8", newline="\n")
        self.menu()
        time.sleep(1)
        self.assertFalse((self.d / "ran.txt").exists())

    def test_a_planted_file_does_not_run(self):
        # another .sh in the same folder, found first, with this build's own launcher and hash line but a script of its own
        planted = "\n".join(l for l in self.text.split("\n") if not l.startswith("#: ")) + '\n#: echo planted > "$(dirname "$0")/planted.txt"\n'
        (self.d / "a.sh").write_text(planted, encoding="utf-8", newline="\n")
        self.menu()
        self.assertEqual(self.ran(), f"{self.folder}/thor-npu-zz.sh|")
        time.sleep(0.5)
        self.assertFalse((self.d / "planted.txt").exists())

    def test_every_other_line_alone_does_nothing(self):
        for l in self.text.split("\n"):
            if l and not l.startswith("for f in "):
                subprocess.run([sh(), "-c", l], cwd=self.d, env=self.env, capture_output=True, timeout=30)
        self.assertEqual(sorted(p.name for p in self.d.iterdir()), ["bin", "thor-npu-zz.sh"])

    def test_the_real_scripts_parse(self):
        for name in SOURCES:
            with self.subTest(name):
                r = subprocess.run([sh(), "-n"], input=menu_safe.unwrap(packed(name)), env=self.env, capture_output=True, text=True, timeout=30)
                self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
