"""Packs a script so that AYN's "Run script as Root" runs it as one script.

That menu (Thor settings, OdinSettings 2.0 of 2026-02-05: RunScriptActivity) does not run the picked file: it reads it into a list of lines and sends
each line to AYN's root service on its own, one after the other (the service runs each through `sh -c` from `/`, with `$0` "sh", and waits for
it). No line sees what another one defined, and `$0` is never the file. So in a packed file every line is a comment except one, and that one is
short: the service runs only short commands whole (see LIMIT). It finds the file by its marker, the first 12 hex digits of the script's sha256,
and runs the script's lines (the ones starting with "#: ") as one script, apart from itself, with the file's path as `$0` and "run" as `$1`. The
script's first line checks that the script is whole and stops otherwise. Started as a whole file (`sh file`), the same line does the same thing.
"""
import hashlib
import re

PREFIX = "#: "
# The longest launcher allowed. The root service ran a 212-character command whole and did nothing with one of 262 (2026-12-05); a 4,000-character
# one crashed it, and its restart was followed by a recursive chmod of /data/adb. Never send it anything long to find the limit closer
LIMIT = 190
NOTE = (
    "#\n"
    "# How this file runs: Thor settings' \"Run script as Root\" sends a file to AYN's root service one line at a time, each line on its own. So every\n"
    "# line of this file is a comment except the next one. That line finds this file in the Download folder and runs the lines starting with \"#: \"\n"
    "# as one script. Those lines are the script; they are only marked so that the menu does not run them one by one.\n"
)
VERIFY = "[ \"$(sed -n 's/^#: //p' \"$0\" | sha256sum | cut -c1-12)\" = \"$(sed -n 's/^#@ //p' \"$0\")\" ] || exit 1   # whole, or nothing"


def launcher(sha: str) -> str:
    """The one line that runs: the first file (itself when started whole, else a .sh in Download) whose marker names this build. It prints nothing
    (the root service may close its output at once) and runs the script apart from itself."""
    assert re.fullmatch(r"[0-9a-f]{12}", sha)
    line = (
        f"for f in \"$0\" /data/media/0/Download/*.sh;do grep -sqx '#@ {sha}' \"$f\"&&"
        "{ setsid sh -c \"$(sed -n 's/^#: //p' \"$f\")\" \"$f\" run </dev/null >/dev/null 2>&1& break;};done"
    )
    assert len(line) <= LIMIT, len(line)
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
    return hashlib.sha256(body.encode()).hexdigest()[:12]


def wrap(name: str, source: str, payload: str = "") -> str:
    """The packed file: the source's leading comments, a note, the launcher, the marker, the script as "#: " lines (with the check that it is whole
    as its first line), then the payload (comment lines)."""
    assert re.fullmatch(r"thor-npu-[a-z]+", name)
    head, script = split(source)
    body = VERIFY + "\n" + script
    sha = body_sha(body)
    assert all(l == "" or l.startswith("#") for l in payload.split("\n"))
    assert not any(l.startswith((PREFIX, "#@")) for l in payload.split("\n"))
    out = (
        "\n".join(head) + "\n" + NOTE + launcher(sha) + "\n" + f"#@ {sha}\n"
        + "".join(PREFIX + l + "\n" for l in body.rstrip("\n").split("\n")) + payload
    )
    # The menu sends every line, comments too, and the root service overran or crashed on long ones: keep each within what it took whole
    long = [l[:60] for l in out.split("\n") if len(l) > LIMIT]
    assert not long, f"lines longer than {LIMIT}: {long[:3]}"
    return out


def unwrap(packed: str) -> str:
    """What the launcher runs: the "#: " lines without their mark (as `sed -n 's/^#: //p'` gives it)."""
    return "".join(l[len(PREFIX):] + "\n" for l in packed.split("\n") if l.startswith(PREFIX))
