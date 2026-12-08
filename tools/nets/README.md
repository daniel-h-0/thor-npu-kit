<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Network converter

These tools turned the original weights of FSRCNNX 16-0-4-1 and ArtCNN C4F16 into the 8-bit networks in [demo/nets](../../demo/nets/). The originals are in [demo/nets/src](../../demo/nets/src/), byte for byte as released: igv's FSRCNNX shader (LGPL-3.0-or-later) and ArtCNN's shader (MIT). Together with these tools and the [calibration pictures](../../demo/nets/calibration/), they are the preferred form for changing those two networks.

The tools need Python 3.12 or later, numpy and Pillow. Run them with `python -I -X utf8`. Shader, ONNX and checkpoint files are only parsed: nothing in them is executed, and a checkpoint's pickle is read by a restricted reader that refuses every unexpected global.

## Rebuilding the two networks

```
python -I -X utf8 tools/nets/rebuild.py [--out <folder>]
```

[rebuild.py](rebuild.py) remakes both files from the shaders and the calibration pictures and compares each with the shipped file byte for byte. [test_nets_rebuild.py](../../tests/test_nets_rebuild.py) runs it in CI, where another numpy's float32 sums move scales in their last digits: there every word and integer must be the same and each scale within 1e-5 of the shipped one (`KIT_REQUIRE_BYTES=1` requires byte for byte). It holds each network's recipe, as found:

- **fsrcnnx-16-0-4-1.** [cnn_export.py](cnn_export.py) `export` turns the shader into a `.cnn`. Then [cnn_npu.py](cnn_npu.py) `write`'s 8-bit network is made with `--pct 99.9`, not its default 99.99. Its 540p set is calibrated on pictures drawn with one sample a pixel, its 720p set on pictures drawn with four.
- **artcnn-c4f16.** [artcnn_npu.py](artcnn_npu.py) `write`'s 8-bit network, at its default `--pct 99.99`, with both sets calibrated on pictures drawn with four samples a pixel. Use artcnn_npu.py, not cnn_npu.py: cnn_npu.py computes the same numbers, but names the tensors c1..c8 and a7 where the shipped file has c0..c6 and s.
- [net_pack.py](net_pack.py) then packs the plan and both sets into the `.net` file, under the file's header lines.

By hand, for FSRCNNX on a dump folder of `<scene>_<frame>_in.ppm` pictures:

```
python -I -X utf8 tools/nets/cnn_export.py export demo/nets/src/FSRCNNX_x2_16-0-4-1.glsl work/FSRCNNX_x2_16-0-4-1.cnn
python -I -X utf8 tools/nets/cnn_npu.py write work/FSRCNNX_x2_16-0-4-1.cnn <540p dump> work/r540 --pct 99.9
python -I -X utf8 tools/nets/cnn_npu.py write work/FSRCNNX_x2_16-0-4-1.cnn <720p dump> work/r720 --pct 99.9
python -I -X utf8 tools/nets/net_pack.py fsrcnnx-16-0-4-1 work/r540/device/FSRCNNX_x2_16-0-4-1/plan.txt \
    work/r540/device/FSRCNNX_x2_16-0-4-1/quant.txt work/r720/device/FSRCNNX_x2_16-0-4-1/quant.txt header.txt work/fsrcnnx-16-0-4-1.net
```

`header.txt` holds the comment lines, one per line, without their `# `. Both write steps calibrate on frames 0_19, 1_29, 2_19 and 3_29 (`--calib`). They read only each picture's brightness, rounded to 8 bits. `cnn_npu.py write` also reads a true picture, `<scene>_<frame>_truth.ppm`, for each frame it scores (`--frames` and the `--layers` frame), and `artcnn_npu.py write` runs every frame of its `--scenes` and `--frames`. Other pictures give other ranges, and so a different file.

## What else is here

- [zoo_export.py](zoo_export.py) turns checkpoints from Qualcomm's AIMET model zoo and from ETDS into the same `.cnn` format, folded from colour to brightness. The zoo networks in demo/nets were made with it, followed by `cnn_npu.py write --grid`. Their checkpoints are not in this repository.
- [cnn_plan.py](cnn_plan.py), [artcnn_int8.py](artcnn_int8.py)'s scoring, and the `proof`, `judge`, `check`, `inject`, `explain` and `layers` steps of cnn_npu.py and artcnn_npu.py are lab checks. They time networks on the NPU or read the results of runs on the device, made with lab tools that are not part of this kit. They are kept so that this is the same code that made the files.

[Back to the kit](../../README.md)
