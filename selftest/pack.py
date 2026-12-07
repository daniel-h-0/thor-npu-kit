"""dist/thor-npu-test.sh: the self-test as one file to pick, packed so that Thor settings' "Run script as Root" runs it as one script
(tools/menu_safe.py).   python selftest/pack.py <libthorflow_skel.so of the engine's release>"""
import base64
import gzip
import hashlib
import io
import sys
import tarfile
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
from menu_safe import source, wrap  # noqa: E402

files = {"thor-npu-test": (R / "selftest/out/thor-npu-test").read_bytes(), "libthorflow_skel.so": Path(sys.argv[1]).read_bytes()}
text = source("thor-npu-test")   # (with the shared identity check)
assert text.count("@SHA@") == 1 and "\r" not in text
tar = io.BytesIO()
with tarfile.open(fileobj=tar, mode="w", format=tarfile.USTAR_FORMAT) as t:
    for name, data in files.items():
        info = tarfile.TarInfo(name)
        info.size, info.mode = len(data), 0o755
        t.addfile(info, io.BytesIO(data))
archive = gzip.compress(tar.getvalue(), 9, mtime=0)
b = base64.b64encode(archive).decode()
text = wrap("thor-npu-test", text.replace("@SHA@", hashlib.sha256(archive).hexdigest()),
            "".join(f"#BIN {b[i:i + 180]}\n" for i in range(0, len(b), 180)))  # short lines: the menu sends each to the root service
(R / "dist").mkdir(exist_ok=True)
out = R / "dist/thor-npu-test.sh"
out.write_text(text, encoding="utf-8", newline="\n")
print(hashlib.sha256(out.read_bytes()).hexdigest(), out.name, len(text), "bytes; the engine's library", hashlib.sha256(files["libthorflow_skel.so"]).hexdigest()[:16])
