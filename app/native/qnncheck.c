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
static const char *const NETS[] = {"artcnn-c4f16", "fsrcnnx-16-0-4-1", "sesr-m5", "sesr-m7", "sesr-m11", "quicksrnet-small",
                                   "quicksrnet-medium", "quicksrnet-large", "quicksrnet-small-guard", "quicksrnet-medium-guard"};
enum { NETS_N = (int)(sizeof NETS / sizeof NETS[0]), RUNS = 30, TEXT_MAX = 1 << 16, FILE_MAX = 4 << 20 };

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

// The file as printable text (anything else, from QNN's own messages, becomes '?'), its lines in order: every line of the check's own, and
// QNN's own messages (net.c prints them as "  qnn[<level>] ...") only while the text stays within TEXT_MAX. In place of the first one left
// out, a line says how many were (the file keeps them all). So every network's lines reach the app, however many networks it carries, and
// the QNN-CHECK line stays the last. NULL with errno if it cannot be read (or is over FILE_MAX).
static int qnn_line(const char *l) { return !strncmp(l, "  qnn[", 6); }
static char *plain_text(const char *path)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    char *t = malloc(FILE_MAX + 1);
    size_t n = t ? fread(t, 1, FILE_MAX + 1, f) : 0;
    const int bad = !t || ferror(f), big = n > FILE_MAX;
    fclose(f);
    if (bad || big) { free(t); errno = big ? EFBIG : bad && t ? EIO : ENOMEM; return NULL; }
    t[n] = 0;
    for (size_t i = 0; i < n; i++)
        if ((t[i] < 0x20 || t[i] > 0x7e) && t[i] != '\n' && t[i] != '\t') t[i] = '?';

    size_t own = 0, theirs = 0;   // (bytes of the check's own lines; of QNN's lines kept)
    int kept = 0, all = 0;        // (QNN's lines kept, in order, and in the file)
    for (char *l = t; *l;) {
        const char *e = strchr(l, '\n');
        const size_t len = e ? (size_t)(e - l) + 1 : strlen(l);
        if (!qnn_line(l)) own += len;
        l += len;
    }
    const size_t room = own < TEXT_MAX ? TEXT_MAX - own : 0;
    for (char *l = t; *l;) {
        const char *e = strchr(l, '\n');
        const size_t len = e ? (size_t)(e - l) + 1 : strlen(l);
        if (qnn_line(l)) {
            if (kept == all && theirs + len <= room) { theirs += len; kept++; }
            all++;
        }
        l += len;
    }
    char *s = malloc(own + theirs + 128);
    if (!s) { free(t); return NULL; }
    size_t o = 0;
    int q = 0;
    for (char *l = t; *l;) {
        const char *e = strchr(l, '\n');
        const size_t len = e ? (size_t)(e - l) + 1 : strlen(l);
        if (!qnn_line(l) || q < kept) { memcpy(s + o, l, len); o += len; }
        else if (q == kept) o += (size_t)snprintf(s + o, 128, "  (%d more of QNN's own lines are left out here: qnn-check.txt has them all)\n", all - kept);
        if (qnn_line(l)) q++;
        l += len;
    }
    s[o] = 0;
    free(t);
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
// qnncheck <runtime folder> <work folder> <out folder>: the same from a shell (for a check by hand; the app uses the JNI entry below);
// qnncheck --text <file>: the text the app would get of that file
int main(int argc, char **argv)
{
    if (argc == 3 && !strcmp(argv[1], "--text")) {   // (qnncheck --text <file>: the text the app would get of a check's file)
        char *t = plain_text(argv[2]);
        if (!t) { perror("qnncheck"); return 2; }
        fputs(t, stdout);
        free(t);
        return 0;
    }
    if (argc != 4) { fprintf(stderr, "qnncheck <runtime folder> <work folder> <out folder> | --text <file>\n"); return 2; }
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
