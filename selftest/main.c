// SPDX-License-Identifier: GPL-3.0-or-later
// Thor NPU self-test:   thor-npu-test <folder with libthorflow_skel.so> [Lossless.dll or -] [picture.png or -] [exact|frame|tensor]
// It keeps apart the NPU units independently: the vector unit that frame generation uses, and the tensor unit that AI models use.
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

    // The answer and the exit code are about frame generation, the kit's purpose: 0 its parts passed, 1 a wrong result in them, 2 something it
    // needs could not be fully tested. Frame generation uses the vector unit alone, so the tensor unit (AI models only) has its own line and
    // never sets the combined exit code; other chips may have an intact tensor unit or arbitrary faults. Only "tensor" alone sets the code.
    static const char *T[] = {"no fault found in the tensor unit", "a fault in the tensor unit: AI model outputs may be wrong",
                              "not tested (see above)", "only partly tested (see above)"};
    const int wrong = x == TEST_FAULT || f == TEST_FAULT;
    const char *summary = wrong ? "does NOT work properly on this NPU (a wrong result above)"
        : f == TEST_OK && x == TEST_OK ? "WORKS on this NPU"
        : f == TEST_INCOMPLETE || x == TEST_INCOMPLETE ? "not fully tested (see above)"
        : f == TEST_OK ? "works in the picture test, but the exact test did not run (see above)"
        : x == TEST_OK && !DLL ? "the parts it uses are exact (add your Lossless.dll to see it work)"
        : x == TEST_OK ? "the parts it uses are exact, but the picture test did not run (see above)" : "not tested (see above)";
    printf("\nANSWER\n  Frame generation: %s\n  AI models:        %s\n", summary, T[t]);
    if (wrong) return 1;
    if (*only) {
        const int r = !strcmp(only, "exact") ? x : !strcmp(only, "frame") ? f : !strcmp(only, "tensor") ? t : TEST_SKIPPED;
        return r == TEST_OK ? 0 : r == TEST_FAULT ? 1 : 2;
    }
    return x != TEST_OK || (DLL && f != TEST_OK) ? 2 : 0;
}
