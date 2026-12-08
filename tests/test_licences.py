# SPDX-License-Identifier: GPL-3.0-or-later
"""The APK's licence notices (tools/licences.py, app/licenses/index): every file the build puts into the APK is in a part of the index, every
part's licence text is in this repository as pinned, and the APK check fails on each kind of gap. A built APK in app/out is checked too."""
import contextlib
import hashlib
import io
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import licences  # noqa: E402

BUILD = (R / "app" / "build.ps1").read_text(encoding="utf-8")
# Parts whose licence the owner has not chosen yet (none since 2026-12-07: scripts/ and tools/ are GPL-3.0-or-later). One added here waits
# for the owner's choice; the choice means a licence and its text in the index.
# Licence texts for parts of the repository that the APK does not carry (docs/ is CC BY-SA 4.0; no document ships in the APK).
REPO_ONLY = {"CC-BY-SA-4.0.txt"}
UNDECLARED_FOR_NOW = set()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def qairt_files():
    """The QAIRT files app/build.ps1 takes (its $qnn table), as APK entries."""
    table = BUILD[BUILD.index("$qnn = [ordered]@{"):]
    table = table[:table.index("\n}")]
    rels = re.findall(r"'(lib\\[^']+)'", table)
    assert len(rels) == 4, rels
    return ["lib/arm64-v8a/" + r.split("\\")[-1] if "aarch64-android" in r else "assets/" + r.split("\\")[-1] for r in rels]


def apk_files():
    """The files app/build.ps1 puts into an APK without QNN, from the repository: what the index has to cover."""
    names = ["AndroidManifest.xml", "resources.arsc", "classes.dex"]
    names += ["res/" + p.relative_to(R / "app" / "res").as_posix() for p in sorted((R / "app" / "res").rglob("*")) if p.is_file()]
    names += ["assets/" + p.name for p in sorted((R / "app" / "assets").glob("*.sh"))]
    names += ["assets/" + p.name for p in sorted((R / "demo" / "nets").glob("*.net"))]
    dist = re.search(r"foreach \(\$n in ('thor-npu-[^\n]+)\)", BUILD).group(1)
    names += ["assets/" + n for n in re.findall(r"'([^']+)'", dist)]
    names += ["assets/thor-npu-demo", "assets/libthorflow_skel.so"]
    names += sorted(set(re.findall(r"'(lib/arm64-v8a/libthornpu_[a-z]+\.so)'", BUILD)))
    return names


def fake_qairt(folder, inv):
    """Stand-ins for QAIRT's two licence files (not in this repository), with the index's pins moved to them."""
    for t in inv.texts.values():
        if t["from"].startswith("qairt:"):
            b = f"stand-in for {t['text']}\n".encode()
            (Path(folder) / t["from"][len("qairt:"):]).write_bytes(b)
            t["sha256"] = sha(b)
    return folder


def make_apk(path, inv, qnn, tmp, drop=(), extra=(), change=None, backslash=None):
    """An APK-shaped zip: the build's files (dummy bytes), a signature folder and the build's assets/licenses."""
    assets = Path(tmp) / ("out-qnn" if qnn else "out")
    if not assets.exists():
        with contextlib.redirect_stdout(io.StringIO()):
            licences.build(assets, "9.9.9", "0123456789ab", fake_qairt(tmp, inv) if qnn else None, inv=inv)
    entries = apk_files() + (qairt_files() if qnn else []) + ["META-INF/MANIFEST.MF", "META-INF/THORNPU.SF"]
    entries += [licences.FOLDER + p.name for p in sorted((assets / "licenses").iterdir())]
    with zipfile.ZipFile(path, "w") as z:
        for e in entries + list(extra):
            if e in drop:
                continue
            if e.startswith(licences.FOLDER) and e not in extra:
                b = (assets / "licenses" / e[len(licences.FOLDER):]).read_bytes()
            else:
                b = b"x"
            if change and e == change:
                b += b" changed"
            info = zipfile.ZipInfo(e)
            if e == backslash:
                info.filename = e[:e.rindex("/")] + "\\" + e[e.rindex("/") + 1:]   # (as aapt2 on Windows names a subfolder's files)
            z.writestr(info, b)
    return path


