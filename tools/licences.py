# SPDX-License-Identifier: GPL-3.0-or-later
"""The APK's licence notices, from app/licenses/index: the one list of every file in the APK, its licence, holder, source and changes.

  licences.py build <folder> --version V --commit C [--qairt <QAIRT SDK folder>]
      writes <folder>/licenses/, which the APK carries as assets/licenses/: this build's copy of the list, NOTICE.txt, and every licence text
      its parts name, each checked against the sha256 the list pins (the QAIRT ones are taken from the SDK, and only with --qairt)
  licences.py check <apk> [--qnn yes|no]
      fails if a file of the APK is in no part of the list, a part's file is missing (or there in a build without QNN), a licence text is
      missing, changed or extra, the APK's list or NOTICE.txt is not what app/licenses/index gives for its version and commit, or a file's
      name in the APK has a backslash (Android would not find it)
"""
import argparse
import hashlib
import re
import sys
import textwrap
import zipfile
from pathlib import Path

R = Path(__file__).resolve().parents[1]
INDEX = R / "app" / "licenses" / "index"
FOLDER = "assets/licenses/"
OWN = ("index", "NOTICE.txt")          # the two files of FOLDER that the build writes itself
UNDECLARED = "not yet declared"        # a part whose licence the owner has not chosen yet: it names no text
FIELDS = {
    "kit": ("kit", "version", "commit", "qnn", "source", "note", "permission"),   # (version, commit and qnn: only in a build's copy)
    "text": ("text", "sha256", "from"),
    "name": ("name", "files", "when", "licence", "texts", "holder", "source", "changes", "note"),
}
REQUIRED = {
    "kit": ("source",),
    "text": ("sha256", "from"),
    "name": ("files", "licence", "texts", "holder", "source", "changes"),
}


def parse(text):
    """The blocks of an index, in order: dicts of key to value (a value's continuation lines joined with one space)."""
    blocks, block, key = [], None, None
    for n, line in enumerate(text.split("\n"), 1):
        if line.startswith("#"):
            continue
        if not line.strip():
            block, key = None, None
            continue
        if line.startswith("  "):
            if key is None:
                raise ValueError(f"line {n}: a continuation with no value before it")
            block[key] = (block[key] + " " + line.strip()).strip()
            continue
        k, sep, v = line.partition(":")
        if not sep or not re.fullmatch(r"[a-z0-9-]+", k):
            raise ValueError(f"line {n}: not \"key: value\": {line[:60]!r}")
        if block is None:
            block = {}
            blocks.append(block)
            kind = k
            if kind not in FIELDS:
                raise ValueError(f"line {n}: a block must start with kit, text or name, not {k}")
        if k not in FIELDS[kind]:
            raise ValueError(f"line {n}: {k} is not a field of a {kind} block")
        if k in block:
            raise ValueError(f"line {n}: {k} twice in one block")
        block[k] = v.strip()
        key = k
    return blocks


class Inventory:
    def __init__(self, text):
        blocks = parse(text)
        kits = [b for b in blocks if "kit" in b]
        if len(kits) != 1 or "kit" not in blocks[0]:
            raise ValueError("the index needs one kit block, first")
        self.kit = kits[0]
        if {"version", "commit", "qnn"} & set(self.kit):
            raise ValueError("version, commit and qnn are for a build's copy of the index, not app/licenses/index")
        self.texts = {b["text"]: b for b in blocks if "text" in b}
        self.parts = [b for b in blocks if "name" in b]
        for b in blocks:
            kind = next(iter(b))
            missing = [k for k in REQUIRED[kind] if k not in b or (not b[k] and k != "texts")]
            if missing:
                raise ValueError(f"{kind} {b[kind]!r}: no {', '.join(missing)}")
        if len(self.texts) != sum("text" in b for b in blocks):
            raise ValueError("a text block twice")
        names = [p["name"] for p in self.parts]
        if len(set(names)) != len(names):
            raise ValueError("a part named twice")
        for t in self.texts.values():
            if not re.fullmatch(r"[0-9a-f]{64}", t["sha256"]):
                raise ValueError(f"text {t['text']}: sha256 is not 64 hex digits")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", t["text"]):
                raise ValueError(f"text {t['text']!r}: not a plain file name")
            if not (t["from"].startswith("qairt:") or t["from"].startswith("LICENSES/")):
                raise ValueError(f"text {t['text']}: from must be LICENSES/<file> or qairt:<file>")
        for p in self.parts:
            if p.get("when", "always") not in ("always", "qairt"):
                raise ValueError(f"{p['name']}: when is always or qairt")
            if not p["files"].split():
                raise ValueError(f"{p['name']}: no files")
            texts = p["texts"].split()
            if not texts and p["licence"] != UNDECLARED:
                raise ValueError(f"{p['name']}: no licence text (only a licence \"{UNDECLARED}\" may have none)")
            if texts and p["licence"] == UNDECLARED:
                raise ValueError(f"{p['name']}: a licence \"{UNDECLARED}\" names no text")
            for t in texts:
                if t not in self.texts:
                    raise ValueError(f"{p['name']}: text {t} has no text block")
                if self.texts[t]["from"].startswith("qairt:") and p.get("when") != "qairt":
                    raise ValueError(f"{p['name']}: text {t} comes from the QAIRT SDK, so the part must be when: qairt")
        used = {t for p in self.parts for t in p["texts"].split()}
        if set(self.texts) - used:
            raise ValueError("text blocks no part names: " + ", ".join(sorted(set(self.texts) - used)))

    @classmethod
    def read(cls, path=INDEX):
        return cls(Path(path).read_bytes().decode("utf-8"))

    def parts_for(self, qnn):
        return [p for p in self.parts if qnn or p.get("when", "always") != "qairt"]

    def texts_for(self, qnn):
        names = []
        for p in self.parts_for(qnn):
            names += [t for t in p["texts"].split() if t not in names]
        return names


