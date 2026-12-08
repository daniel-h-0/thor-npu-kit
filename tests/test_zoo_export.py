# SPDX-License-Identifier: GPL-3.0-or-later
"""The lab's Hardtanh(0, 1) activation and zoo_export.py (tools/nets), offline: a checkpoint read without torch
and without running its pickle, AIMET's weight grid (and cnn_npu.py write --grid keeping it in 8 bits), and the RGB-to-brightness fold
against the RGB network on a grey picture, QuickSRNet Large's anchor included."""
import io
import os
import pickle
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

try:
    import numpy as np
    import PIL  # noqa: F401
except ImportError:
    if os.environ.get("KIT_REQUIRE_NUMPY"):
        raise
    raise unittest.SkipTest("tools/nets needs numpy and Pillow")

NU = Path(__file__).resolve().parents[1] / "tools" / "nets"
sys.path.insert(0, str(NU))
import cnn_export as cx  # noqa: E402
import cnn_npu  # noqa: E402
import cnn_plan  # noqa: E402
import zoo_export as zx  # noqa: E402


def tensor_pickle(key, size, stride):
    """Protocol-0 text with one BINPERSID: {'state_dict': OrderedDict(w=tensor)}, as torch.save lays a tensor out."""
    ints = lambda v: "(" + "".join(f"I{x}\n" for x in v) + "t"
    persid = f"(Vstorage\nctorch\nFloatStorage\nV{key}\nVcpu\nI4\ntQ"
    t = f"ctorch._utils\n_rebuild_tensor_v2\n({persid}I0\n{ints(size)}{ints(stride)}I00\nccollections\nOrderedDict\n(tRtR"
    return f"(dp0\nVstate_dict\nccollections\nOrderedDict\n(tRVw\n{t}ss.".encode("ascii")


def checkpoint(path, pkl, data):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("archive/data.pkl", pkl)
        z.writestr("archive/data/0", np.asarray(data, "<f4").tobytes())


