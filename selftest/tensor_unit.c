// SPDX-License-Identifier: GPL-3.0-or-later
// The tensor unit (the part of the NPU that multiplies matrices for AI models), byte by byte.
// Three 3x3 convolutions in which every output byte is a plain copy of one input byte: of another channel and of a neighbouring pixel. There is nothing to round, so
// exactly one answer is right, and every other one is the chip's doing. Each layer is compared with what it really got from the layer before, so a fault is counted
// where it happens. Frame generation does not use this unit (the vector unit does that work: frame.c).
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <sched.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/wait.h>
#include <unistd.h>
#include <zlib.h>

#include "qnn_abi.h"
#include "selftest.h"

enum { H = 256, W = 256, LAYERS = 3, CASES = 9, REPEATS = 2 };
static size_t T;   // the size of one tensor structure in the QNN found
static const qnn_functions *F;

static void on_log(const char *fmt, uint32_t level, uint64_t t, va_list a) { (void)t; fprintf(stderr, "  qnn[%u] ", level); vfprintf(stderr, fmt, a); fputc('\n', stderr); }

static qnn_tensor tensor(const char *name, uint32_t type, uint32_t data_type, uint32_t rank, uint32_t *dims, void *data, uint32_t bytes)
{
    qnn_tensor t = {.version = 1, .name = name, .type = type, .data_type = data_type, .rank = rank, .dims = dims, .data = data, .bytes = bytes};
    if (data_type == QNN_U32) t.q.defined = t.q.encoding = QNN_UNDEFINED;
    else { t.q.defined = 1; t.q.u.so.scale = 1.f; }
    return t;
}
static void copy_weights(uint8_t *w, int layer, int c)   // output channel o copies input channel `from` at tap (ky, kx)
{
    static const int A[3] = {5, 11, 23}, B[3] = {3, 17, 9};
    memset(w, 0, (size_t)9 * c * c);
    for (int o = 0; o < c; o++) {
        int from = (A[layer] * o + B[layer]) % c, ky = (5 * o + layer) % 3, kx = (7 * o + 2 * layer) % 3;
        w[((ky * 3 + kx) * c + from) * c + o] = 1;
    }
}
static void right_answer(const uint8_t *in, uint8_t *out, int layer, int c)
{
    static const int A[3] = {5, 11, 23}, B[3] = {3, 17, 9};
    for (int o = 0; o < c; o++) {
        int from = (A[layer] * o + B[layer]) % c, dy = (5 * o + layer) % 3 - 1, dx = (7 * o + 2 * layer) % 3 - 1;
        for (int y = 0; y < H; y++)
            for (int x = 0; x < W; x++) {
                int sy = y + dy, sx = x + dx;
                out[(y * W + x) * c + o] = sy < 0 || sx < 0 || sy >= H || sx >= W ? 0 : in[(sy * W + sx) * c + from];
            }
    }
}
static void picture(uint8_t *p, size_t n, int k)
{
    uint32_t s = 20261204u + (uint32_t)k;
    for (size_t i = 0; i < n; i++) {
        if (k < 3) { s ^= s << 13; s ^= s >> 17; s ^= s << 5; p[i] = (uint8_t)(s >> 11); }
        else p[i] = k == 3 ? 0 : k == 4 ? 0xff : k == 5 ? 0xaa : k == 6 ? 0x55 : k == 7 ? (uint8_t)(i % 251) : (uint8_t)(1u << (i % 8));
    }
}

typedef struct { int rc, where; uint64_t checked, wrong; uint32_t differ; uint32_t lane[LAYERS][64][8][8]; uint32_t pair_and[28], pair_or[28]; } result;

static int fail(result *r, int where, qnn_rc rc) { r->where = where; r->rc = (int)(rc & 0xffff) ? (int)(rc & 0xffff) : -1; return -1; }

