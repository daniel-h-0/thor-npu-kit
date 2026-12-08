# SPDX-License-Identifier: GPL-3.0-or-later
"""net_pack.py (tools/nets), offline: a network's .net file from its plan and two calibrations, in the layout
the shipped artcnn-c4f16.net and fsrcnnx-16-0-4-1.net have (header comments, id, plan, q540 with every number, q720 with its own
encodings and biases), and the cases it refuses."""
import sys
import tempfile
import unittest
from pathlib import Path

NU = Path(__file__).resolve().parents[1] / "tools" / "nets"
sys.path.insert(0, str(NU))
import net_pack  # noqa: E402

PLAN = "conv c1 in8 3 1 4\nconv c2 c1 1 1 4\nadd a3 c2 c1\nout a3\n"
EXACT = "0.00392156862745098 0"


def quant(c1="0.01 0", bias="b c1 1 2 3 4", v2="v c2 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1", answer=EXACT):
    return "\n".join([
        "# a comment line, dropped",
        "act in8 " + EXACT, "act c1 " + c1, "act c2 0.02 -5", "act a3 " + answer,
        "w c1 0.1 0.1 0.1 0.1", "v c1 " + " ".join(["1"] * 144), bias,
        "w c2 0.2 0.2 0.2 0.2", v2, "b c2 0 0 0 0", ""])


class NetPackTest(unittest.TestCase):
    def pack(self, q5, q7, header=("A network, line one.", "", "Line three."), clipped=()):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "plan.txt").write_text(PLAN, encoding="utf-8")
            (p / "q5.txt").write_text(q5, encoding="utf-8")
            (p / "q7.txt").write_text(q7, encoding="utf-8")
            return net_pack.pack("tiny-net", p / "plan.txt", p / "q5.txt", p / "q7.txt", list(header), clipped)

    def test_the_layout(self):
        text = self.pack(quant(), quant(c1="0.013 0", bias="b c1 5 6 7 8"))
        lines = text.splitlines()
        self.assertEqual(lines[:4], ["# A network, line one.", "#", "# Line three.", "id tiny-net"])
        self.assertEqual(lines[4:8], PLAN.splitlines())
        q540, q720 = lines.index("ranges q540 0"), lines.index("ranges q720 601")
        self.assertEqual(q540, 8)
        first, second = lines[q540 + 1:q720], lines[q720 + 1:]
        self.assertEqual(first[:4], ["act in8 " + EXACT, "act c1 0.01 0", "act c2 0.02 -5", "act a3 " + EXACT])
        self.assertEqual([l.split()[0] for l in first[4:]], ["w", "v", "b", "w", "v", "b"])
        self.assertEqual(second, ["act in8 " + EXACT, "act c1 0.013 0", "act c2 0.02 -5", "act a3 " + EXACT,
                                  "b c1 5 6 7 8", "b c2 0 0 0 0"])     # the second set: its encodings and biases only
        self.assertTrue(text.endswith("\n") and "\r" not in text)

    def test_the_two_sets_must_be_one_8_bit_network(self):
        with self.assertRaises(SystemExit):
            self.pack(quant(), quant(v2="v c2 2 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"))

    def test_the_answer_and_every_hardtanh_must_be_exactly_0_to_1(self):
        with self.assertRaises(SystemExit):
            self.pack(quant(), quant(answer="0.004 0"))
        with self.assertRaises(SystemExit):
            self.pack(quant(), quant(), clipped=("c1",))          # c1 is encoded 0.01: not a clip's 0..1
        self.pack(quant(c1=EXACT), quant(c1=EXACT), clipped=("c1",))

    def test_a_header_line_may_not_break(self):
        with self.assertRaises(SystemExit):
            self.pack(quant(), quant(), header=("one\ntwo",))

    def test_unpack_gives_each_set_back(self):
        text = self.pack(quant(), quant(c1="0.013 0", bias="b c1 5 6 7 8"))
        plan, q540 = net_pack.unpack(text, "q540")
        self.assertEqual(plan, PLAN)
        body = [l for l in quant().splitlines() if l and not l.startswith("#")]
        self.assertEqual(sorted(q540.splitlines()), sorted(body))
        _, q720 = net_pack.unpack(text, "q720")
        self.assertIn("act c1 0.013 0", q720.splitlines())
        self.assertIn("b c1 5 6 7 8", q720.splitlines())
        self.assertIn("v c2 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1", q720.splitlines())   # (weights are shared by both sets)
        with self.assertRaises(SystemExit):
            net_pack.unpack(text, "q1080")


if __name__ == "__main__":
    unittest.main()
