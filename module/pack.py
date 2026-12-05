"""dist/thor-npu-on.sh (the switch-on script with the kernel module inside it, so that a person picks one file) and dist/thor-npu-check.sh, both
packed so that Thor settings' "Run script as Root" runs them as one script (tools/menu_safe.py).   python module/pack.py"""
import base64
import hashlib
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
from menu_safe import wrap  # noqa: E402

ko = (R / "module/out/thor_npu.ko").read_bytes()
text = (R / "scripts/thor-npu-on.in.sh").read_text(encoding="utf-8")
assert text.count("@SHA@") == 1 and "\r" not in text
b = base64.b64encode(ko).decode()
on = wrap("thor-npu-on", text.replace("@SHA@", hashlib.sha256(ko).hexdigest()), "".join(f"#KO {b[i:i + 100]}\n" for i in range(0, len(b), 100)))
check = wrap("thor-npu-check", (R / "scripts/thor-npu-check.sh").read_text(encoding="utf-8"))
(R / "dist").mkdir(exist_ok=True)
for name, t in (("thor-npu-on.sh", on), ("thor-npu-check.sh", check)):
    (R / "dist" / name).write_text(t, encoding="utf-8", newline="\n")
    print(hashlib.sha256((R / "dist" / name).read_bytes()).hexdigest(), name, len(t), "bytes")
