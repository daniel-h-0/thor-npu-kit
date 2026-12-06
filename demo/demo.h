// SPDX-License-Identifier: GPL-3.0-or-later
// Thor NPU demo: the app's live demos of the NPU (frame generation and a 2x upscaling network), and the command-line check of the upscaler.
#pragma once
#include <stddef.h>

char *demo_read_text(const char *path, size_t limit);   // the file as a string, or NULL (errno)
// The system's QNN (2022) knows the chip only by its phone number, 519 (SM8550); the Thor's says 603 (QCS8550, the same NPU). This process gets a
// view of the system in which that one file reads 519, as selftest/tensor_unit.c does. Root only; changes nothing outside this process. 0: done
// or not needed.
int demo_soc_view(const char *folder);

#include <stdint.h>
int upscale_check(const char *folder, const char *file, int runs, int encoding);   // check.c (encoding: net.h NET_ENC_*)
int upscale_probe(const char *folder, const char *file);              // check.c
double demo_psnr(const uint8_t *a, const uint8_t *b, size_t n);      // dB (99: the same)
void demo_bilinear2x(const uint8_t *y, uint8_t *y2);                 // 960x540 brightness -> 1920x1080 (texture filtering, edges held)
const char *demo_step(int where);                                    // net_graph_build's step, in words
int demo_serve(const char *uid, const char *folder);                 // serve.c
int serve_check(const char *uid, int nets, char **id);              // selfcheck.c
