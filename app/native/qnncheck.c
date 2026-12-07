// SPDX-License-Identifier: GPL-3.0-or-later
// QNN in this app: the demos' helper's own upscaler check (demo/check.c's upscale_check, with demo/net.c, both unchanged) run in the app's
// own process, without root, on Qualcomm's QNN runtime as the app carries it. libQnnHtp.so, libQnnHtpPrepare.so and libQnnHtpV73Stub.so are
// in the app's native library folder (the APK's lib/arm64-v8a, extracted at install); the V73 skel is in the app's work folder, which
// ADSP_LIBRARY_PATH names first. That is the way the workspace's app-load test ran QNN in an ordinary app on the Thor (2026-12-07).
// For each network it draws the demo's scene, checks every layer against the reference, times QNN's execute (the mean of 29 runs after the
// first) and writes the answer, and the input beside it, for a byte comparison with the root helper's run of the same check
// (thor-npu-demo upscale-check <folder> <network file> 30 0 <answer file>).
// It puts code on the compute DSP (QNN's skel and the networks), so the app runs it on a tap, in a process of its own (ProbeService,
// ":probe"), on the Thor only, with its NPU on and nothing else at work (MainActivity.probeBlocked).
//
// The text (QnnCheck.java reads it): "skel folder: <folder>", then check.c's lines for each network, each ending with its "RESULT ..." line,
// then "QNN-CHECK <ok> of <networks> ok".
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "demo.h"
#include "net.h"

// The networks the app carries (demo/nets/<id>.net), in the order the check runs them
static const char *const NETS[] = {"artcnn-c4f16", "fsrcnnx-16-0-4-1"};
enum { NETS_N = (int)(sizeof NETS / sizeof NETS[0]), RUNS = 30, TEXT_MAX = 1 << 16 };

char *demo_read_text(const char *path, size_t limit)   // (as demo/main.c, which this library does not carry)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    char *s = malloc(limit + 1);
    size_t n = s ? fread(s, 1, limit + 1, f) : 0;
    fclose(f);
    if (!s || n > limit) { free(s); errno = EFBIG; return NULL; }
    s[n] = 0;
    return s;
}

// The file as printable text (anything else, from QNN's own messages, becomes '?'): its first TEXT_MAX bytes, and its last line if they
// do not reach it (the QNN-CHECK line), with "(cut)" between. NULL with errno if it cannot be read.
static char *plain_text(const char *path)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    char *s = malloc(TEXT_MAX + 256);
    if (!s) { fclose(f); return NULL; }
    size_t n = fread(s, 1, TEXT_MAX, f);
    if (n == TEXT_MAX && fgetc(f) != EOF && !fseek(f, -200, SEEK_END)) {
        char tail[201];
        size_t t = fread(tail, 1, 200, f);
        tail[t] = 0;
        const char *last = t && tail[t - 1] == '\n' ? tail + t - 1 : tail + t;
        while (last > tail && last[-1] != '\n') last--;
        n += (size_t)snprintf(s + n, 256, "\n(cut)\n%s", last);
    }
    fclose(f);
    s[n] = 0;
    for (size_t i = 0; i < n; i++)
        if ((s[i] < 0x20 || s[i] > 0x7e) && s[i] != '\n' && s[i] != '\t') s[i] = '?';
    return s;
}

// Runs the check for every network with stdout in <out>/qnn-check.txt (check.c and QNN's own messages print there), and returns that text
// (free it), or NULL with errno.
char *qnn_check(const char *libdir, const char *work, const char *out)
{
    char log[512], path[512], answer[512];
    if ((size_t)snprintf(log, sizeof log, "%s/qnn-check.txt", out) >= sizeof log) { errno = ENAMETOOLONG; return NULL; }
    const char *vendor = ";/vendor/dsp/cdsp;/vendor/lib/rfsa/adsp;/dsp";
    char *dsp = malloc(strlen(work) + strlen(vendor) + 1);
    if (!dsp) return NULL;
    strcpy(dsp, work);
    strcat(dsp, vendor);
    setenv("ADSP_LIBRARY_PATH", dsp, 1);   // (the skel: the app's work folder first, then the vendor's)
    setenv("DSP_LIBRARY_PATH", dsp, 1);
    free(dsp);

    fflush(stdout);
    const int saved = dup(1), fd = open(log, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0600);
    if (saved < 0 || fd < 0 || dup2(fd, 1) < 0) {
        const int e = errno;
        if (saved >= 0) close(saved);
        if (fd >= 0) close(fd);
        errno = e;
        return NULL;
    }
    close(fd);
    setvbuf(stdout, NULL, _IOLBF, 0);
    printf("skel folder: %s\n", work);
    int ok = 0;
    for (int i = 0; i < NETS_N; i++) {
        snprintf(path, sizeof path, "%s/%s.net", work, NETS[i]);
        snprintf(answer, sizeof answer, "%s/%s.answer", out, NETS[i]);
        unlink(answer);
        ok += upscale_check(libdir, path, RUNS, NET_ENC_FILE, answer) == 0;
        fflush(stdout);
    }
    printf("QNN-CHECK %d of %d ok\n", ok, NETS_N);
    fflush(stdout);
    dup2(saved, 1);
    close(saved);
    return plain_text(log);
}

#ifdef QNNCHECK_MAIN
// qnncheck <runtime folder> <work folder> <out folder>: the same from a shell (for a check by hand; the app uses the JNI entry below)
int main(int argc, char **argv)
{
    if (argc != 4) { fprintf(stderr, "qnncheck <runtime folder> <work folder> <out folder>\n"); return 2; }
    char *t = qnn_check(argv[1], argv[2], argv[3]);
    if (!t) { perror("qnncheck"); return 2; }
    fputs(t, stdout);
    char all[64];
    snprintf(all, sizeof all, "QNN-CHECK %d of %d ok", NETS_N, NETS_N);
    const int ok = strstr(t, all) != NULL;
    free(t);
    return ok ? 0 : 1;
}
#else
#include <jni.h>

JNIEXPORT jstring JNICALL Java_thornpu_app_ProbeService_qnnCheck(JNIEnv *env, jclass cls, jstring libdir, jstring work, jstring out)
{
    (void)cls;
    const char *l = (*env)->GetStringUTFChars(env, libdir, NULL), *w = (*env)->GetStringUTFChars(env, work, NULL),
               *o = (*env)->GetStringUTFChars(env, out, NULL);
    char *t = l && w && o ? qnn_check(l, w, o) : NULL;
    char why[160];
    if (!t) snprintf(why, sizeof why, "QNN-CHECK not run: %s\n", strerror(errno));
    if (l) (*env)->ReleaseStringUTFChars(env, libdir, l);
    if (w) (*env)->ReleaseStringUTFChars(env, work, w);
    if (o) (*env)->ReleaseStringUTFChars(env, out, o);
    jstring r = (*env)->NewStringUTF(env, t ? t : why);
    free(t);
    return r;
}
#endif