def fill(value, version, commit):
    return value.replace("@VERSION@", version).replace("@COMMIT@", commit)


def render(inv, version, commit, qnn):
    """This build's copy of the index (one line a value) and its NOTICE.txt, both as bytes."""
    if not re.fullmatch(r"[0-9A-Za-z.+-]+", version) or "\n" in commit or not commit:
        raise ValueError("a plain version and a one-line commit are needed")
    f = lambda v: fill(v, version, commit)  # noqa: E731
    parts = inv.parts_for(qnn)
    lines = [f"# Thor NPU Kit {version}: the files of this APK, their licences and sources (app/licenses/index as app/build.ps1 wrote it for "
             "this build).", "",
             "kit: " + inv.kit["kit"], "version: " + version, "commit: " + commit, "qnn: " + ("yes" if qnn else "no"),
             "source: " + f(inv.kit["source"])]
    for k in ("note", "permission"):
        if inv.kit.get(k):
            lines.append(f"{k}: " + f(inv.kit[k]))
    for t in inv.texts_for(qnn):
        lines += ["", "text: " + t, "sha256: " + inv.texts[t]["sha256"]]
    for p in parts:
        lines += [""] + [f"{k}: {f(p[k])}".rstrip() for k in FIELDS["name"] if k in p and k != "when"]
    index = "\n".join(lines) + "\n"

    def wrap(label, value, width=78):
        return textwrap.fill(value, width, initial_indent=f"  {label:9}", subsequent_indent=" " * 11, break_on_hyphens=False,
                             break_long_words=False) if value else f"  {label}".rstrip()

    n = [f"Thor NPU Kit {version}: notices", "",
         textwrap.fill(f"This app is made of the {len(parts)} parts below. Each one names the files of the APK it is in, its licence, who holds "
                       "its copyright, where its source is and what was changed. The licence texts are beside this file, in the APK's "
                       "assets/licenses folder, and on the app's Licences screen (Settings, About).", 78), "",
         textwrap.fill("Source. " + f(inv.kit["source"]), 78, break_on_hyphens=False, break_long_words=False)]
    if inv.kit.get("permission"):
        n += ["", textwrap.fill(f(inv.kit["permission"]), 78, break_on_hyphens=False)]
    if inv.kit.get("note"):
        n += ["", textwrap.fill("Built with. " + f(inv.kit["note"]), 78, break_on_hyphens=False)]
    for k, p in enumerate(parts, 1):
        texts = p["texts"].split()
        licence = f(p["licence"]) + (" (" + ", ".join(texts) + ")" if texts else "")
        n += ["", "-" * 78, f"{k}. {p['name']}", ""]
        n += [wrap("Files:", ", ".join(p["files"].split())), wrap("Licence:", licence), wrap("Holder:", f(p["holder"])),
              wrap("Source:", f(p["source"])), wrap("Changes:", f(p["changes"]))]
        if p.get("note"):
            n.append(wrap("Note:", f(p["note"])))
    notice = "\n".join(n) + "\n"
    return index.encode("utf-8"), notice.encode("utf-8")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def text_bytes(inv, name, qairt=None):
    """A licence text as the build takes it: from this repository or from the QAIRT SDK folder, checked against its pin."""
    t = inv.texts[name]
    src = t["from"]
    if src.startswith("qairt:"):
        if qairt is None:
            raise ValueError(f"{name} comes from the QAIRT SDK: no --qairt folder given")
        b = (Path(qairt) / src[len("qairt:"):]).read_bytes()
    else:
        b = (R / src).read_bytes()
    if sha(b) != t["sha256"]:
        raise ValueError(f"{name}: {src} is not the text the index pins (sha256 {sha(b)[:16]}..., not {t['sha256'][:16]}...)")
    return b


