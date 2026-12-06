// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
// Only measured discrepancies are faults. An execution failure cannot establish a hardware defect.
enum { TEST_OK = 0, TEST_FAULT, TEST_SKIPPED, TEST_INCOMPLETE };
static inline int tensor_verdict(int mismatched, int complete)
{
    return mismatched ? TEST_FAULT : complete ? TEST_OK : TEST_INCOMPLETE;
}
int test_exact(const char *folder);                                      // exact.c
int test_tensor_unit(const char *folder);                                        // tensor_unit.c
int test_frame(const char *dir, const char *dll, const char *picture);   // frame.c: dll NULL: none given
