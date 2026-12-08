<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Network Converter

Offline Python tools that convert upstream super-resolution shaders and checkpoints into the quantized 8-bit `.net` files shipped in [demo/nets/](../../demo/nets/).

Together with the unmodified upstream shaders in [demo/nets/src/](../../demo/nets/src/) and the [calibration images](../../demo/nets/calibration/), these scripts form the reproducible source pipeline for modifying the bundled FSRCNNX and ArtCNN networks.

## Prerequisites

- **Python 3.12+**, `numpy`, and `Pillow`
- Run with `python -I -X utf8`
- **Safe parsing:** Shader, ONNX, and checkpoint inputs are parsed statically—nothing is executed, and PyTorch pickles use a restricted unpickler that rejects unexpected globals.

## Quick rebuild (FSRCNNX & ArtCNN)

```sh
python -I -X utf8 tools/nets/rebuild.py [--out <folder>]
```

[rebuild.py](rebuild.py) regenerates both `fsrcnnx-16-0-4-1.net` and `artcnn-c4f16.net` from [demo/nets/src/](../../demo/nets/src/) and [demo/nets/calibration/](../../demo/nets/calibration/), then compares them against the checked-in files:

- **Exact bytes:** Matches byte-for-byte on the NumPy 2.5 wheels used to generate them (`KIT_REQUIRE_BYTES=1` enforces strict byte equality).
- **Cross-platform CI:** Different NumPy/BLAS builds accumulate float32 sums in a slightly different order, so [test_nets_rebuild.py](../../tests/test_nets_rebuild.py) checks that every token and integer matches identically and every float scale stays within `1e-5` relative tolerance.

### Per-network recipes

| Network | Pipeline | Calibration sets | Notes |
|---|---|---|---|
| `fsrcnnx-16-0-4-1` | [cnn_export.py](cnn_export.py) → [cnn_npu.py](cnn_npu.py) (`--pct 99.9`) → [net_pack.py](net_pack.py) | `540p-1spp` (q540), `720p-4spp` (q720) | Uses `99.9` percentile instead of the `99.99` default |
| `artcnn-c4f16` | [artcnn_npu.py](artcnn_npu.py) (`--pct 99.99`) → [net_pack.py](net_pack.py) | `540p-4spp` (q540), `720p-4spp` (q720) | Use `artcnn_npu.py` (not `cnn_npu.py`) to preserve `c0..c6`/`s` tensor names |

<details>
<summary>Manual conversion steps (using your own calibration images)</summary>

Given directories of `<scene>_<frame>_in.ppm` calibration frames (and matching `<scene>_<frame>_truth.ppm` frames for scoring), you can run the stages by hand—for example, for FSRCNNX:

```sh
python -I -X utf8 tools/nets/cnn_export.py export demo/nets/src/FSRCNNX_x2_16-0-4-1.glsl work/FSRCNNX_x2_16-0-4-1.cnn
python -I -X utf8 tools/nets/cnn_npu.py write work/FSRCNNX_x2_16-0-4-1.cnn <540p_dir> work/r540 --pct 99.9
python -I -X utf8 tools/nets/cnn_npu.py write work/FSRCNNX_x2_16-0-4-1.cnn <720p_dir> work/r720 --pct 99.9
python -I -X utf8 tools/nets/net_pack.py fsrcnnx-16-0-4-1 \
    work/r540/device/FSRCNNX_x2_16-0-4-1/plan.txt \
    work/r540/device/FSRCNNX_x2_16-0-4-1/quant.txt \
    work/r720/device/FSRCNNX_x2_16-0-4-1/quant.txt \
    header.txt work/fsrcnnx-16-0-4-1.net
```

- `header.txt` lists the comment header lines (one per line, without leading `# `).
- Calibration defaults to frames `0_19`, `1_29`, `2_19`, and `3_29` (`--calib`). They read only each picture's brightness, rounded to 8 bits. Different input images produce different activation ranges.

</details>

## Other scripts in this directory

| Script | Purpose |
|---|---|
| [zoo_export.py](zoo_export.py) | Converts Qualcomm AIMET model zoo and ETDS checkpoints into `.cnn` (folding RGB inputs/outputs to luminance) for `cnn_npu.py write --grid`. Upstream checkpoints are not stored in this repository. |
| [cnn_plan.py](cnn_plan.py), [artcnn_int8.py](artcnn_int8.py)'s scoring, and the `proof`, `judge`, `check`, `inject`, `explain` and `layers` subcommands of [cnn_npu.py](cnn_npu.py) and [artcnn_npu.py](artcnn_npu.py) | Lab checks: they time networks on the NPU or read the results of device runs made with lab tools that are not part of this kit. Retained so this repository is the same code that generated the shipped `.net` files. |

[← Back to Thor NPU Kit](../../README.md)