def build(folder, version, commit, qairt=None, inv=None):
    inv = inv or Inventory.read()
    qnn = qairt is not None
    index, notice = render(inv, version, commit, qnn)
    out = Path(folder) / "licenses"
    out.mkdir(parents=True, exist_ok=False)
    (out / "index").write_bytes(index)
    (out / "NOTICE.txt").write_bytes(notice)
    for t in inv.texts_for(qnn):
        (out / t).write_bytes(text_bytes(inv, t, qairt))
    parts = inv.parts_for(qnn)
    print(f"licences: {len(parts)} parts, {len(inv.texts_for(qnn))} texts, NOTICE.txt sha256 {sha(notice)[:16]}")
    undeclared = [p["name"] for p in parts if p["licence"] == UNDECLARED]
    if undeclared:
        print("licences: no licence declared yet for: " + "; ".join(undeclared))


def pattern(p):
    out, i = "", 0
    while i < len(p):
        if p.startswith("**", i):
            out, i = out + ".*", i + 2
        elif p[i] == "*":
            out, i = out + "[^/]*", i + 1
        else:
            out, i = out + re.escape(p[i]), i + 1
    return re.compile(out + r"\Z")


def header(index_bytes):
    """The kit block of an APK's own copy of the index: its version, commit and qnn."""
    blocks = parse(index_bytes.decode("utf-8"))
    return blocks[0] if blocks and "kit" in blocks[0] else {}


def check_entries(inv, entries, qnn):
    """Problems with an APK's file names alone: files in no part, and parts' files missing or out of place."""
    problems = []
    files = [e for e in entries if not e.startswith("META-INF/") and not e.startswith(FOLDER)]
    parts = inv.parts_for(qnn)
    rules = [(p, pattern(g)) for p in parts for g in p["files"].split()]
    for e in files:
        if not any(r.match(e) for _, r in rules):
            problems.append(f"{e}: in no part of app/licenses/index")
    for p, r in rules:
        if not any(r.match(e) for e in files):
            problems.append(f"{p['name']}: {r.pattern[:-2]} matches no file of the APK")
    for p in inv.parts:
        if p not in parts:
            for g in p["files"].split():
                if any(pattern(g).match(e) for e in files):
                    problems.append(f"{p['name']}: {g} is in a build without QNN")
    return problems


def check(apk, expect_qnn=None, inv=None):
    """Every problem of a built APK, as lines (none: it passes)."""
    inv = inv or Inventory.read()
    with zipfile.ZipFile(apk) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        # (orig_filename: the name as the APK stores it; on Windows, zipfile turns a backslash in filename into a slash)
        slashed = [i.orig_filename for i in infos if "\\" in i.orig_filename]
        entries = [i.orig_filename for i in infos]
        licences = {i.orig_filename[len(FOLDER):]: z.read(i) for i in infos if i.orig_filename.startswith(FOLDER)}
    if slashed:
        return [f"{n!r}: a backslash in the name (Android's asset manager would not find it)" for n in slashed]
    if "index" not in licences:
        return [f"{FOLDER}index is missing"]
    try:
        kit = header(licences["index"])
    except ValueError as e:
        return [f"{FOLDER}index: {e}"]
    if kit.get("qnn") not in ("yes", "no") or not kit.get("version") or not kit.get("commit"):
        return [f"{FOLDER}index names no version, commit and qnn"]
    qnn = kit["qnn"] == "yes"
    problems = []
    if expect_qnn is not None and expect_qnn != qnn:
        problems.append(f"the APK's index says qnn: {kit['qnn']}, this build is {'with' if expect_qnn else 'without'} QNN")
    index, notice = render(inv, kit["version"], kit["commit"], qnn)
    if licences["index"] != index:
        problems.append(f"{FOLDER}index is not what app/licenses/index gives for {kit['version']}")
    if licences.get("NOTICE.txt") != notice:
        problems.append(f"{FOLDER}NOTICE.txt is " + ("missing" if "NOTICE.txt" not in licences else "not what app/licenses/index gives"))
    problems += check_entries(inv, entries, qnn)
    needed = inv.texts_for(qnn)
    for t in needed:
        if t not in licences:
            problems.append(f"{FOLDER}{t} is missing")
        elif sha(licences[t]) != inv.texts[t]["sha256"]:
            problems.append(f"{FOLDER}{t} is not the text the index pins")
    for name in sorted(set(licences) - set(needed) - set(OWN)):
        problems.append(f"{FOLDER}{name}: no part names it")
    return problems


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("folder")
    b.add_argument("--version", required=True)
    b.add_argument("--commit", required=True)
    b.add_argument("--qairt")
    c = sub.add_parser("check")
    c.add_argument("apk")
    c.add_argument("--qnn", choices=("yes", "no"))
    a = ap.parse_args(argv)
    if a.cmd == "build":
        build(a.folder, a.version, a.commit, a.qairt)
        return 0
    problems = check(a.apk, None if a.qnn is None else a.qnn == "yes")
    for p in problems:
        print("licences: " + p)
    if problems:
        print(f"licences: {Path(a.apk).name} FAILED, {len(problems)} problems")
        return 1
    print(f"licences: {Path(a.apk).name} passes: every file is in a part, every part's file and licence text is there")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
