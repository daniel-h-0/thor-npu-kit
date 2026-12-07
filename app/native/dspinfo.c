// SPDX-License-Identifier: GPL-3.0-or-later
// What a device's compute DSP says about itself, asked the way any app may ask it: FastRPC's capability query (remote_handle_control with
// DSPRPC_GET_DSP_INFO) through the vendor's libcdsprpc.so. It reads only: it loads nothing onto the DSP, starts no process there of its own
// and changes nothing. To answer, the library and the kernel may call the DSP (and may keep its answers), so whether the query is safe
// against a compute DSP that is switched off is not known; the app asks only where that cannot be the case (MainActivity.probeBlocked).
// The request and attribute numbers are those of Qualcomm's open-source FastRPC (github.com/quic/fastrpc, inc/remote.h, BSD-3-Clause):
// request 2, attributes 0 to 11 and 14. Nothing of Qualcomm's is in this file. On the AYN Thor an ordinary app's process asked indexes 0 to
// 10 and got every answer, with SELinux enforcing as well as permissive (2026-12-03; the library itself answers DOMAIN_SUPPORT 0 there).
// The app's own tab (0.5.0, 2026-12-07, permissive) got the same answers and indexes 11 and 14 refused (AEE_EBADPARM, 14): 11 after 525 us,
// like the DSP's answers, 14 after 24 us, as quick as DOMAIN_SUPPORT, so possibly by the library without asking the DSP.
//
// The app runs it in a process of its own (ProbeService, ":probe"), so that a vendor library that misbehaves takes only that process down.
// Built two ways: as the app's libthornpu_probe.so (JNI, app/build.ps1), and with -DDSPINFO_MAIN as a command-line tool for the offline tests
// (tests/test_dspinfo_native.py), which load stand-in libraries in place of the vendor's.
//
// The answer, one item a line (DspInfo.java reads it):
//   library <name>: loaded | not loaded: <why>
//   symbol remote_handle_control: found | missing
//   attr <index> <name>: rc <n> value <unsigned> us <microseconds>
#include <dlfcn.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

enum { DSPRPC_GET_DSP_INFO = 2 };
struct remote_dsp_capability { uint32_t domain, attribute_ID, capability; };

static const struct { int index; const char *name; } ATTR[] = {
    {0, "DOMAIN_SUPPORT"}, {1, "UNSIGNED_PD_SUPPORT"}, {2, "HVX_SUPPORT_64B"}, {3, "HVX_SUPPORT_128B"}, {4, "VTCM_PAGE"}, {5, "VTCM_COUNT"},
    {6, "ARCH_VER"}, {7, "HMX_SUPPORT_DEPTH"}, {8, "HMX_SUPPORT_SPATIAL"}, {9, "ASYNC_FASTRPC_SUPPORT"}, {10, "STATUS_NOTIFICATION_SUPPORT"},
    {11, "MCID_MULTICAST"}, {14, "DSP_IMAGE_CONFIG"},
};

static void add(char *out, size_t n, size_t *at, const char *fmt, ...) {
    if (*at >= n) return;
    va_list ap;
    va_start(ap, fmt);
    int w = vsnprintf(out + *at, n - *at, fmt, ap);
    va_end(ap);
    if (w > 0) *at += (size_t)w < n - *at ? (size_t)w : n - *at - 1;
}

// Asks the DSP of `domain` (3: the compute DSP) through the library `lib` (normally "libcdsprpc.so"). Returns 0 once the library and its
// entry point were found (each answer then has its own rc), 1 if not.
int dspinfo_query(const char *lib, int domain, char *out, size_t n) {
    size_t at = 0;
    out[0] = 0;
    void *h = dlopen(lib, RTLD_NOW | RTLD_LOCAL);   // (never closed: a vendor library may not expect it, and the process ends soon after)
    if (!h) {
        const char *why = dlerror();
        add(out, n, &at, "library %s: not loaded: %s\n", lib, why ? why : "(no reason given)");
        return 1;
    }
    add(out, n, &at, "library %s: loaded\n", lib);
    int (*control)(uint32_t, void *, uint32_t) = (int (*)(uint32_t, void *, uint32_t))dlsym(h, "remote_handle_control");
    if (!control) {
        add(out, n, &at, "symbol remote_handle_control: missing\n");
        return 1;
    }
    add(out, n, &at, "symbol remote_handle_control: found\n");
    for (size_t i = 0; i < sizeof ATTR / sizeof ATTR[0]; i++) {
        struct remote_dsp_capability cap = {(uint32_t)domain, (uint32_t)ATTR[i].index, 0};
        struct timespec t0, t1;
        clock_gettime(CLOCK_MONOTONIC, &t0);
        int rc = control(DSPRPC_GET_DSP_INFO, &cap, sizeof cap);
        clock_gettime(CLOCK_MONOTONIC, &t1);
        long us = (long)((t1.tv_sec - t0.tv_sec) * 1000000L + (t1.tv_nsec - t0.tv_nsec) / 1000L);
        add(out, n, &at, "attr %d %s: rc %d value %u us %ld\n", ATTR[i].index, ATTR[i].name, rc, rc ? 0u : cap.capability, us);
    }
    return 0;
}

#ifdef DSPINFO_MAIN
int main(int argc, char **argv) {
    char out[4096];
    int r = dspinfo_query(argc > 1 ? argv[1] : "libcdsprpc.so", argc > 2 ? (int)strtol(argv[2], NULL, 10) : 3, out, sizeof out);
    fputs(out, stdout);
    return r;
}
#else
#include <jni.h>

JNIEXPORT jstring JNICALL Java_thornpu_app_ProbeService_dspInfo(JNIEnv *env, jclass cls, jstring lib, jint domain) {
    (void)cls;
    const char *name = (*env)->GetStringUTFChars(env, lib, NULL);
    if (!name) return NULL;
    char out[4096];
    dspinfo_query(name, (int)domain, out, sizeof out);
    (*env)->ReleaseStringUTFChars(env, lib, name);
    return (*env)->NewStringUTF(env, out);
}
#endif
