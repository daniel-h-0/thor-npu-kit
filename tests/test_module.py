# SPDX-License-Identifier: GPL-3.0-or-later
"""The built modules against what the Android 13 5.15 kernel's loader asks of one: everything that can be checked without a kernel. Run after module/build.ps1.

    python -m unittest discover -s tests
"""
import struct
import unittest
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "module" / "out"
# relocations arch/arm64/kernel/module.c resolves that clang uses here: ABS64, ADR_PREL_PG_HI21, ADD_ABS_LO12_NC, LDST8/64_ABS_LO12_NC, JUMP26, CALL26
RELOCATIONS = {257, 275, 277, 278, 286, 282, 283}


class Elf:
    def __init__(self, path):
        self.b = b = path.read_bytes()
        shoff = struct.unpack_from("<Q", b, 0x28)[0]
        n, stri = struct.unpack_from("<HH", b, 0x3C)
        raw = [struct.unpack_from("<IIQQQQIIQQ", b, shoff + 64 * i) for i in range(n)]
        name = lambda off, tab: b[raw[tab][4] + off: b.index(b"\0", raw[tab][4] + off)].decode()
        self.sections = [dict(name=name(s[0], stri), type=s[1], flags=s[2], off=s[4], size=s[5], link=s[6], info=s[7], align=s[8]) for s in raw]
        self.by = {s["name"]: s for s in self.sections}
        t = self.by[".symtab"]
        self.symbols = []
        for o in range(t["off"], t["off"] + t["size"], 24):
            nm, info, _, shndx, value, size = struct.unpack_from("<IBBHQQ", b, o)
            self.symbols.append(dict(name=name(nm, t["link"]), bind=info >> 4, type=info & 15, section=shndx, value=value, size=size))

    def data(self, name):
        s = self.by[name]
        return self.b[s["off"]: s["off"] + s["size"]]


class Module(unittest.TestCase):
    def setUp(self):
        self.mods = {n: Elf(OUT / f"{n}.ko") for n in ("thor_npu", "thor_npu_check") if (OUT / f"{n}.ko").exists()}
        if len(self.mods) != 2:
            self.skipTest("build the modules first (module/build.ps1)")

    def test_struct_module_is_the_size_and_shape_this_kernel_has(self):
        for name, e in self.mods.items():
            m = e.data(".gnu.linkonce.this_module")
            self.assertEqual(len(m), 960)
            self.assertEqual(m[24:80].rstrip(b"\0"), name.encode())
            rel = e.by[".rela.gnu.linkonce.this_module"]
            entries = [struct.unpack_from("<QQq", e.b, o) for o in range(rel["off"], rel["off"] + rel["size"], 24)]
            self.assertEqual(len(entries), 1)   # the init function alone: without an exit function the module stays until a restart
            off, info, add = entries[0]
            self.assertEqual((off, info & 0xFFFFFFFF, add, e.symbols[info >> 32]["name"]), (0x178, 257, 0, "init_module"))

    def test_every_kernel_function_it_uses_has_a_checksum_and_no_other(self):
        for e in self.mods.values():
            wanted = {s["name"] for s in e.symbols if s["section"] == 0 and s["name"]}
            v = e.data("__versions")
            have = [v[o + 8: o + 64].split(b"\0")[0].decode() for o in range(0, len(v), 64)]
            self.assertEqual(len(v) % 64, 0)
            self.assertEqual(set(have), wanted | {"module_layout"})
            self.assertEqual(len(have), len(set(have)))

    def test_the_loaders_sections_and_the_control_flow_check(self):
        for e in self.mods.values():
            for n in (".plt", ".init.plt", ".text.ftrace_trampoline"):
                self.assertTrue(e.by[n]["flags"] & 2, n)
            check = next(s for s in e.symbols if s["name"] == "__cfi_check")
            self.assertEqual((check["bind"], check["value"]), (1, 0))
            self.assertEqual(e.sections[check["section"]]["align"], 4096)

    def test_only_relocations_the_kernel_resolves(self):
        for e in self.mods.values():
            for s in e.sections:
                if s["type"] == 4:
                    for o in range(s["off"], s["off"] + s["size"], 24):
                        self.assertIn(struct.unpack_from("<QQq", e.b, o)[1] & 0xFFFFFFFF, RELOCATIONS, s["name"])

    def test_the_version_line_ends_as_this_kernels(self):
        for e in self.mods.values():
            info = dict(x.split(b"=", 1) for x in e.data(".modinfo").split(b"\0") if b"=" in x)
            self.assertEqual(info[b"vermagic"].split(b" ", 1)[1], b"SMP preempt mod_unload modversions aarch64")
            self.assertEqual(info[b"license"], b"GPL v2")

    def test_the_check_script_compares_the_checksums_the_module_carries(self):
        import re
        v = self.mods["thor_npu"].data("__versions")
        carried = {v[o + 8: o + 64].split(b"\0")[0].decode(): struct.unpack_from("<Q", v, o)[0] for o in range(0, len(v), 64)}
        text = (Path(__file__).resolve().parents[1] / "scripts" / "preflight.sh").read_text(encoding="utf-8")
        line = next(l for l in text.splitlines() if "for e in module_layout:" in l)
        compared = {n: int(c, 16) for n, c in re.findall(r"(\w+):([0-9a-f]{8})", line)}
        self.assertEqual(compared, carried)

    def test_the_check_module_cannot_change_anything(self):
        names = {s["name"] for s in self.mods["thor_npu_check"].symbols}
        self.assertNotIn("of_platform_device_create", names)
        self.assertIn("of_platform_device_create", {s["name"] for s in self.mods["thor_npu"].symbols})


if __name__ == "__main__":
    unittest.main()