class Declared(unittest.TestCase):
    """Every file of tests/, docs/, .github/ and tools/, each whole script of scripts/ (the *.in.sh files: the fragments beside them are
    pasted into those, and a line added to a fragment would change every packed script's hash), and the files at the top say their licence
    in an SPDX line (docs/: CC-BY-SA-4.0; the rest GPL-3.0-or-later), and LICENSE names each licence text that LICENSES/ holds."""

    def test_spdx_lines(self):
        top = Path(__file__).resolve().parent.parent
        try:
            listed = subprocess.run(["git", "ls-files", "tests", "docs", ".github", "tools", "scripts/*.in.sh"], cwd=top,
                                    capture_output=True, text=True, check=True).stdout.split()
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("not a git checkout")
        listed += [".gitattributes", ".gitignore", "README.md"]
        for f in listed:
            if not (top / f).exists():
                continue   # (deleted, not yet committed)
            want = "CC-BY-SA-4.0" if f.startswith("docs/") else "GPL-3.0-or-later"
            if f.endswith(".png"):
                with self.subTest(f=f):
                    self.assertIn(f"SPDX-License-Identifier: {want}".encode("ascii"), (top / f).read_bytes())
                continue
            head = "\n".join((top / f).read_text(encoding="utf-8").splitlines()[:3])
            with self.subTest(f=f):
                self.assertIn(f"SPDX-License-Identifier: {want}", head)

    def test_licence_file_names_every_text(self):
        top = Path(__file__).resolve().parent.parent
        text = (top / "LICENSE").read_text(encoding="utf-8")
        for t in sorted((top / "LICENSES").iterdir()):
            with self.subTest(text=t.name):
                self.assertIn(f"LICENSES/{t.name}", text)


class Index(unittest.TestCase):
    def test_index_is_valid_and_its_texts_are_here_as_pinned(self):
        inv = licences.Inventory.read()
        here = {p.name for p in (R / "LICENSES").iterdir()}
        named = {t["from"][len("LICENSES/"):] for t in inv.texts.values() if t["from"].startswith("LICENSES/")}
        self.assertLessEqual(REPO_ONLY, here, "every text for the repository alone is in LICENSES")
        self.assertFalse(REPO_ONLY & named, "a text for the repository alone is not one the APK carries")
        self.assertEqual(here - REPO_ONLY, named, "every other file of LICENSES is a text of the index, and every LICENSES text of the index is there")
        for t in inv.texts.values():
            if t["from"].startswith("LICENSES/"):
                self.assertEqual(sha((R / t["from"]).read_bytes()), t["sha256"], t["text"])

    def test_every_file_the_build_puts_in_is_in_a_part(self):
        inv = licences.Inventory.read()
        self.assertEqual(licences.check_entries(inv, apk_files(), False), [])
        self.assertEqual(licences.check_entries(inv, apk_files() + qairt_files(), True), [])
        self.assertTrue(licences.check_entries(inv, apk_files() + qairt_files(), False), "QNN's files in a build without QNN")

    def test_only_the_scripts_wait_for_a_licence(self):
        inv = licences.Inventory.read()
        undeclared = {p["name"] for p in inv.parts if p["licence"] == licences.UNDECLARED}
        self.assertLessEqual(undeclared, UNDECLARED_FOR_NOW)

    def test_notice_names_where_the_source_is(self):
        inv = licences.Inventory.read()
        index, notice = licences.render(inv, "0.7.0", "0123456789ab", True)
        n = notice.decode()
        flat = " ".join(n.split())   # (the NOTICE wraps its lines at 78)
        for s in ("https://github.com/daniel-h-0/thor-npu-kit/tree/v0.7.0", "commit 0123456789ab",
                  "https://github.com/daniel-h-0/lsfg-hexagon/tree/d6e28e43ddacc2d0dcfa675f2ec8d534f4fbde26",
                  "https://github.com/igv/FSRCNN-TensorFlow", "Qualcomm Technologies, Inc.", "Qualcomm Innovation Center, Inc.",
                  "Copyright (C) 2017-2021 igv", "Kacper Michajłow", "Terms and Conditions of Use", "requantised to 8 bits",
                  "section 7", "Qualcomm AI Runtime SDK (QAIRT)", "The Android Open Source Project", "the Thor NPU Kit contributors"):
            self.assertIn(s, flat)
        self.assertNotIn("@", n.replace("@VERSION", "").replace("@COMMIT", ""), "no placeholder left")
        self.assertEqual(len(re.findall(r"^name: ", index.decode(), re.M)), len(inv.parts))
        self.assertEqual(n.count("\n" + "-" * 78 + "\n"), len(inv.parts))
        self.assertEqual(licences.render(inv, "0.7.0", "0123456789ab", False)[1].decode().count("-" * 78), len(inv.parts) - 1)

    def test_bad_indexes_are_refused(self):
        good = (R / "app" / "licenses" / "index").read_text(encoding="utf-8")
        bad = {
            "a continuation first": "  x\n" + good,
            "an unknown field": good.replace("holder: Qualcomm Technologies", "owner: Qualcomm Technologies"),
            "a declared licence with no text": good.replace("texts: ArtCNN-MIT.txt\n", "texts:\n"),
            "an unused text": good + "\ntext: extra.txt\nsha256: " + "0" * 64 + "\nfrom: LICENSES/extra.txt\n",
            "an unknown text": good.replace("texts: ArtCNN-MIT.txt\n", "texts: ArtCNN.txt\n"),
            "a QAIRT text outside a qairt part": good.replace("texts: ArtCNN-MIT.txt\n", "texts: ArtCNN-MIT.txt QAIRT-NOTICE.txt\n"),
            "a build's field": good.replace("kit: Thor NPU Kit\n", "kit: Thor NPU Kit\nversion: 1\n"),
        }
        for why, text in bad.items():
            with self.subTest(why), self.assertRaises(ValueError):
                licences.Inventory(text)


