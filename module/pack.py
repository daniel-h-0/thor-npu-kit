"""Build both menu files, or just the standalone volunteer check with --check-only."""
import argparse
import base64
import hashlib
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
from menu_safe import wrap, source  # noqa: E402


def build(step):
    name = "thor-npu-" + step
    text = source(name)
    payload = ""
    if step == "on":
        ko = (R / "module/out/thor_npu.ko").read_bytes()
        if not ko or text.count("@SHA@") != 1:
            raise ValueError("missing module or checksum placeholder")
        b = base64.b64encode(ko).decode()
        text = text.replace("@SHA@", hashlib.sha256(ko).hexdigest())
        payload = "".join(f"#KO {b[i:i + 100]}\n" for i in range(0, len(b), 100))
    data = wrap(name, text, payload).encode()
    out = R / "dist" / (name + ".sh")
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(data)
    print(hashlib.sha256(data).hexdigest(), out.name, len(data), "bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    build("check")
    if not args.check_only:
        build("on")
