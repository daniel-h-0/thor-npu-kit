// SPDX-License-Identifier: GPL-3.0-or-later
// Thor NPU self-test:   thor-npu-test <folder with libthorflow_skel.so> [Lossless.dll or -] [picture.png or -] [exact|frame|tensor]
// It keeps apart what is apart on a partly good chip: the units that frame generation uses, and the one it does not.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>
#include "selftest.h"

static const char *DIR, *DLL, *PICTURE;
static int exact(void) { return test_exact(DIR); }
static int frame(void) { return test_frame(DIR, DLL, PICTURE); }
static int tensor(void) { return test_tensor_unit(DIR); }

static int apart(const char *title, int (*test)(void), unsigned seconds)   // in a process of its own: a crash or a hang there is an answer too
{
    printf("%s\n", title);
    fflush(stdout);
    pid_t pid = fork();
    if (pid < 0) { printf("  not tested: no process\n"); return TEST_SKIPPED; }
    if (!pid) { alarm(seconds); int r = test(); fflush(stdout); _exit(r); }
    int st = 0;
    waitpid(pid, &st, 0);
    if (WIFEXITED(st)) return WEXITSTATUS(st) <= TEST_SKIPPED ? WEXITSTATUS(st) : TEST_FAULT;
    printf("  FAILED: %s\n", WTERMSIG(st) == SIGALRM ? "no end in sight" : strsignal(WTERMSIG(st)));
    return TEST_FAULT;
}

int main(int n, char **a)
{
    if (n < 2) { printf("thor-npu-test <folder with libthorflow_skel.so> [Lossless.dll or -] [picture.png or -] [exact|frame|tensor]\n"); return 2; }
    DIR = a[1];
    DLL = n > 2 && strcmp(a[2], "-") ? a[2] : NULL;
    PICTURE = n > 3 && strcmp(a[3], "-") ? a[3] : NULL;
    const char *only = n > 4 ? a[4] : "";
    setvbuf(stdout, NULL, _IOLBF, 0);
#define RUN(name, title, seconds) (!*only || !strcmp(only, #name) ? apart(title, name, seconds) : TEST_SKIPPED)
    const int x = RUN(exact, "1. Vector unit and fast memory (what frame generation uses)", 60);
    const int f = RUN(frame, "2. Frame generation itself, with your own Lossless.dll", 120);
    const int t = RUN(tensor, "3. Tensor unit (what AI models use; frame generation does not)", 400);

    static const char *T[] = {"no fault found in the tensor unit", "a fault in the tensor unit: their results can be slightly wrong", "not tested (the reason is above)"};
    printf("\nANSWER\n  Frame generation: %s\n  AI models:        %s\n",
           x == TEST_FAULT || f == TEST_FAULT ? "does NOT work properly on this NPU" : f == TEST_OK ? "WORKS on this NPU"
           : x == TEST_OK ? "the parts it uses are exact (add your Lossless.dll to see it work)" : "not tested (the reason is above)", T[t]);
    return x == TEST_FAULT || f == TEST_FAULT;
}
