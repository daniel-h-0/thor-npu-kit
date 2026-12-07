// SPDX-License-Identifier: GPL-3.0-or-later
// Thor NPU demo: the app's live demos of the NPU (frame generation and a 2x upscaling network), and the command-line check of the upscaler.
#pragma once
#include <stddef.h>

char *demo_read_text(const char *path, size_t limit);   // the file as a string, or NULL (errno)
enum { NET_FILE_MAX = 4 << 20 };   // a network file's size at most (QuickSRNet Large, 64 channels, is 1.2 MB)

#include <stdint.h>
int upscale_check(const char *folder, const char *file, int runs, int encoding, const char *out_file);   // check.c (encoding: net.h NET_ENC_*)
double demo_psnr(const uint8_t *a, const uint8_t *b, size_t n);      // dB (99: the same)
void demo_bilinear2x(const uint8_t *y, uint8_t *y2);                 // 960x540 brightness -> 1920x1080 (texture filtering, edges held)
const char *demo_step(int where);                                    // net_graph_build's step, in words
int demo_serve(const char *uid, const char *folder);                 // serve.c
int serve_check(const char *uid, int nets, char **id);              // selfcheck.c