class ReadTest(unittest.TestCase):
    def test_contiguous_and_strided_tensors(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.pth"
            checkpoint(p, tensor_pickle(0, (2, 2), (2, 1)), [1, 2, 3, 4])
            np.testing.assert_array_equal(zx.read_state(p)["w"], [[1, 2], [3, 4]])
            checkpoint(p, tensor_pickle(0, (2, 2), (1, 2)), [1, 2, 3, 4])      # a permuted view, as SESR's collapsed kernels are
            np.testing.assert_array_equal(zx.read_state(p)["w"], [[1, 3], [2, 4]])

    def test_a_view_outside_its_storage_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.pth"
            checkpoint(p, tensor_pickle(0, (2, 3), (3, 1)), [1, 2, 3, 4])
            with self.assertRaises(ValueError):
                zx.read_state(p)

    def test_any_other_global_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.pth"
            checkpoint(p, b"cos\nsystem\n(Vecho hi\ntR.", [0])
            with self.assertRaises(pickle.UnpicklingError):
                zx.read_state(p)


class GridTest(unittest.TestCase):
    def test_per_channel_and_per_tensor(self):
        sd = {"a": np.array([[0.26, -0.8], [1.0, 5.0]], np.float32), "b": np.array([0.3, 0.9], np.float32)}
        enc = {"param_encodings": {
            "a": [{"scale": 0.5, "offset": -2, "bitwidth": 2}, {"scale": 1.0, "offset": 0, "bitwidth": 2}],
            "b": [{"scale": 0.25, "offset": 0, "bitwidth": 8}]}}
        with tempfile.TemporaryDirectory() as d:
            e = Path(d) / "x.encodings"
            e.write_text(__import__("json").dumps(enc), encoding="utf-8")
            g = zx.on_grid(sd, e)
        np.testing.assert_allclose(g["a"], [[0.5, -1.0], [1.0, 3.0]])      # channel 0: steps of 0.5 in -1..0.5; channel 1: 0..3, 5 clipped
        np.testing.assert_allclose(g["b"], [0.25, 1.0])


def conv(rng, cout, cin, k):
    return (rng.standard_normal((cout, cin, k, k)) * 0.3).astype(np.float32), (rng.standard_normal(cout) * 0.05).astype(np.float32)


class FoldTest(unittest.TestCase):
    def grey(self, sd, kind, y):
        ops, out = zx.to_ops(sd, kind)
        f4 = cx.forward(ops, out, y)
        ref = zx.combine(zx.rgb_forward(sd, kind, y), "crd", False)
        return ops, out, f4, ref

    def test_quicksrnet_fold_is_the_brightness_of_the_rgb_network(self):
        rng = np.random.default_rng(1)
        sd = {}
        for name, (co, ci) in (("cnn.0", (8, 3)), ("cnn.2", (8, 8)), ("conv_last", (12, 8))):
            sd[name + ".weight"], sd[name + ".bias"] = conv(rng, co, ci, 3)
        y = rng.random((12, 10)).astype(np.float32)
        ops, out, f4, ref = self.grey(sd, "quicksrnet", y)
        np.testing.assert_allclose(f4, ref, atol=1e-5)
        self.assertEqual([op["act"] for op in ops], [cx.HTANH, cx.HTANH, cx.NONE])

    def test_sesr_fold_carries_the_anchor_and_its_bias(self):
        rng = np.random.default_rng(2)
        sd = {}
        aw = np.zeros((12, 3, 1, 1), np.float32)
        for c in range(3):
            aw[4 * c:4 * c + 4, c] = 1
        sd["anchor.net.weight"], sd["anchor.net.bias"] = aw, np.full(12, 0.002, np.float32)
        sd["conv_first.conv_expand.weight"], sd["conv_first.conv_expand.bias"] = conv(rng, 6, 3, 5)
        for i in range(2):
            sd[f"residual_block.{i}.conv_expand.weight"], sd[f"residual_block.{i}.conv_expand.bias"] = conv(rng, 6, 6, 3)
        sd["conv_last.conv_expand.weight"], sd["conv_last.conv_expand.bias"] = conv(rng, 12, 6, 5)
        y = rng.random((11, 9)).astype(np.float32)
        ops, out, f4, ref = self.grey(sd, "sesr", y)
        np.testing.assert_allclose(f4, ref, atol=1e-5)
        self.assertEqual(ops[out]["type"], cx.ADD)                            # the answer is the anchor's sum
        self.assertTrue(zx.checks(sd, "sesr")["anchor_weights_are_repeat"])

    def test_quicksrnet_with_an_anchor_ends_in_its_sum(self):
        """QuickSRNet Large: the anchor (near the repeat, with a bias) is added to conv_last, the answer is that sum."""
        rng = np.random.default_rng(3)
        sd = {}
        for name, (co, ci) in (("cnn.0", (8, 3)), ("cnn.2", (8, 8)), ("conv_last", (12, 8))):
            sd[name + ".weight"], sd[name + ".bias"] = conv(rng, co, ci, 3)
        aw = (rng.standard_normal((12, 3, 1, 1)) * 0.003).astype(np.float32)
        for c in range(3):
            aw[4 * c:4 * c + 4, c] += 1
        sd["anchor.net.weight"], sd["anchor.net.bias"] = aw, (rng.standard_normal(12) * 0.01).astype(np.float32)
        y = rng.random((12, 10)).astype(np.float32)
        ops, out, f4, ref = self.grey(sd, "quicksrnet", y)
        np.testing.assert_allclose(f4, ref, atol=1e-5)
        self.assertEqual([op["type"] for op in ops], [cx.CONV] * 4 + [cx.ADD])
        self.assertEqual((ops[3]["src"], ops[3]["w"].shape), (0, (1, 1, 1, 4)))   # the anchor reads the input
        self.assertEqual((ops[out]["a"], ops[out]["b"]), (3, 4))                  # conv_last's tensor plus the anchor's
        c = zx.checks(sd, "quicksrnet")
        self.assertFalse(c["anchor_weights_are_repeat"])
        self.assertNotIn("residual_centre_diag_mean", c)
        before = zx.rgb_forward(sd, "quicksrnet", y, clip_before_anchor=True)
        self.assertFalse(np.allclose(before, zx.rgb_forward(sd, "quicksrnet", y)))


def grouped(x, w, b, groups):
    """A grouped 3x3 convolution as PyTorch runs it (zero padding): x [H, W, cin], w [cout, cin / groups, 3, 3]."""
    cout, per = w.shape[:2]
    out = []
    for g in range(groups):
        o = slice(g * cout // groups, (g + 1) * cout // groups)
        out.append(cx.conv2d(x[..., g * per:(g + 1) * per], zx.hwio(w[o]), b[o], cx.ZERO))
    return np.concatenate(out, axis=2)


class EtdsTest(unittest.TestCase):
    """ETDS's inference form (its converter.py): conv_last holds 1 - y and conv_clip (-I, bias 1) turns relu(1 - y) back into y
    clipped to 0..1. The export takes conv_last as trained and leaves the clip to the answer's encoding."""

    def state(self, rng, c=6, m=2, mixed=False):
        """mixed: the picture channels (the last 3) read the features too, which ETDS's never do."""
        sd = {}
        sd["conv_first.weight"], sd["conv_first.bias"] = conv(rng, c, 3, 3)
        for i in range(m):
            sd[f"backbone_convs.{i}.weight"], sd[f"backbone_convs.{i}.bias"] = conv(rng, c, c, 3)
            if not mixed:
                sd[f"backbone_convs.{i}.weight"][c - 3:, :c - 3] = 0
        w, b = conv(rng, 12, c, 3)
        sd["conv_last.weight"], sd["conv_last.bias"] = -w, (1 - b).astype(np.float32)
        sd["conv_clip.weight"] = -np.eye(12, dtype=np.float32)[:, :, None, None]
        sd["conv_clip.bias"] = np.ones(12, np.float32)
        return sd

    def test_the_fold_is_the_inference_forms_answer(self):
        rng = np.random.default_rng(5)
        sd = self.state(rng)
        y = rng.random((9, 8)).astype(np.float32)
        x = np.repeat(y[..., None], 3, axis=2)
        t = x
        for name in ["conv_first", "backbone_convs.0", "backbone_convs.1", "conv_last", "conv_clip"]:   # the published forward
            t = np.maximum(cx.conv2d(t, zx.hwio(sd[name + ".weight"]), sd[name + ".bias"], cx.ZERO), 0)
        np.testing.assert_allclose(np.clip(zx.rgb_forward(sd, "etds", y), 0, 1), t, atol=1e-5)
        ops, out = zx.to_ops(sd, "etds")
        self.assertEqual([op["act"] for op in ops], [cx.RELU, cx.RELU, cx.RELU, cx.NONE])
        np.testing.assert_allclose(cx.forward(ops, out, y), zx.combine(zx.rgb_forward(sd, "etds", y), "crd", False), atol=1e-5)
        self.assertEqual(zx.checks(sd, "etds")["widths"], [6, 6, 6, 12])   # (the RGB network's)

    def test_equalize_is_the_same_network(self):
        """etds_equalize (export --equalize): the picture channels scaled to the features' range, the next layer's weights reading them
        scaled down: the same answer in float."""
        rng = np.random.default_rng(9)
        sd = self.state(rng)
        y = rng.random((9, 8)).astype(np.float32)
        ops, out = zx.to_ops(sd, "etds")
        before = cx.forward(ops, out, y)
        ks = zx.etds_equalize(ops, [y, rng.random((9, 8)).astype(np.float32)])
        self.assertEqual(len(ks), 3)
        self.assertTrue(any(abs(k - 1) > 0.01 for row in ks for k in row))
        np.testing.assert_allclose(cx.forward(ops, out, y), before, atol=1e-5)
        np.testing.assert_array_equal(zx.to_ops(sd, "etds")[0][1]["bias"], sd["backbone_convs.0.bias"])   # sd itself unchanged

    def test_picture_channels_that_read_features_are_refused(self):
        sd = self.state(np.random.default_rng(10), mixed=True)
        with self.assertRaises(SystemExit):
            zx.checks(sd, "etds")

    def test_another_clip_is_refused(self):
        sd = self.state(np.random.default_rng(6))
        sd["conv_clip.bias"] = np.full(12, 0.5, np.float32)
        with self.assertRaises(SystemExit):
            zx.checks(sd, "etds")


class KeepSumsTest(unittest.TestCase):
    """cnn_npu.py write --keep-sums: each kernel's tap sum within half a step of its float sum; zero taps and grid-kept channels
    untouched."""

    def test_sums_zeros_and_the_grid(self):
        rng = np.random.default_rng(11)
        w = (rng.standard_normal((3, 3, 3, 4)) * 0.05).astype(np.float32)
        w[1, 1, :, :] += 1.0                                                  # near-identity kernels: many small taps around 1
        w[0, 0, 0, :] = 0                                                     # a zero tap (a mask's or the guard's)
        w[..., 2, 3] = 0                                                      # a zero kernel
        s = 0.01
        w[..., 1] = np.round(w[..., 1] / s) * s                               # channel 1 on a grid of 0.01 (fits -128..127)
        nodes = [dict(kind="conv", name="c1", src=cnn_npu.IN, k=3, cout=4, relu=False, clip=False, w=w, b=np.zeros(4, np.float32),
                      grid=np.array([np.nan, s, np.nan, np.nan]))]
        quant = type("Q", (), {})()
        quant.lo, quant.hi = {}, {}
        plain = cnn_npu.Q8.from_float(nodes, "c1", quant)
        q = cnn_npu.Q8.from_float(nodes, "c1", quant, keep_sums=True)
        np.testing.assert_array_equal(q.v["c1"][..., 1], plain.v["c1"][..., 1])   # the grid's channel as kept
        drift = 0
        for o in (0, 2, 3):
            for i in range(3):
                r = w[:, :, i, o].astype(np.float64) / float(q.ws["c1"][o])
                self.assertLessEqual(abs(q.v["c1"][:, :, i, o].sum() - r.sum()), 0.5 + 1e-9)
                drift = max(drift, abs(plain.v["c1"][:, :, i, o].sum() - r.sum()))
                self.assertLessEqual(np.abs(q.v["c1"][:, :, i, o] - plain.v["c1"][:, :, i, o]).max(), 1)   # one step at most
        self.assertGreater(drift, 0.5)                                        # (the plain rounding drifted somewhere)
        self.assertTrue(np.all(q.v["c1"][0, 0, 0, :] == 0))
        self.assertTrue(np.all(q.v["c1"][..., 2, 3] == 0))


class XlsrTest(unittest.TestCase):
    """XLSR (the zoo's XLSRRelease): the grouped convolutions made dense, the concat before tail.0 as two convolutions and a sum, and
    tail.0's ReLU as an identity carrier that cnn_npu.py makes the sum's own encoding."""

    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(7)
        sd = {}
        sd["residual.weight"], sd["residual.bias"] = conv(rng, 16, 3, 3)
        sd["cnn.0.weight"], sd["cnn.0.bias"] = conv(rng, 32, 3, 3)
        sd["cnn.2.weight"], sd["cnn.2.bias"] = conv(rng, 32, 32, 1)
        for g in (3, 4, 5):
            sd[f"cnn.{g}.net.0.weight"], sd[f"cnn.{g}.net.0.bias"] = conv(rng, 32, 8, 3)     # groups=4: 8 inputs a channel
            sd[f"cnn.{g}.net.2.weight"], sd[f"cnn.{g}.net.2.bias"] = conv(rng, 32, 32, 1)
        sd["tail.0.weight"], sd["tail.0.bias"] = conv(rng, 32, 48, 1)
        sd["tail.2.weight"], sd["tail.2.bias"] = conv(rng, 12, 32, 3)
        cls.sd, cls.y = sd, rng.random((8, 7)).astype(np.float32)

    def test_dense_is_the_grouped_convolution(self):
        x = np.random.default_rng(8).random((6, 5, 32)).astype(np.float32)
        w, b = zx.xlsr_parts(self.sd)["cnn.4.net.0"]
        np.testing.assert_allclose(cx.conv2d(x, w, b, cx.ZERO), grouped(x, self.sd["cnn.4.net.0.weight"], self.sd["cnn.4.net.0.bias"], 4),
                                   atol=1e-5)

    def test_the_fold_is_the_brightness_of_the_rgb_network(self):
        ops, out = zx.to_ops(self.sd, "xlsr")
        want = zx.combine(zx.rgb_forward(self.sd, "xlsr", self.y), "crd", False)
        # float32 sums in another order (another numpy or BLAS) move the last digits: allowed up to 1e-5 of the largest value
        np.testing.assert_allclose(cx.forward(ops, out, self.y), want, rtol=1e-5, atol=1e-5 * float(np.abs(want).max()))
        self.assertEqual(ops[11]["type"], cx.ADD)
        self.assertEqual([ops[i]["src"] for i in (9, 10)], [9, 1])           # tail.0's halves: the GBlocks' tensor, the residual's
        self.assertEqual(sum(1 for op in ops if op.get("key") == "tail.0"), 2)

    def test_cnn_npu_makes_the_carrier_the_sums_relu(self):
        ops, out = zx.to_ops(self.sd, "xlsr")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.cnn"
            cx.write_cnn(p, [{k: v for k, v in op.items() if k != "key"} for op in ops], out)
            nodes, final = cnn_npu.network(p)
        self.assertEqual([n["kind"] for n in nodes].count("conv"), 12)       # 13 convolutions in the .cnn, the carrier dropped
        add = next(n for n in nodes if n["kind"] == "add")
        self.assertTrue(add["relu"])
        self.assertEqual(nodes[-1]["src"], add["name"])
        x = np.dstack([self.y] + [np.zeros_like(self.y)] * 3).astype(np.float32)
        t = cnn_npu.run(nodes, x, cnn_npu.float_step)
        np.testing.assert_allclose(t[final], cx.forward(ops, out, self.y), atol=1e-4)

    def test_the_guarded_layout_calibrates_the_same_ranges(self):
        """cnn_npu.guard: a guarded tensor's range from its real channels alone, so that the guarded network is the same 8-bit network
        (the idle channels' zeros once pulled XLSR's percentile ranges in by 1 to 4 %)."""
        ops, out = zx.to_ops(self.sd, "xlsr")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.cnn"
            cx.write_cnn(p, [{k: v for k, v in op.items() if k != "key"} for op in ops], out)
            nodes, final = cnn_npu.network(p)
        pictures = [self.y, np.random.default_rng(12).random(self.y.shape).astype(np.float32)]
        plain = cnn_npu.calibrate(nodes, final, pictures, 99.0)
        g = cnn_npu.guard(nodes, {7, 15, 23, 31})
        self.assertEqual([n["name"] for n in g if "real" in n],                 # c1 too since 2026-12-08: c11 reads it into 36 slots
                         ["c1", "c2", "c3", "c4", "c5", "c6", "c7", "c8", "c9", "c10", "c11", "a12"])
        guarded = cnn_npu.calibrate(g, final, pictures, 99.0)
        self.assertEqual(sorted(plain.lo), sorted(guarded.lo))
        for name in plain.lo:                                                 # (the same float sums in another order: within 1e-6)
            for a, b in ((plain.lo[name], guarded.lo[name]), (plain.hi[name], guarded.hi[name])):
                self.assertLessEqual(abs(a - b), 1e-6 * max(1.0, abs(a)), name)

    def test_the_guard_lays_out_c1_for_c11(self):
        """The first xlsr-guard (round of 2026-12-08) faulted in c11 alone, output offsets 16-30 at row 6: c11 reads the 16-wide c1 into
        36 slots, and c1 was not laid out. Now c1 takes 18 slots with 7 and 15 idle, nothing is exposed, and the answer is the same."""
        ops, out = zx.to_ops(self.sd, "xlsr")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.cnn"
            cx.write_cnn(p, [{k: v for k, v in op.items() if k != "key"} for op in ops], out)
            nodes, final = cnn_npu.network(p)
        c11 = next(n for n in nodes if n["kind"] == "conv" and n["cout"] > 16 and n["src"] == "c1")
        self.assertEqual(cnn_npu.exposed([c11], {7, 15, 23, 31}), [(c11["name"], 7), (c11["name"], 15)])
        g = cnn_npu.guard(nodes, {7, 15, 23, 31})
        self.assertEqual(cnn_npu.exposed(g, {7, 15, 23, 31}), [])
        c1 = g[0]
        self.assertEqual((c1["name"], c1["cout"], c1["real"]), ("c1", 18, [0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 13, 14, 16, 17]))
        x = np.dstack([self.y] + [np.zeros_like(self.y)] * 3).astype(np.float32)
        plain = cnn_npu.run(nodes, x, cnn_npu.float_step)[final]
        np.testing.assert_allclose(cnn_npu.run(g, x, cnn_npu.float_step)[final], plain,       # (the same sums in another order)
                                   rtol=1e-5, atol=1e-6 * float(np.abs(plain).max()))

    def test_a_carrier_on_a_sum_read_twice_stays_a_convolution(self):
        eye = np.eye(2, dtype=np.float32)[None, None]
        w = np.ones((1, 1, 1, 2), np.float32)
        ops = [{"type": cx.CONV, "src": 0, "w": w, "bias": np.zeros(2, np.float32), "act": cx.NONE, "pad": cx.ZERO},
               {"type": cx.CONV, "src": 0, "w": -w, "bias": np.zeros(2, np.float32), "act": cx.NONE, "pad": cx.ZERO},
               {"type": cx.ADD, "a": 1, "b": 2},
               {"type": cx.CONV, "src": 3, "w": eye, "bias": np.zeros(2, np.float32), "act": cx.RELU, "pad": cx.ZERO},
               {"type": cx.ADD, "a": 4, "b": 3},
               {"type": cx.CONV, "src": 5, "w": np.ones((1, 1, 2, 4), np.float32), "bias": np.zeros(4, np.float32), "act": cx.NONE,
                "pad": cx.ZERO}]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.cnn"
            cx.write_cnn(p, ops, 5)
            nodes, _ = cnn_npu.network(p)
        self.assertEqual([n["kind"] for n in nodes], ["conv", "conv", "add", "conv", "add", "conv"])
        self.assertFalse(nodes[2]["relu"])

    def test_the_grid_lists_every_conv_but_tail_2_and_skips_unset_biases(self):
        enc = {"param_encodings": {k: [{"scale": 0.01, "offset": -128, "bitwidth": 8}] for k in self.sd if k.endswith(".weight")}}
        enc["param_encodings"].update({k: [{"scale": 0.0, "offset": -2 ** 31, "bitwidth": 32}] for k in self.sd if k.endswith(".bias")})
        with tempfile.TemporaryDirectory() as d:
            e = Path(d) / "x.encodings"
            e.write_text(__import__("json").dumps(enc), encoding="utf-8")
            g = zx.grid(self.sd, "xlsr", e)
            on = zx.on_grid(self.sd, e)
        ops, _ = zx.to_ops(self.sd, "xlsr")
        self.assertEqual(sorted(map(int, g)), [i for i, op in enumerate(ops) if op["type"] == cx.CONV and op.get("key") not in (None, "tail.2")])
        self.assertEqual(g["0"], [0.01] * 16)
        np.testing.assert_array_equal(on["tail.0.bias"], self.sd["tail.0.bias"])   # scale 0: never set, kept as stored
        w = on["cnn.0.weight"] / 0.01
        np.testing.assert_allclose(w, np.round(w), atol=1e-4)


class GridSidecarTest(unittest.TestCase):
    """export's .grid.json and cnn_npu.py write --grid: weights kept on AIMET's grid where the integers fit -128..127."""

    def test_the_sidecar_lists_every_conv_but_the_last(self):
        rng = np.random.default_rng(4)
        sd = {}
        for name, (co, ci) in (("cnn.0", (4, 3)), ("cnn.2", (4, 4)), ("conv_last", (12, 4))):
            sd[name + ".weight"], sd[name + ".bias"] = conv(rng, co, ci, 3)
        enc = {"param_encodings": {"cnn.0.weight": [{"scale": v} for v in (0.01, 0.02, 0.03, 0.04)],
                                   "cnn.2.weight": [{"scale": 0.5}], "conv_last.weight": [{"scale": 0.1}] * 12}}
        with tempfile.TemporaryDirectory() as d:
            e = Path(d) / "x.encodings"
            e.write_text(__import__("json").dumps(enc), encoding="utf-8")
            g = zx.grid(sd, "quicksrnet", e)
        self.assertEqual(g, {"0": [0.01, 0.02, 0.03, 0.04], "1": [0.5] * 4})   # one encoding a tensor: every channel its scale

    def test_write_keeps_the_grid_where_it_fits(self):
        s = 0.01
        w = np.zeros((1, 1, 4, 4), np.float32)
        w[0, 0, 0] = np.array([100, -128, 200, 5], np.float32) * s       # in range, -128, beyond 127, small
        w[0, 0, 1] = np.array([-3, 7, 1, 127], np.float32) * s
        nodes = [dict(kind="conv", name="c1", src=cnn_npu.IN, k=1, cout=4, relu=False, clip=False, w=w, b=np.zeros(4, np.float32),
                      grid=np.array([s, s, s, np.nan]))]
        quant = type("Q", (), {})()
        quant.lo, quant.hi = {}, {}
        q = cnn_npu.Q8.from_float(nodes, "c1", quant)
        self.assertEqual(q.grid["c1"], [2, 3])                           # channels 0 and 1 kept, 2 does not fit, 3 not listed
        np.testing.assert_array_equal(q.v["c1"][0, 0, :2, :2], [[100, -128], [-3, 7]])
        self.assertAlmostEqual(float(q.ws["c1"][0]), s, places=9)
        self.assertAlmostEqual(float(q.ws["c1"][2]), 200 * s / 127, places=7)   # its own largest weight, as without --grid
        self.assertAlmostEqual(float(q.ws["c1"][3]), 127 * s / 127, places=7)
        nodes[0]["grid"] = np.array([s * 0.7, s, s, np.nan])
        with self.assertRaises(SystemExit):                              # a listed channel off its grid is an error
            cnn_npu.Q8.from_float(nodes, "c1", quant)

    def test_the_guard_carries_the_grid_to_its_layout(self):
        w = np.ones((1, 1, 4, 32), np.float32) * 0.02
        nodes = [dict(kind="conv", name="c1", src=cnn_npu.IN, k=1, cout=32, relu=True, clip=False, w=w, b=np.zeros(32, np.float32),
                      grid=np.full(32, 0.02))]
        g = cnn_npu.guard(nodes, {7, 15, 23, 31})[0]["grid"]
        self.assertEqual(len(g), 36)
        self.assertEqual([i for i in range(36) if not np.isfinite(g[i])], [7, 15, 23, 31])


class GuardTest(unittest.TestCase):
    """cnn_npu.guard on small graphs: a tensor of 16 channels or fewer is laid out where a convolution whose layout reaches past 16
    reads it, to a fixpoint, one layout per sum; nothing is exposed (cnn_npu.exposed) and the float answer is the same."""
    G = {7, 15, 23, 31}

    @staticmethod
    def conv(name, src, cin, cout, seed, k=3):
        r = np.random.default_rng(seed)
        return dict(kind="conv", name=name, src=src, k=k, cout=cout, relu=True, clip=False,
                    w=(r.standard_normal((k, k, cin, cout)) * 0.2).astype(np.float32), b=(r.standard_normal(cout) * 0.1).astype(np.float32))

    def check(self, nodes, laid_out):
        g = cnn_npu.guard(nodes, self.G)
        self.assertEqual(sorted(n["name"] for n in g if "real" in n), sorted(laid_out))
        self.assertEqual(cnn_npu.exposed(g, self.G), [])
        x = np.random.default_rng(1).random((24, 20, 4)).astype(np.float32)
        x[..., 1:] = 0
        a, b = cnn_npu.run(nodes, x, cnn_npu.float_step), cnn_npu.run(g, x, cnn_npu.float_step)
        np.testing.assert_allclose(b[nodes[-1]["name"]], a[nodes[-1]["name"]], rtol=1e-5, atol=1e-5)
        return g

    def test_narrow_into_wide(self):
        nodes = [self.conv("c1", cnn_npu.IN, 4, 16, 1), self.conv("c2", "c1", 16, 32, 2), self.conv("c3", "c2", 32, 4, 3)]
        self.assertEqual(cnn_npu.exposed(nodes, self.G), [("c2", 7), ("c2", 15)])
        g = self.check(nodes, ["c1", "c2"])
        self.assertEqual([n["cout"] for n in g], [18, 36, 4])

    def test_narrow_into_narrow_into_wide(self):
        """c2 laid out (c3 reads it) takes 18 slots, so c2's own outputs 16-17 meet c1's channels 7 and 15: c1 is laid out too."""
        nodes = [self.conv("c1", cnn_npu.IN, 4, 16, 1), self.conv("c2", "c1", 16, 16, 2), self.conv("c3", "c2", 16, 32, 3),
                 self.conv("c4", "c3", 32, 4, 4)]
        g = self.check(nodes, ["c1", "c2", "c3"])
        self.assertEqual([n["cout"] for n in g], [18, 18, 36, 4])

    def test_a_sum_and_a_wide_conv_read_the_same_narrow_tensor(self):
        """c1 feeds the wide c3 and the sum a5 with c2; the sum's class (c1, c2, c4, a5, a6) takes one layout, no sum of two layouts."""
        nodes = [self.conv("c1", cnn_npu.IN, 4, 16, 1), self.conv("c2", cnn_npu.IN, 4, 16, 2), self.conv("c3", "c1", 16, 32, 3),
                 self.conv("c4", "c3", 32, 16, 4), dict(kind="add", name="a5", a="c1", b="c2", relu=False),
                 dict(kind="add", name="a6", a="a5", b="c4", relu=False), self.conv("c7", "a6", 16, 4, 7)]
        g = self.check(nodes, ["c1", "c2", "c3", "c4", "a5", "a6"])
        self.assertEqual({n["name"]: n["cout"] for n in g if n["kind"] == "conv"}, {"c1": 18, "c2": 18, "c3": 36, "c4": 18, "c7": 4})

    def test_layouts_without_a_narrow_source_are_as_before(self):
        """Every network the 2026-12-08 round proved exact (ETDS's, QuickSRNet's) has no such convolution: its layout is unchanged, and a
        16-wide network or one under 8 channels into a wide layer is not laid out at all."""
        wide = [self.conv("c1", cnn_npu.IN, 4, 32, 1), self.conv("c2", "c1", 32, 32, 2), self.conv("c3", "c2", 32, 4, 3)]
        self.assertEqual([n["cout"] for n in self.check(wide, ["c1", "c2"])], [36, 36, 4])
        narrow = [self.conv("c1", cnn_npu.IN, 4, 16, 1), self.conv("c2", "c1", 16, 16, 2), self.conv("c3", "c2", 16, 4, 3)]
        self.assertEqual([n["cout"] for n in self.check(narrow, [])], [16, 16, 4])
        seven = [self.conv("c1", cnn_npu.IN, 4, 7, 1), self.conv("c2", "c1", 7, 32, 2), self.conv("c3", "c2", 32, 4, 3)]
        self.assertEqual([n["cout"] for n in self.check(seven, ["c2"])], [7, 36, 4])

    def test_the_input_is_never_laid_out(self):
        nodes = [self.conv("c1", cnn_npu.IN, 4, 32, 1), self.conv("c2", "c1", 32, 4, 2)]
        with self.assertRaises(SystemExit):
            cnn_npu.guard(nodes, {2, 7})


class HardtanhTest(unittest.TestCase):
    def test_written_read_and_run_by_every_reader(self):
        w = np.full((1, 1, 1, 4), 2.0, np.float32)
        ops = [{"type": cx.CONV, "src": 0, "w": w, "bias": np.array([-1, 0, 0.2, -3], np.float32), "act": cx.HTANH, "pad": cx.ZERO}]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "h.cnn"
            cx.write_cnn(p, ops, 0)
            back, out = cx.read_cnn(p)
            np.testing.assert_allclose(cx.forward(back, out, np.array([[0.25, 0.9]], np.float32))[0],
                                       [[0, 0.5, 0.7, 0], [0.8, 1, 1, 0]], atol=1e-6)
            pops, _ = cnn_plan.read_cnn(p)
            self.assertEqual(pops[0]["act"], cnn_plan.HTANH)
            nodes, final = cnn_npu.network(p)
        self.assertTrue(nodes[0]["relu"] and nodes[0]["clip"])
        x = np.zeros((1, 2, 4), np.float32)
        x[..., 0] = [0.25, 0.9]
        np.testing.assert_allclose(cnn_npu.float_step(nodes[0], {cnn_npu.IN: x})[0], [[0, 0.5, 0.7, 0], [0.8, 1, 1, 0]], atol=1e-6)


if __name__ == "__main__":
    unittest.main()
