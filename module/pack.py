"""dist/thor-npu-on.sh: the switch-on script with the kernel module inside it, so that a person picks one file.   python module/pack.py"""
import base64
import hashlib
from pathlib import Path

R = Path(__file__).resolve().parents[1]
ko = (R / "module/out/thor_npu.ko").read_bytes()
text = (R / "scripts/thor-npu-on.in.sh").read_text(encoding="utf-8")
assert text.count("@SHA@") == 1 and "\r" not in text
b = base64.b64encode(ko).decode()
text = text.replace("@SHA@", hashlib.sha256(ko).hexdigest()) + "".join(f"#KO {b[i:i + 100]}\n" for i in range(0, len(b), 100))
(R / "dist").mkdir(exist_ok=True)
for name, t in (("thor-npu-on.sh", text), ("thor-npu-check.sh", (R / "scripts/thor-npu-check.sh").read_text(encoding="utf-8"))):
    (R / "dist" / name).write_text(t, encoding="utf-8", newline="\n")
    print(hashlib.sha256((R / "dist" / name).read_bytes()).hexdigest(), name, len(t), "bytes")