static int run(int c, result *r)
{
    qnn_handle log = NULL, backend = NULL, context = NULL, graph = NULL;
    qnn_rc rc;
    if (getenv("NPU_TEST_DEBUG")) F->log_create(on_log, atoi(getenv("NPU_TEST_DEBUG")), &log);
    if ((rc = F->backend_create(log, NULL, &backend))) return fail(r, 1, rc);
    if ((rc = F->context_create(backend, NULL, NULL, &context))) return fail(r, 2, rc);
    if ((rc = F->graph_create(context, "copy", NULL, &graph))) return fail(r, 3, rc);

    uint32_t dims[4] = {1, H, W, (uint32_t)c}, wdims[4] = {3, 3, (uint32_t)c, (uint32_t)c}, bdims[1] = {(uint32_t)c}, two[1] = {2}, pads[2] = {2, 2};
    static uint32_t ones[2] = {1, 1}, pad[4] = {1, 1, 1, 1};
    static const char *OUT[LAYERS] = {"layer1", "layer2", "layer3"}, *WN[LAYERS] = {"w1", "w2", "w3"}, *BN[LAYERS] = {"b1", "b2", "b3"}, *NN[LAYERS] = {"conv1", "conv2", "conv3"};
    static const char *PN[LAYERS] = {"p1", "p2", "p3"}, *SN[LAYERS] = {"s1", "s2", "s3"};
    const size_t n = (size_t)H * W * c;
    uint8_t *in = malloc(n), *got[LAYERS], *want = malloc(n);
    int32_t *bias = calloc((size_t)c, 4);
    qnn_tensor tin = tensor("in", QNN_APP_WRITE, QNN_U8Q, 4, dims, NULL, 0), tout[LAYERS];
    if ((rc = F->tensor_create_graph(graph, &tin))) return fail(r, 4, rc);
    for (int l = 0; l < LAYERS; l++) {
        uint8_t *w = malloc((size_t)9 * c * c);
        copy_weights(w, l, c);
        got[l] = malloc(n);
        tout[l] = tensor(OUT[l], QNN_APP_READ, QNN_U8Q, 4, dims, NULL, 0);
        qnn_tensor t[4] = {tensor(WN[l], QNN_STATIC, QNN_U8Q, 4, wdims, w, 9u * (uint32_t)(c * c)), tensor(BN[l], QNN_STATIC, QNN_S32Q, 1, bdims, bias, 4u * (uint32_t)c),
                           tensor(SN[l], QNN_STATIC, QNN_U32, 1, two, ones, 8), tensor(PN[l], QNN_STATIC, QNN_U32, 2, pads, pad, 16)};
        for (int i = 0; i < 4; i++) if ((rc = F->tensor_create_graph(graph, &t[i]))) return fail(r, 5, rc);
        if ((rc = F->tensor_create_graph(graph, &tout[l]))) return fail(r, 6, rc);
        // arrays of tensors and parameters, at the distance this QNN has
        uint8_t ins[3 * sizeof(qnn_tensor)] = {0}, outs[sizeof(qnn_tensor)] = {0}, params[2 * sizeof(qnn_param)] = {0};
        memcpy(ins, l ? &tout[l - 1] : &tin, T); memcpy(ins + T, &t[0], T); memcpy(ins + 2 * T, &t[1], T); memcpy(outs, &tout[l], T);
        static const char *PNAME[2] = {"stride", "pad_amount"};   // (the 2022 version cannot build the layer when dilation and group are given too, at their defaults)
        for (int i = 0; i < 2; i++) {
            qnn_param p = {.type = 1, .name = PNAME[i]};
            memcpy(&p.u.tensor, &t[2 + i], T);
            memcpy(params + (size_t)i * QNN_PARAM_SIZE(T), &p, QNN_PARAM_SIZE(T));
        }
        qnn_op op = {.version = 1, .name = NN[l], .package = "qti.aisw", .op = "Conv2d", .nparams = 2, .params = params, .nin = 3, .in = ins, .nout = 1, .out = outs};
        if ((rc = F->graph_add_node(graph, op))) return fail(r, 7, rc);
    }
    if ((rc = F->graph_finalize(graph, NULL, NULL))) return fail(r, 8, rc);

    uint8_t outs[LAYERS * sizeof(qnn_tensor)];
    tin.data = in; tin.bytes = (uint32_t)n;
    for (int l = 0; l < LAYERS; l++) { tout[l].data = got[l]; tout[l].bytes = (uint32_t)n; memcpy(outs + (size_t)l * T, &tout[l], T); }
    uint32_t sum[CASES][LAYERS] = {{0}};
    for (int rep = 0; rep < REPEATS; rep++)
        for (int k = 0; k < CASES; k++) {
            picture(in, n, k);
            if ((rc = F->graph_execute(graph, &tin, 1, outs, LAYERS, NULL, NULL))) return fail(r, 9, rc);
            for (int l = 0; l < LAYERS; l++) {
                const uint32_t h = (uint32_t)crc32(0, got[l], (uInt)n);
                if (!rep) sum[k][l] = h;
                else if (h != sum[k][l]) r->differ++;
                right_answer(l ? got[l - 1] : in, want, l, c);
                r->checked += n;
                if (!memcmp(got[l], want, n)) continue;
                for (size_t i = 0; i < n; i++) {
                    if (got[l][i] == want[i]) continue;
                    r->wrong++;
                    r->lane[l][i % c][i / c % W % 8][i / c / W % 8]++;
                    for (int a = 0, p = 0; a < 8; a++)   // two bits that pull each other down (both become their AND) or up (OR)?
                        for (int b = a + 1; b < 8; b++, p++) {
                            uint8_t m = (uint8_t)(1 << a | 1 << b), both = (want[i] & m) == m, any = (want[i] & m) != 0;
                            r->pair_and[p] += got[l][i] == (uint8_t)((want[i] & ~m) | (both ? m : 0));
                            r->pair_or[p] += got[l][i] == (uint8_t)((want[i] & ~m) | (any ? m : 0));
                        }
                }
            }
        }
    F->context_free(context, NULL);
    F->backend_free(backend);
    return 0;
}

