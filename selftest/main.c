// SPDX-License-Identifier: GPL-3.0-or-later
// Thor NPU self-test:   thor-npu-test <folder with libthorflow_skel.so> [Lossless.dll or -] [picture.png] [frame|tensor]
// It answers two questions apart, because they are apart on a partly good chip: can this NPU do frame generation, and is any other part of it faulty?
#include <stdio.h>
#include <string.h>
#include "selftest.h"

int main(int n, char **a)
{
    if (n < 2) { printf("thor-npu-test <folder with libthorflow_skel.so> [Lossless.dll or -] [picture.png] [frame|tensor]\n"); return 2; }
    const char *dll = n > 2 && strcmp(a[2], "-") ? a[2] : NULL, *picture = n > 3 && strcmp(a[3], "-") ? a[3] : NULL, *only = n > 4 ? a[4] : "";
    setvbuf(stdout, NULL, _IOLBF, 0);
    int frame = TEST_SKIPPED, tensor = TEST_SKIPPED;
    if (strcmp(only, "tensor")) { printf("1. Frame generation (the vector unit)\n"); frame = test_frame(a[1], dll, picture); }
    if (strcmp(only, "frame")) { printf("2. AI models (the tensor unit; frame generation does not use it)\n"); tensor = test_tensor_unit(); }
    static const char *F[] = {"WORKS on this NPU", "does NOT work properly on this NPU", "was not tested (the reason is above)"};
    static const char *T[] = {"no fault found", "FAULTY on this chip: AI models can give slightly wrong results", "not tested (the reason is above)"};
    printf("\nANSWER\n  Frame generation %s.\n  Tensor unit: %s.\n", F[frame], T[tensor]);
    return frame == TEST_FAULT || tensor == TEST_FAULT;
}
