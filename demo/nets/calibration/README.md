<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Calibration pictures

The 8-bit activation ranges of [fsrcnnx-16-0-4-1.net](../fsrcnnx-16-0-4-1.net) and [artcnn-c4f16.net](../artcnn-c4f16.net) were calibrated on these pictures. [rebuild.py](../../../tools/nets/rebuild.py) rebuilds both files from these pictures and the original shaders in [src](../src/). With the numpy 2.5 wheels that made them the result is byte for byte the shipped files. CI's Linux job, on Ubuntu's numpy, checks that every word and integer is the same and each scale within 1e-5 of the shipped one.

Each picture is a frame drawn by the kit's own lab renderer: a ray-traced test scene made by our own shader code (lab.hlsl and lab.cpp, not in this repository). The renderer loads no image files. Nothing in these pictures comes from a game or from anyone else's work. Each file holds the frame's brightness: BT.709 of the rendered colour, rounded to 8 bits, in one grey channel. That is all the calibration reads. The pictures are part of the kit under GPL-3.0-or-later, copyright the Thor NPU Kit contributors.

The files 0_19, 1_29, 2_19 and 3_29 are frames 19 and 29 of scenes 0 to 3, the converters' default `--calib`.

| Set | Drawn | Calibrates |
|---|---|---|
| 540p-1spp | 960×540, one sample a pixel | FSRCNNX's q540 set (`cnn_npu.py`, `--pct 99.9`) |
| 540p-4spp | 960×540, four samples a pixel | ArtCNN's q540 set (`artcnn_npu.py`, `--pct 99.99`) |
| 720p-4spp | 1280×720, four samples a pixel | the q720 set of both, with the same settings |

The FSRCNNX file mixes the two sample counts. That is how it was made, and the rebuild keeps it.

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

You can calibrate a changed network on your own pictures instead. Other pictures give other ranges, and so a different file. `cnn_npu.py write` and `artcnn_npu.py write` read a folder of `<scene>_<frame>_in.ppm` pictures, as the [converter's README](../../../tools/nets/README.md) describes.
