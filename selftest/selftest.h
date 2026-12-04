// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
enum { TEST_OK = 0, TEST_FAULT, TEST_SKIPPED };   // SKIPPED: could not be tested, which says nothing about the chip
int test_tensor_unit(void);                                        // tensor_unit.c
int test_frame(const char *dir, const char *dll, const char *picture);   // frame.c: dll NULL: none given
