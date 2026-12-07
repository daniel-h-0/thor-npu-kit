// SPDX-License-Identifier: GPL-3.0-or-later
// thor-npu-demo upscale-check <runtime folder> <network file> [runs] [encoding]: does Qualcomm's runtime (QAIRT 2.52, in the folder; as root,
// with LD_LIBRARY_PATH and ADSP_LIBRARY_PATH starting with it, as demo.sh starts the helper) run the network, and compute it right? It builds the
// network for 960x540 with every result read back and checks each operation against the reference on the NPU's own inputs (within one level is
// rounding, more is a fault or a different computation), then the network as the demo runs it (the answer alone, through memory the DSP
// shares): QNN's execute time (the figure the workspace's nnupd reports), the copies around it, its repeats, and its picture against the 1080p
// truth, beside a plain bilinear doubling. --out <file> writes the answer (960x540x4) for a byte comparison. The last line starts "RESULT".
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "demo.h"
#include "net.h"
#include "scene.h"

enum { H = SCENE_H / 2, W = SCENE_W / 2 };

static double now_ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (double)t.tv_sec * 1e3 + (double)t.tv_nsec / 1e6; }
double demo_psnr(const uint8_t *a, const uint8_t *b, size_t n)
{
    double e = 0;
    for (size_t i = 0; i < n; i++) { double d = (double)a[i] - b[i]; e += d * d; }
    return e > 0 ? 10 * log10(255. * 255. / (e / (double)n)) : 99;
}
void demo_bilinear2x(const uint8_t *y, uint8_t *y2)   // the plain doubling to compare with (texture filtering, edges held)
{
    for (int oy = 0; oy < 2 * H; oy++)
        for (int ox = 0; ox < 2 * W; ox++) {
            float sx = (ox + .5f) / 2 - .5f, sy = (oy + .5f) / 2 - .5f;
            sx = sx < 0 ? 0 : sx > W - 1 ? W - 1 : sx; sy = sy < 0 ? 0 : sy > H - 1 ? H - 1 : sy;
            int x0 = (int)sx, y0 = (int)sy, x1 = x0 + (x0 < W - 1), y1 = y0 + (y0 < H - 1);
            float fx = sx - x0, fy = sy - y0;
            float v = (y[y0 * W + x0] * (1 - fx) + y[y0 * W + x1] * fx) * (1 - fy) + (y[y1 * W + x0] * (1 - fx) + y[y1 * W + x1] * fx) * fy;
            y2[(size_t)oy * 2 * W + ox] = (uint8_t)(v + .5f);
        }
}
const char *demo_step(int where)
{
    static const char *STEP[] = {"", "starting QNN", "opening the NPU", "making a network", "describing its input", "describing its numbers",
                                 "describing a result", "adding an operation", "preparing the network", "running it", "loading Qualcomm's runtime",
                                 "the performance vote", "sharing memory with the NPU"};
    return where > 0 && where < 13 ? STEP[where] : "memory";
}

