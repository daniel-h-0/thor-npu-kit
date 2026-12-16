# SPDX-License-Identifier: GPL-3.0-or-later
"""Packs a script so that AYN's "Run script as Root" runs it as one script.

That menu (Thor settings, OdinSettings 2.0 of 2026-02-05: RunScriptActivity) does not run the picked file: it reads it into a list of lines and sends
each line to AYN's root service on its own, one after the other (the service runs each through `sh -c` from `/`, with `$0` "sh", and waits for
it). No line sees what another one defined, and no line is told where the file is. So in a packed file every line is a comment except one, and
that one is short: the service runs only short commands whole (see LIMIT). It reads the script's lines (the ones starting with "#: ") out of each
.sh file in the Download folder, and runs them as one script, apart from itself, with the file's path as `$0`, only if their sha256 begins with the
24 hex digits the line itself carries. This binds the body to the launcher. Each body verifies its own payload. Verify the downloaded file separately. Started as a whole file (`sh file`) from the Download folder, the same line does the same.
"""
import hashlib
import re
from pathlib import Path

PREFIX = "#: "
FOLDER = "/data/media/0/Download"   # the Download folder of the Thor's first user, as root sees it
# The longest line allowed. The root service ran a 212-character command whole and did nothing with one of 262 (2026-12-05); a 4,000-character
# one crashed it. Never send it anything long to find the limit closer
LIMIT = 190
HEX = 24   # 96 bits of the script's sha256: no other script can be made to match them
NOTE = (
    "#\n"
    "# How this file runs: Thor settings' \"Run script as Root\" sends a file to AYN's root service one line at a time, each line on its own. So every\n"
    "# line of this file is a comment except the next one. That line finds this file in the Download folder and runs the lines starting with \"#: \"\n"
    "# as one script, if they are exactly the ones it was made with. Those lines are the script; they are only marked so that the menu does not run\n"
    "# them one by one.\n"
)


def source(name: str) -> str:
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    text = (scripts / (name + ".in.sh")).read_text(encoding="utf-8")
    # every script: the one identity check (AYN's maker and model) before it writes, loads or starts anything
    if text.count("@IDENTITY@") != 1:
        raise ValueError("missing shared identity")
    text = text.replace("@IDENTITY@", (scripts / "identity.sh").read_text(encoding="utf-8").rstrip("\n"))
    # every script: its report made by fresh() alone, after the identity check
    if text.count("@FRESH@") != 1 or text.index("@FRESH@") < text.index("is_thor \"$(prop"):
        raise ValueError("missing shared report maker, or before the identity check")
    text = text.replace("@FRESH@", (scripts / "fresh.sh").read_text(encoding="utf-8").rstrip("\n"))
    if name in ("thor-npu-check", "thor-npu-on"):
        if text.count("@PREFLIGHT@") != 1:
            raise ValueError("missing shared preflight")
        text = text.replace("@PREFLIGHT@", (scripts / "preflight.sh").read_text(encoding="utf-8"))
    if name == "thor-npu-on":
        if text.count("@LOADER@") != 1:
            raise ValueError("missing loader check")
        text = text.replace("@LOADER@", (scripts / "loader.sh").read_text(encoding="utf-8").rstrip("\n"))
    return text


def launcher(sha: str, folder: str = FOLDER) -> str:
    """The one line that runs: the first .sh file in the folder whose "#: " lines, as a whole, have a sha256 that begins with `sha`. It hashes the
    very text it then runs (read once, so nothing can be swapped in between), prints nothing (the root service may close its output at once) and
    runs the script apart from itself, its input and output on /dev/null."""
    assert re.fullmatch(f"[0-9a-f]{{{HEX}}}", sha)
    line = (
        f"for f in {folder}/*.sh;do b=$(sed -n 's/^#: //p' \"$f\");printf %s \"$b\"|sha256sum|grep -q ^{sha}&&"
        "{ setsid sh -c \"$b\" \"$f\" <>/dev/null >&0 2>&0& break;};done"
    )
    assert folder != FOLDER or len(line) <= LIMIT, len(line)
    return line


def split(source: str) -> tuple[list[str], str]:
    """The leading comment block (shown as it is) and the script after it."""
    assert "\r" not in source
    lines = source.rstrip("\n").split("\n")
    n = 0
    while n < len(lines) and lines[n].startswith("#"):
        n += 1
    return lines[:n], "\n".join(lines[n:]).strip("\n") + "\n"


def body_sha(body: str) -> str:
    """The sha256 the launcher computes: of the "#: " lines as `$(sed ...)` gives them (without the newlines at the end), as `printf %s` prints them."""
    return hashlib.sha256(body.rstrip("\n").encode()).hexdigest()


def wrap(name: str, source: str, payload: str = "", folder: str = FOLDER) -> str:
    """The packed file: the source's leading comments, a note, the launcher, the script's whole sha256 (for people; nothing reads it), the script as
    "#: " lines, then the payload (comment lines)."""
    assert re.fullmatch(r"thor-npu-[a-z]+", name)
    head, body = split(source)
    sha = body_sha(body)
    assert all(l == "" or l.startswith("#") for l in payload.split("\n"))
    assert not any(l.startswith((PREFIX, "#@")) for l in payload.split("\n"))
    out = (
        "\n".join(head) + "\n" + NOTE + launcher(sha[:HEX], folder) + "\n" + f"#@ sha256 of the lines below that start with \"#: \": {sha}\n"
        + "".join(PREFIX + l + "\n" for l in body.rstrip("\n").split("\n")) + payload
    )
    # The menu sends every line, comments too, and the root service overran or crashed on long ones: keep each within what it took whole
    long = [l[:60] for l in out.split("\n") if len(l.encode()) > LIMIT and not (folder != FOLDER and l.startswith("for f in "))]
    if long:
        raise ValueError(f"lines longer than {LIMIT}: {long[:3]}")
    return out


def unwrap(packed: str) -> str:
    """What the launcher runs: the "#: " lines without their mark (as `sed -n 's/^#: //p'` gives it)."""
    return "".join(l[len(PREFIX):] + "\n" for l in packed.split("\n") if l.startswith(PREFIX))