static const char *STEP[] = {"", "starting it", "opening the NPU", "making a network", "describing its input", "describing its weights", "describing its output", "adding a layer", "preparing the network", "running it"};

// The QNN in the Thor's system is from 2022 and knows the chip only by its phone number, 519 (SM8550); the Thor's says 603 (QCS8550, the same NPU), and it stops at "Unknown SoC".
// So this process, and nothing else, gets a view of the system in which that one file reads 519. It needs root, changes nothing and ends with the process.
static int name_the_chip(const char *folder)
{
    static const char *ID = "/sys/devices/soc0/soc_id";
    char id[16] = "", file[512];
    FILE *f = fopen(ID, "r");
    if (f) { if (!fgets(id, sizeof id, f)) id[0] = 0; fclose(f); }
    if (atoi(id) != 603 && atoi(id) != 604) return 0;
    snprintf(file, sizeof file, "%s/soc_id", folder);
    if (!(f = fopen(file, "w"))) return -1;
    fputs("519\n", f); fclose(f);
    if (unshare(CLONE_NEWNS) || mount("none", "/", NULL, MS_REC | MS_PRIVATE, NULL)) return -1;   // (private first: what follows must not reach the others' view)
    return mount(file, ID, NULL, MS_BIND, NULL);
}

// In a process of its own: a crash or a hang there is an answer too. 0: the result is complete
static int in_child(const char *folder, const char *lib, int c, size_t size, result *r, int *signal)
{
    int p[2];
    memset(r, 0, sizeof *r); *signal = 0;
    if (pipe(p)) return -1;
    fflush(stdout);
    pid_t pid = fork();
    if (pid < 0) { close(p[0]); close(p[1]); return -1; }
    if (!pid) {
        close(p[0]); alarm(90);
        if (!freopen("/dev/null", "w", stdout)) _exit(1);   // (QNN writes lines of its own to the output)
        if (name_the_chip(folder)) fprintf(stderr, "  (the chip could not be named for the old QNN: %s)\n", strerror(errno));
        const qnn_provider **list = NULL; uint32_t n = 0;
        void *h = dlopen(lib, RTLD_NOW);
        qnn_get_providers get = h ? (qnn_get_providers)dlsym(h, "QnnInterface_getProviders") : NULL;
        if (!get || get(&list, &n) || !n) { if (getenv("NPU_TEST_DEBUG")) fprintf(stderr, "%s\n", dlerror()); fail(r, 0, 0); }
        else { static qnn_functions f; f = qnn_functions_of(list[0]); F = &f; T = size; run(c, r); }
        for (size_t at = 0; at < sizeof *r;) { ssize_t k = write(p[1], (char *)r + at, sizeof *r - at); if (k <= 0) break; at += (size_t)k; }
        _exit(0);
    }
    close(p[1]);
    size_t at = 0;
    for (ssize_t k; at < sizeof *r && (k = read(p[0], (char *)r + at, sizeof *r - at)) > 0;) at += (size_t)k;
    close(p[0]);
    int st = 0;
    while (waitpid(pid, &st, 0) < 0) if (errno != EINTR) return -1;
    if (at == sizeof *r && WIFEXITED(st) && !WEXITSTATUS(st)) return 0;
    *signal = WIFSIGNALED(st) ? WTERMSIG(st) : -1;
    return -1;
}

