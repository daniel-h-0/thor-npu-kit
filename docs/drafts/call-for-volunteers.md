<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Template: Community Call for Compatibility Reports

> [!NOTE]
> Unpublished draft template. Before posting anywhere, publish a verified download for `thor-npu-check.sh` along with its SHA-256 checksum, set up a submission channel, and replace both `<...>` placeholders below.

---

### AYN Thor owners — help map Hexagon NPU compatibility

The AYN Thor's Snapdragon 8 Gen 2 Hexagon NPU can handle motion estimation for Lossless Scaling frame generation (LSFG), freeing up GPU time for games (already demonstrated in DroidDeck on one unit). Before broadening support, we need to see how firmware versions, kernel interfaces, and chip flags vary across other Snapdragon 8 Gen 2 Thors.

**What we're asking for:** a quick, read-only compatibility check. It leaves the NPU off if it started off and does not flash or modify your system. Reports from **unrooted / stock** units are especially valuable (the Thor tested so far is rooted). *Thor Lite uses a different chip and is excluded.*

1. Download the packed `thor-npu-check.sh` from `<verified download and checksum>` and verify its SHA-256.
2. Follow the [step-by-step check guide](../VOLUNTEERS.md). When the **Run script as Root** window closes, `thor-npu-check.txt` will appear in your **Download** folder.
3. Review the text file and share it via `<submission channel>` if you're happy to have an anonymous row added to the [compatibility table](../REPORTS.md). `blocked` and `unknown` results are just as helpful as `eligible` ones.

That's it—no activation, APK, or `Lossless.dll` required.
