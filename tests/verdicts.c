// SPDX-License-Identifier: GPL-3.0-or-later
// Host-only substitutes exercise the production supervisor and summary, including a crashed child.
#include <assert.h>
#include <signal.h>
#include <stdlib.h>
#include "selftest.h"

int test_exact(const char *dir) { (void)dir; return TEST_OK; }
int test_frame(const char *dir, const char *dll, const char *picture)
{
    (void)dir; (void)picture;
    if (getenv("CRASH")) raise(SIGALRM);
    if (getenv("TIMEOUT")) return TEST_INCOMPLETE;
    return dll ? TEST_OK : TEST_SKIPPED;
}
int test_tensor_unit(const char *dir)
{
    (void)dir;
    int bad = getenv("BAD") != NULL, complete = getenv("PARTIAL") == NULL;
    assert(tensor_verdict(0, 0) == TEST_INCOMPLETE);
    assert(tensor_verdict(1, 0) == TEST_FAULT);
    return tensor_verdict(bad, complete);
}
