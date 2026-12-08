<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Calibration Images

8-bit grayscale frames used to calibrate the activation ranges of [fsrcnnx-16-0-4-1.net](../fsrcnnx-16-0-4-1.net) and [artcnn-c4f16.net](../artcnn-c4f16.net).

[tools/nets/rebuild.py](../../../tools/nets/rebuild.py) regenerates both `.net` files from these frames and the unmodified shaders in [demo/nets/src/](../src/). On NumPy 2.5 wheels the rebuild matches byte-for-byte; CI on Ubuntu's NumPy verifies identical tokens/integers and float scales within `1e-5`.

## Provenance & format

- **Original synthetic renders:** Every frame was rendered by a custom ray-traced test scene using no external textures, game assets, or third-party artwork.
- **Content:** Single-channel 8-bit BT.709 luminance (the only channel calibration reads).
- **Licence:** Part of Thor NPU Kit under **GPL-3.0-or-later** (copyright the Thor NPU Kit contributors).

## Calibration sets

Frames `0_19`, `1_29`, `2_19`, and `3_29` are frames 19 and 29 from synthetic scenes 0–3 (the converters' default `--calib` set).

| Set | Resolution & sampling | Calibrates |
|---|---|---|
| `540p-1spp` | 960×540, 1 sample/pixel | FSRCNNX `q540` (`cnn_npu.py --pct 99.9`) |
| `540p-4spp` | 960×540, 4 samples/pixel | ArtCNN `q540` (`artcnn_npu.py --pct 99.99`) |
| `720p-4spp` | 1280×720, 4 samples/pixel | Both networks' `q720` sets |

*(FSRCNNX intentionally mixes 1 spp at 540p with 4 spp at 720p to reproduce the original file exactly.)*

## Recorded checksums

Verified automatically by [tests/test_nets_rebuild.py](../../../tests/test_nets_rebuild.py):

| Set | File | sha256 |
|---|---|---|
| 540p-1spp | 0_19.png | b280cfc0ad2902b8accd692f0004ba336d22bcc31c3fa7a9903b75b955e1d1ff |
| 540p-1spp | 1_29.png | 5494022aaf101df15d2a1ab702801be956d3536489985d29bf5c1262339223ba |
| 540p-1spp | 2_19.png | 9037d3031f4d9ae8269a89682967c43f62e67a11784f61ed5565026ad5d4aa67 |
| 540p-1spp | 3_29.png | 128ba1554f8f04c593a2afeaecbbdef6f4c56c2381d2f8f440c6898316f5c389 |
| 540p-4spp | 0_19.png | 646e9692d5388495c421388168f18a9b76977bfc066595601b61605c5fb64e6c |
| 540p-4spp | 1_29.png | ba36a3ac63d5364523ada56d10d95b2bd36e3b88d6dacfbf5e84c622c7c9c4c8 |
| 540p-4spp | 2_19.png | 988c77eb9c9dc0b1369eeae85bf7babd37908a376ca16e9182144dd7d161698b |
| 540p-4spp | 3_29.png | 0efff3588e698947be7d685084e567a6ea8fd93e46c369e241bd727e26b62a22 |
| 720p-4spp | 0_19.png | 2f83dd2d85aeba21453d96f332d73eb9d2df442312f7c125d52ff21efbcd0489 |
| 720p-4spp | 1_29.png | c43b7f012a0b347bb1a8350403f457e056fc7a0ea66150d0c8c13118b2c8911c |
| 720p-4spp | 2_19.png | 01d3580a9f70f71076ecb07beab0db3e06a9746f7873977ac5c6bbd8afab0801 |
| 720p-4spp | 3_29.png | 5e79f7bf389cc7b07f80e12815f302955e5045ed67da9a3f2143120a93f1c99e |

You can also calibrate modified networks on your own `<scene>_<frame>_in.ppm` frames—see the [converter guide](../../../tools/nets/README.md) for manual CLI usage.
