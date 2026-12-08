# SPDX-License-Identifier: GPL-3.0-or-later
"""The modules in an emulator, in a Thor's own kernel (Linux, or WSL on Windows):   python3 tests/emulator/run.py <Image>

Needs qemu-system-aarch64, dtc and aarch64-linux-gnu-gcc. <Image> is the kernel out of the Thor's boot partition (extract: the kernel starts at byte 4096 of the image,
its length is the number at byte 8). It is not in this repository. The emulated machine is QEMU's "virt" with one more device-tree entry, as the Thor's bootloader
leaves it. Qualcomm's driver is not there: whether it accepts the device is what only a Thor can tell."""
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "module" / "out"
CPUS = {"a76 (no pointer signing)": "cortex-a76", "max (pointer signing, branch protection, memory tags)": "max,pauth-impdef=on"}
NODE = """
	soc {{
		compatible = "simple-bus"; #address-cells = <1>; #size-cells = <1>; ranges;
		remoteproc-cdsp@32300000 {{ compatible = "{compatible}"; reg = <0x32300000 0x1400000>; {status} }};
	}};
"""
PAS = "qcom,kalama-cdsp-pas"
ECANCELED, EEXIST, EINVAL, ENOENT, EBUSY = 125, 17, 22, 2, 16
# name: (device tree entry, what must come out)
CASES = {
    "a stock Thor: switched off": (NODE.format(compatible=PAS, status='status = "no";'),
                                   dict(status_before="no", devices_before=0, check=ECANCELED, status_after_check="no", devices_after_check=0, on=0, status_after_on="ok", devices_after_on=1,
                                        again=EEXIST, unload=EBUSY)),
    "already on": (NODE.format(compatible=PAS, status='status = "ok";'), dict(check=EEXIST, on=EEXIST, status_after_on="ok", devices_after_on=1)),
    "no status at all": (NODE.format(compatible=PAS, status=""), dict(check=EEXIST, on=EEXIST, devices_after_on=1)),
    "another status": (NODE.format(compatible=PAS, status='status = "disabled";'), dict(check=EINVAL, on=EINVAL, status_after_on="disabled", devices_after_on=0)),
    "another chip": (NODE.format(compatible="qcom,sm8650-cdsp-pas", status='status = "no";'), dict(check=EINVAL, on=EINVAL, status_after_on="no", devices_after_on=0)),
    "no such entry": ("", dict(check=ENOENT, on=ENOENT, devices_after_on=0)),
}


def sh(*a, **k):
    return subprocess.run([str(x) for x in a], check=True, capture_output=True, **k).stdout


def cpio(files):
    """a newc archive: {name: (mode, bytes or (major, minor))}"""
    out = b""
    for i, (name, (mode, data)) in enumerate([*files.items(), ("TRAILER!!!", (0, b""))], 1):
        dev, body = (data, b"") if isinstance(data, tuple) else ((0, 0), data)
        n = name.encode() + b"\0"
        head = b"070701" + b"".join(b"%08X" % v for v in (i, mode, 0, 0, 1, 0, len(body), 0, 0, dev[0], dev[1], len(n), 0)) + n
        out += head + b"\0" * (-len(head) % 4) + body + b"\0" * (-len(body) % 4)
    return out


def main():
    image, only = Path(sys.argv[1]).resolve(), sys.argv[2:]
    failed = 0
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        sh("aarch64-linux-gnu-gcc", "-static", "-O1", "-Wall", "-o", t / "init", HERE / "init.c")
        d, x = stat.S_IFDIR | 0o755, stat.S_IFREG | 0o755
        files = {"dev": (d, b""), "proc": (d, b""), "sys": (d, b""), "dev/console": (stat.S_IFCHR | 0o600, (5, 1)), "init": (x, (t / "init").read_bytes())}
        files |= {f"{m}.ko": (x, (OUT / f"{m}.ko").read_bytes()) for m in ("thor_npu", "thor_npu_check")}
        (t / "initrd").write_bytes(cpio(files))
        for title, cpu in CPUS.items():
            machine = ["-machine", "virt,gic-version=3", "-cpu", cpu, "-smp", "2", "-m", "2048", "-nic", "none"]
            sh("qemu-system-aarch64", *machine[:1], machine[1] + f",dumpdtb={t / 'virt.dtb'}", *machine[2:], "-nographic")
            dts = sh("dtc", "-q", "-I", "dtb", "-O", "dts", t / "virt.dtb", text=True)
            for case, (node, want) in CASES.items():
                if only and not any(o in case for o in only):
                    continue
                (t / "case.dts").write_text(dts[: dts.rindex("};")] + node + "};\n")
                sh("dtc", "-q", "-I", "dts", "-O", "dtb", "-o", t / "case.dtb", t / "case.dts")
                cmd = ["qemu-system-aarch64", *machine, "-kernel", image, "-initrd", t / "initrd", "-dtb", t / "case.dtb", "-nographic", "-no-reboot",
                       "-append", "console=ttyAMA0 earlycon=pl011,0x9000000 loglevel=8 panic=-1 rdinit=/init"]
                try:
                    log = subprocess.run([str(c) for c in cmd], capture_output=True, timeout=180).stdout.decode(errors="replace")
                except subprocess.TimeoutExpired as e:
                    log = (e.stdout or b"").decode(errors="replace") + "\n(stopped after 180 s)"
                log = log.replace("\r", "")
                (HERE / "out").mkdir(exist_ok=True)
                (HERE / "out" / re.sub(r"\W+", "-", f"{cpu}-{case}.log")).write_text(log)
                got = dict(re.findall(r"RESULT (\w+) (\S+)", log))
                bad = {k: (got.get(k), str(v)) for k, v in want.items() if got.get(k) != str(v)}
                trouble = re.findall(r"^.*(?:Kernel panic|Unable to handle|CFI failure|WARNING:|BUG:|Call trace).*$", log, re.M)
                ok = not bad and not trouble and "FINISHED" in log
                failed += not ok
                print(f"{'ok  ' if ok else 'FAIL'} {title.split(' ')[0]:4} {case}", "" if ok else f"\n       got / wanted: {bad}\n       {trouble[:4]}\n       last: {log.strip().splitlines()[-3:]}", flush=True)
                for line in re.findall(r"thor_npu: .*", log):
                    print("        ", line)
    print("all as wanted" if not failed else f"{failed} not as wanted")
    return bool(failed)


sys.exit(main())