int test_tensor_unit(const char *folder)
{
    static const char *LIB = "libQnnHtp.so";
    void *h = dlopen(LIB, RTLD_NOW);
    qnn_get_providers get = h ? (qnn_get_providers)dlsym(h, "QnnInterface_getProviders") : NULL;
    const qnn_provider **list = NULL; uint32_t n = 0;
    if (!get || get(&list, &n) || !n) { printf("  not tested: this firmware has no usable QNN (%s)\n", h ? "no interface" : dlerror()); return TEST_SKIPPED; }
    const uint32_t minor = list[0]->core[1];
    const char *id = "?";
    if (list[0]->core[0] != 2) { printf("  not tested: unknown QNN interface\n"); return TEST_SKIPPED; }
    qnn_functions f = qnn_functions_of(list[0]);
    if (f.backend_build_id) f.backend_build_id(&id);
    printf("  with the system's own QNN, interface %u.%u.%u, %s\n", list[0]->core[0], minor, list[0]->core[2], id);

    static const int WIDTHS[] = {8, 16, 24, 32};
    size_t size = minor < 14 ? QNN_TENSOR_SIZE_1 : QNN_TENSOR_SIZE_2;
    static result r;
    int bad = 0, sure = 0, complete = 1;
    for (unsigned i = 0; i < sizeof WIDTHS / sizeof *WIDTHS; i++) {
        int c = WIDTHS[i], sig, e = in_child(folder, LIB, c, size, &r, &sig);
        if (!sure && (e || r.rc)) {   // (the other size of the tensor structure, once)
            size_t other = size == QNN_TENSOR_SIZE_1 ? QNN_TENSOR_SIZE_2 : QNN_TENSOR_SIZE_1;
            static result r2; int sig2;
            if (!in_child(folder, LIB, c, other, &r2, &sig2) && !r2.rc) { r = r2; e = 0; size = other; }
        }
        if (e || r.rc) {
            if (e) printf("  %2d channels: the test ended by itself (signal %d)\n", c, sig);
            else printf("  %2d channels: not possible, %s failed (error %d)\n", c, STEP[r.where], r.rc);
            if (!sure) return TEST_INCOMPLETE;
            complete = 0;
            continue;
        }
        sure = 1;
        if (!r.wrong) { printf("  %2d channels: exact, all %.1f million values\n", c, (double)r.checked / 1e6); continue; }
        bad = 1;
        printf("  %2d channels: %llu of %.1f million values WRONG (1 in %llu)\n", c, (unsigned long long)r.wrong, (double)r.checked / 1e6, (unsigned long long)(r.checked / r.wrong));
        int places = 0;
        for (int l = 0; l < LAYERS; l++)
            for (int ch = 0; ch < c; ch++) for (int x = 0; x < 8; x++) for (int y = 0; y < 8; y++) if (r.lane[l][ch][x][y]) {
                if (places++ < 12) printf("      layer %d: channel %d, column %d and row %d of every 8x8 block: %u times\n", l + 1, ch, x, y, r.lane[l][ch][x][y]);
            }
        const int total = LAYERS * c * 64;
        printf("      %d of %d places are affected%s\n", places, total, places < total ? ", the rest are exact" : "");
        if (r.differ) printf("      repeats: %u of %d outputs differed between runs\n", r.differ, CASES * LAYERS);
        else printf("      repeats: every run gave the same answer\n");
        for (int a = 0, p = 0; a < 8; a++) for (int b = a + 1; b < 8; b++, p++) {
            if (r.pair_and[p] == r.wrong) printf("      every wrong value: bits %d and %d are both switched off when only one of them is set\n", a, b);
            if (r.pair_or[p] == r.wrong) printf("      every wrong value: bits %d and %d are both switched on when only one of them is set\n", a, b);
        }
    }
    return tensor_verdict(bad, complete);
}
