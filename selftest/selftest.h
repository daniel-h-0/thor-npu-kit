// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
enum { TEST_OK = 0, TEST_FAULT, TEST_SKIPPED };   // SKIPPED: could not be tested, which says nothing about the chip
int test_exact(const char *folder);                                      // exact.c
int test_tensor_unit(const char *folder);                                        // tensor_unit.c
int test_frame(const char *dir, const char *dll, const char *picture);   // frame.c: dll NULL: none given