class Check(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inv = licences.Inventory.read()

    def problems(self, qnn=False, **kw):
        apk = make_apk(Path(self.tmp.name) / "t.apk", self.inv, qnn, self.tmp.name, **kw)
        return licences.check(apk, qnn, inv=self.inv)

    def test_a_complete_apk_passes(self):
        self.assertEqual(self.problems(), [])
        self.assertEqual(self.problems(qnn=True), [])

    def test_each_gap_fails(self):
        cases = {
            "a file in no part": dict(extra=["assets/extra.bin"]),
            "a native library in no part": dict(extra=["lib/arm64-v8a/libextra.so"]),
            "a part's file missing": dict(drop=["assets/thor-npu-demo"]),
            "a network missing": dict(drop=["assets/artcnn-c4f16.net"]),
            "a licence text missing": dict(drop=[licences.FOLDER + "GPL-2.0.txt"]),
            "a licence text changed": dict(change=licences.FOLDER + "LGPL-3.0.txt"),
            "the NOTICE changed": dict(change=licences.FOLDER + "NOTICE.txt"),
            "the NOTICE missing": dict(drop=[licences.FOLDER + "NOTICE.txt"]),
            "the index changed": dict(change=licences.FOLDER + "index"),
            "a stray licence file": dict(extra=[licences.FOLDER + "stray.txt"]),
            "QNN's library without QNN": dict(extra=["lib/arm64-v8a/libQnnHtp.so"]),
            "a backslash in a name": dict(backslash=licences.FOLDER + "index"),
        }
        for why, kw in cases.items():
            with self.subTest(why):
                self.assertTrue(self.problems(**kw), why)
        with self.subTest("QNN's library missing from a build with it"):
            self.assertTrue(self.problems(qnn=True, drop=["lib/arm64-v8a/libQnnHtpPrepare.so"]))
        with self.subTest("a QNN licence text missing from a build with it"):
            self.assertTrue(self.problems(qnn=True, drop=[licences.FOLDER + "QAIRT-LICENSE.pdf"]))
        with self.subTest("a build said to be without QNN"):
            apk = make_apk(Path(self.tmp.name) / "q.apk", self.inv, True, self.tmp.name)
            self.assertTrue(licences.check(apk, False, inv=self.inv))


class Built(unittest.TestCase):
    """What app/build.ps1 last built here of the manifest's version (CI's APK job builds one without QNN before it runs these)."""

    def test_built_apks_pass(self):
        version = re.search(r'android:versionName="([^"]+)"', (R / "app" / "AndroidManifest.xml").read_text(encoding="utf-8")).group(1)
        out = R / "app" / "out"
        apks = [a for a in (out / f"thor-npu-{version}.apk", out / f"thor-npu-{version}-noqnn.apk") if a.is_file()]
        if not apks:
            self.skipTest("no APK built in app/out")
        for apk in apks:
            with self.subTest(apk.name):
                self.assertEqual(licences.check(apk, not apk.stem.endswith("-noqnn")), [])


if __name__ == "__main__":
    unittest.main()