int upscale_check(const char *folder, const char *file, int runs, int encoding, const char *out_file)
{
    char why[256] = "";
    net_encoding = encoding;
    net_def d;
    char *text = demo_read_text(file, 1 << 20);
    if (!text || !net_parse(text, &d, why, sizeof why)) { printf("RESULT not tested: %s: %s\n", file, text ? why : strerror(errno)); free(text); return 2; }
    free(text);
    printf("network %s: %d operations, input 960x540x4, answer 960x540x4 (1920x1080 brightness), encoding %d\n", d.id, d.n, encoding);

    // the picture: the scene at 1080p (the truth) and at 540p (the network's input)
    uint8_t *big = malloc((size_t)SCENE_W * SCENE_H * 3), *small = malloc((size_t)W * H * 3), *truth = malloc((size_t)SCENE_W * SCENE_H);
    uint8_t *y = malloc((size_t)W * H), *in8 = calloc((size_t)W * H, NET_IN_CH);
    scene_draw(big, 1.5f);
    scene_half(big, small);
    for (size_t i = 0; i < (size_t)SCENE_W * SCENE_H; i++) truth[i] = scene_luma(big + 3 * i);
    for (size_t i = 0; i < (size_t)W * H; i++) in8[4 * i] = y[i] = scene_luma(small + 3 * i);
    free(big); free(small);

    net_runtime rt;
    int where = net_runtime_open(&rt, folder, why, sizeof why);
    if (where) { printf("RESULT not tested: %s failed (%s)\n", demo_step(where), why); return 2; }
    printf("Qualcomm's QNN: interface 2.%u, %s, from %s; performance vote in place\n", rt.minor, rt.build, rt.dir);

    // 1. every operation, read back, against the reference on the NPU's own inputs
    net_graph g;
    where = net_graph_build(&g, &rt, &d, H, W, 1, why, sizeof why);
    if (where) { printf("RESULT refused: %s failed (%s)\n", demo_step(where), why); net_runtime_close(&rt); return 1; }
    if (net_runtime_own(&rt, why, sizeof why)) { printf("RESULT not tested: a QNN library came from elsewhere: %s\n", why); net_graph_free(&g); net_runtime_close(&rt); return 2; }
    printf("prepared with every result read back in %.0f ms\n", g.prepare_ms);
    uint8_t *got[NET_NODES] = {0};
    for (int i = 0; i < d.n; i++) got[i] = malloc((size_t)W * H * d.node[i].ch);
    int rc = net_graph_run(&g, &d, in8, got);
    net_graph_free(&g);
    if (rc) { printf("RESULT refused: running it failed (QNN error %d)\n", rc); net_runtime_close(&rt); return 1; }
    int worst = 0, faults = 0;
    float *pre = NULL;
    for (int i = 0; i < d.n; i++) {
        const net_node *x = &d.node[i];
        const size_t m = (size_t)W * H * x->ch;
        const uint8_t *in[2] = {x->src < 0 ? in8 : got[x->src], x->src2 == -1 ? in8 : x->src2 >= 0 ? got[x->src2] : NULL};
        uint8_t *want = malloc(m), *plain = NULL;
        const int after_conv = x->kind == 'p' && x->src >= 0 && d.node[x->src].kind == 'c';
        if (after_conv) {   // the NPU's way: on the convolution's result before its rounding, from the convolution's own inputs read back
            const net_node *c = &d.node[x->src];
            const uint8_t *cin[2] = {c->src < 0 ? in8 : got[c->src], NULL};
            uint8_t *tmp = malloc((size_t)W * H * c->ch);
            pre = realloc(pre, (size_t)W * H * c->ch * sizeof(float));
            net_ref(&d, x->src, cin, NULL, H, W, tmp, pre);
            free(tmp);
            net_ref(&d, i, in, pre, H, W, want, NULL);
            plain = malloc(m);
            net_ref(&d, i, in, NULL, H, W, plain, NULL);
        } else net_ref(&d, i, in, NULL, H, W, want, NULL);
        int big_d = 0; size_t off1 = 0, over = 0, over_plain = 0;
        for (size_t j = 0; j < m; j++) {
            int e = abs((int)got[i][j] - want[j]);
            if (e > big_d) big_d = e;
            off1 += e == 1; over += e > 1;
            if (plain) over_plain += abs((int)got[i][j] - plain[j]) > 1;
        }
        printf("  %-4s %-5s %2d channels: largest difference %d, %.2f %% one level off, %zu more than one%s", x->name,
               x->kind == 'c' ? "conv" : x->kind == 'p' ? "prelu" : "add", x->ch, big_d, 100. * off1 / m, over, after_conv ? "" : "\n");
        if (after_conv) printf(" (on the rounded input instead: %zu)\n", over_plain);
        if (big_d > worst) worst = big_d;
        faults += over > 0;
        free(want); free(plain);
    }
    free(pre);

    // 2. the network as the demo runs it: the answer alone
    where = net_graph_build(&g, &rt, &d, H, W, 0, why, sizeof why);
    if (where) { printf("RESULT refused: the answer-only network: %s failed (%s)\n", demo_step(where), why); net_runtime_close(&rt); return 1; }
    printf("prepared as the demo runs it in %.0f ms\n", g.prepare_ms);
    uint8_t *answer = malloc((size_t)W * H * 4), *first = malloc((size_t)W * H * 4), *outs[NET_NODES] = {0};
    outs[d.out] = answer;
    double total = 0, longest = 0, whole = 0, copy_in = 0, copy_out = 0;
    int differ = 0;
    if (runs < 2) runs = 2;
    for (int r = 0; r < runs; r++) {
        double t = now_ms();
        if ((rc = net_graph_run(&g, &d, in8, outs))) { printf("RESULT refused: run %d failed (QNN error %d)\n", r + 1, rc); net_graph_free(&g); net_runtime_close(&rt); return 1; }
        t = now_ms() - t;
        if (r) {   // (the first run sets the NPU up)
            total += g.exec_ms; whole += t; copy_in += g.copy_in_ms; copy_out += g.copy_out_ms;
            if (g.exec_ms > longest) longest = g.exec_ms;
        }
        if (!r) memcpy(first, answer, (size_t)W * H * 4);
        else differ += memcmp(first, answer, (size_t)W * H * 4) != 0;
    }
    net_graph_free(&g);
    net_runtime_close(&rt);
    if (out_file) {
        const int fd = open(out_file, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
        const int ok = fd >= 0 && write(fd, first, (size_t)W * H * 4) == (ssize_t)((size_t)W * H * 4);
        if (fd >= 0) close(fd);
        printf("answer %s %s\n", ok ? "written to" : "NOT written to", out_file);
        char in_file[512];   // the input beside it (<file>.in), for another runner of the same network on the same picture
        snprintf(in_file, sizeof in_file, "%s.in", out_file);
        const int fi = open(in_file, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
        const int ok_in = fi >= 0 && write(fi, in8, (size_t)W * H * 4) == (ssize_t)((size_t)W * H * 4);
        if (fi >= 0) close(fi);
        printf("input %s %s\n", ok_in ? "written to" : "NOT written to", in_file);
    }
    size_t same_as_all = 0;
    for (size_t j = 0; j < (size_t)W * H * 4; j++) same_as_all += abs((int)first[j] - got[d.out][j]) > 1;
    printf("time: QNN's execute %.2f ms a picture (mean of %d after the first), longest %.2f; copying in %.2f and out %.2f; the whole run %.2f\n",
           total / (runs - 1), runs - 1, longest, copy_in / (runs - 1), copy_out / (runs - 1), whole / (runs - 1));
    printf("repeats: %s\n", differ ? "SOME ANSWERS DIFFERED" : "every answer the same");
    printf("against the read-back network's answer: %zu values more than one level apart\n", same_as_all);

    // 3. the picture
    uint8_t *ref = malloc((size_t)W * H * 4), *y2 = malloc((size_t)SCENE_W * SCENE_H), *r2 = malloc((size_t)SCENE_W * SCENE_H), *b2 = malloc((size_t)SCENE_W * SCENE_H);
    net_ref_all(&d, in8, H, W, ref);
    net_unpack(first, H, W, y2);
    net_unpack(ref, H, W, r2);
    demo_bilinear2x(y, b2);
    size_t ref_over = 0;
    for (size_t j = 0; j < (size_t)W * H * 4; j++) ref_over += abs((int)first[j] - ref[j]) > 1;
    const double pn = demo_psnr(y2, truth, (size_t)SCENE_W * SCENE_H), pr = demo_psnr(r2, truth, (size_t)SCENE_W * SCENE_H), pb = demo_psnr(b2, truth, (size_t)SCENE_W * SCENE_H);
    printf("brightness against the 1080p truth: NPU %.2f dB, reference %.2f dB, bilinear %.2f dB (%.2f %% of the answer more than one level from the reference)\n",
           pn, pr, pb, 100. * ref_over / ((size_t)W * H * 4));
    const int ok = !faults && !differ && fabs(pn - pr) < .1;
    printf("RESULT %s: %s, %.2f ms, %.2f dB (bilinear %.2f), largest layer difference %d\n", ok ? "ok" : "FAILED", d.id, total / (runs - 1), pn, pb, worst);
    for (int i = 0; i < d.n; i++) free(got[i]);
    free(answer); free(first); free(ref); free(y2); free(r2); free(b2); free(truth); free(y); free(in8);
    net_free(&d);
    return ok ? 0 : 1;
}
