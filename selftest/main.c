// SPDX-License-Identifier: GPL-3.0-or-later
// Thor NPU self-test:   thor-npu-test <folder with libthorflow_skel.so> [Lossless.dll or -] [picture.png or -] [exact|frame|tensor]
// It keeps apart what is apart on a partly good chip: the units that frame generation uses, and the one it does not.
#include <errno.h>
#include <signal.h>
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
    while (waitpid(pid, &st, 0) < 0) {
        if (errno == EINTR) continue;
        printf("  incomplete: wait failed (%s)\n", strerror(errno));
        return TEST_INCOMPLETE;
    }
    if (WIFEXITED(st)) return WEXITSTATUS(st) <= TEST_INCOMPLETE ? WEXITSTATUS(st) : TEST_INCOMPLETE;
    printf("  FAILED: %s\n", WTERMSIG(st) == SIGALRM ? "no end in sight" : strsignal(WTERMSIG(st)));
    return TEST_INCOMPLETE;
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

    static const char *T[] = {"all four tested widths matched", "tensor mismatches detected (see widths above)",
                              "not tested (see above)", "incomplete coverage (see above)"};
    int mismatch = x == TEST_FAULT || f == TEST_FAULT;
    const char *summary = mismatch ? "does NOT match the reference or repeatability criteria"
        : f == TEST_INCOMPLETE ? "incomplete (see picture and timing results above)"
        : f == TEST_OK && x == TEST_OK ? "WORKS for the test scene (see timings separately)"
        : f == TEST_OK ? "picture passed, vector checks incomplete"
        : x == TEST_OK && !DLL ? "vector checks passed (add Lossless.dll for the picture test)"
        : x == TEST_OK ? "vector checks passed, picture not tested (see above)" : "not tested (see above)";
    printf("\nANSWER\n  Frame generation: %s\n  AI models:        %s\n", summary, T[t]);
    if (mismatch || t == TEST_FAULT) return 1;
    if (*only) return (!strcmp(only, "exact") ? x : !strcmp(only, "frame") ? f : !strcmp(only, "tensor") ? t : TEST_SKIPPED) == TEST_OK ? 0 : 2;
    return x != TEST_OK || t != TEST_OK || (DLL && f != TEST_OK) || f == TEST_INCOMPLETE ? 2 : 0;
}
