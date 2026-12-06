// SPDX-License-Identifier: GPL-3.0-or-later
// thor-npu-demo upscale-check <folder> <network file> [runs]: can this Thor's own QNN run the network, and does it compute it right?
// As root (the old QNN in the Thor's system needs the view of the chip that selftest/tensor_unit.c gives it). It builds the network for 960x540
// with every result read back and checks each operation against the reference on the NPU's own inputs (within one level is rounding, more is a
// fault or a different computation), then the network as the demo uses it (the answer alone): its time, its repeats, and its picture against
// the 1080p truth, beside a plain bilinear doubling. Prints a report; the last line starts "RESULT".
#define _GNU_SOURCE
#include <errno.h>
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
    static const char *STEP[] = {"", "starting it", "opening the NPU", "making a network", "describing its input", "describing its numbers",
                                 "describing a result", "adding an operation", "preparing the network", "running it"};
    return where > 0 && where < 10 ? STEP[where] : "memory";
}

int upscale_check(const char *folder, const char *file, int runs, int encoding)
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

    if (demo_soc_view(folder)) printf("(the chip could not be named for the system's QNN: %s)\n", strerror(errno));
    qnn_functions f;
    uint32_t minor = 0;
    const char *build = "?";
    if (net_qnn_load(&f, &minor, &build, why, sizeof why)) { printf("RESULT not tested: %s\n", why); return 2; }
    printf("the system's QNN: interface 2.%u, %s\n", minor, build);

    // 1. every operation, read back, against the reference on the NPU's own inputs
    size_t T = minor < 14 ? QNN_TENSOR_SIZE_1 : QNN_TENSOR_SIZE_2;
    net_graph g;
    int where = net_graph_build(&g, &f, T, &d, H, W, 1, why, sizeof why);
    if (where && where != 99) {
        size_t other = T == QNN_TENSOR_SIZE_1 ? QNN_TENSOR_SIZE_2 : QNN_TENSOR_SIZE_1;
        char why2[256];
        if (!net_graph_build(&g, &f, other, &d, H, W, 1, why2, sizeof why2)) { T = other; where = 0; }
    }
    if (where) { printf("RESULT refused: %s failed (%s)\n", demo_step(where), why); return 1; }
    printf("prepared with every result read back in %.0f ms\n", g.prepare_ms);
    uint8_t *got[NET_NODES] = {0};
    for (int i = 0; i < d.n; i++) got[i] = malloc((size_t)W * H * d.node[i].ch);
    int rc = net_graph_run(&g, &d, in8, got);
    net_graph_free(&g);
    if (rc) { printf("RESULT refused: running it failed (QNN error %d)\n", rc); return 1; }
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
    where = net_graph_build(&g, &f, T, &d, H, W, 0, why, sizeof why);
    if (where) { printf("RESULT refused: the answer-only network: %s failed (%s)\n", demo_step(where), why); return 1; }
    printf("prepared as the demo runs it in %.0f ms\n", g.prepare_ms);
    uint8_t *answer = malloc((size_t)W * H * 4), *first = malloc((size_t)W * H * 4), *outs[NET_NODES] = {0};
    outs[d.out] = answer;
    double total = 0, longest = 0;
    int differ = 0;
    if (runs < 2) runs = 2;
    for (int r = 0; r < runs; r++) {
        double t = now_ms();
        if ((rc = net_graph_run(&g, &d, in8, outs))) { printf("RESULT refused: run %d failed (QNN error %d)\n", r + 1, rc); net_graph_free(&g); return 1; }
        t = now_ms() - t;
        if (r) { total += t; if (t > longest) longest = t; }   // (the first run sets the NPU up)
        if (!r) memcpy(first, answer, (size_t)W * H * 4);
        else differ += memcmp(first, answer, (size_t)W * H * 4) != 0;
    }
    net_graph_free(&g);
    size_t same_as_all = 0;
    for (size_t j = 0; j < (size_t)W * H * 4; j++) same_as_all += abs((int)first[j] - got[d.out][j]) > 1;
    printf("time: %.2f ms a picture (mean of %d after the first), longest %.2f\n", total / (runs - 1), runs - 1, longest);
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

// ---- thor-npu-demo upscale-probe <folder> <network file>: which way of giving the numbers does this QNN take? Each encoding is built and,
// if QNN takes it, run once; the answer is compared with the reference (exact encodings only) and with the 1080p truth. QNN's own log is
// printed for the builds it refuses.
enum { LOG_LINES = 24, LOG_WIDTH = 220 };
static char log_ring[LOG_LINES][LOG_WIDTH];
static int log_count;
static void on_qnn_log(const char *fmt, uint32_t level, uint64_t time, va_list args)
{
    (void)time;
    char *line = log_ring[log_count++ % LOG_LINES];
    int k = snprintf(line, LOG_WIDTH, "[%u] ", level);
    vsnprintf(line + k, (size_t)(LOG_WIDTH - k), fmt, args);
    for (char *c = line; *c; c++) if (*c == '\n' || *c == '\r') *c = ' ';
}

int upscale_probe(const char *folder, const char *file)
{
    char why[256] = "";
    net_def d;
    char *text = demo_read_text(file, 1 << 20);
    if (!text || !net_parse(text, &d, why, sizeof why)) { printf("PROBE not tested: %s: %s\n", file, text ? why : strerror(errno)); free(text); return 2; }
    free(text);
    uint8_t *big = malloc((size_t)SCENE_W * SCENE_H * 3), *small = malloc((size_t)W * H * 3), *truth = malloc((size_t)SCENE_W * SCENE_H);
    uint8_t *in8 = calloc((size_t)W * H, NET_IN_CH), *ref = malloc((size_t)W * H * 4), *answer = malloc((size_t)W * H * 4), *y2 = malloc((size_t)SCENE_W * SCENE_H);
    scene_draw(big, 1.5f);
    scene_half(big, small);
    for (size_t i = 0; i < (size_t)SCENE_W * SCENE_H; i++) truth[i] = scene_luma(big + 3 * i);
    for (size_t i = 0; i < (size_t)W * H; i++) in8[4 * i] = scene_luma(small + 3 * i);
    free(big); free(small);
    net_ref_all(&d, in8, H, W, ref);
    net_unpack(ref, H, W, y2);
    printf("network %s: %d operations; the reference %.2f dB from the 1080p truth\n", d.id, d.n, demo_psnr(y2, truth, (size_t)SCENE_W * SCENE_H));

    if (demo_soc_view(folder)) printf("(the chip could not be named for the system's QNN: %s)\n", strerror(errno));
    qnn_functions f;
    uint32_t minor = 0;
    const char *build = "?";
    if (net_qnn_load(&f, &minor, &build, why, sizeof why)) { printf("PROBE not tested: %s\n", why); return 2; }
    printf("the system's QNN: interface 2.%u, %s\n", minor, build);
    if (!f.log_create || f.log_create(on_qnn_log, 3, &net_log)) { net_log = NULL; printf("(no QNN log)\n"); }
    static const struct { int enc; const char *what; } V[] = {
        {NET_ENC_FILE, "signed 8-bit weights, a scale an output channel (the file's own)"},
        {NET_ENC_U8, "the same numbers as unsigned 8 bits, offset -128 (exact)"},
        {NET_ENC_BIAS1, "signed weights a scale an output channel (the file's own), the 32-bit bias with one scale, the finest"},
        {NET_ENC_U8 | NET_ENC_BIAS1, "unsigned weights a scale an output channel, the 32-bit bias with one scale, the finest"},
        {NET_ENC_W1, "signed weights with one scale, the bias with one scale (requantized)"},
        {NET_ENC_U8 | NET_ENC_W1, "unsigned weights with one scale, the bias with one scale (requantized: the self-test's form)"},
    };
    int taken = 0;
    for (size_t v = 0; v < sizeof V / sizeof *V; v++) {
        net_encoding = V[v].enc;
        log_count = 0;
        size_t T = minor < 14 ? QNN_TENSOR_SIZE_1 : QNN_TENSOR_SIZE_2;
        net_graph g;
        int where = net_graph_build(&g, &f, T, &d, H, W, 0, why, sizeof why);
        if (where && where != 99) {
            const size_t other = T == QNN_TENSOR_SIZE_1 ? QNN_TENSOR_SIZE_2 : QNN_TENSOR_SIZE_1;
            char why2[256];
            if (!net_graph_build(&g, &f, other, &d, H, W, 0, why2, sizeof why2)) { T = other; where = 0; }
        }
        if (where) {
            printf("encoding %d (%s): REFUSED at %s (%s)\n", V[v].enc, V[v].what, demo_step(where), why);
            for (int i = log_count > LOG_LINES ? log_count - LOG_LINES : 0; i < log_count; i++) printf("    qnn %s\n", log_ring[i % LOG_LINES]);
            continue;
        }
        uint8_t *outs[NET_NODES] = {0};
        outs[d.out] = answer;
        double t = now_ms();
        int rc = net_graph_run(&g, &d, in8, outs);
        t = now_ms() - t;
        double t2 = now_ms();
        if (!rc) rc = net_graph_run(&g, &d, in8, outs);
        t2 = now_ms() - t2;
        net_graph_free(&g);
        if (rc) { printf("encoding %d (%s): built, but the run failed (QNN error %d)\n", V[v].enc, V[v].what, rc); continue; }
        taken++;
        size_t over = 0;
        for (size_t j = 0; j < (size_t)W * H * 4; j++) over += abs((int)answer[j] - ref[j]) > 1;
        net_unpack(answer, H, W, y2);
        printf("encoding %d (%s): TAKEN, prepared in %.0f ms, runs %.2f then %.2f ms, %.2f dB from the truth, %.3f %% of the answer more than one level from the file's reference\n",
               V[v].enc, V[v].what, g.prepare_ms, t, t2, demo_psnr(y2, truth, (size_t)SCENE_W * SCENE_H), 100. * over / ((double)W * H * 4));
    }
    if (net_log && f.log_free) f.log_free(net_log);
    net_log = NULL;
    printf("PROBE %s: %d of %zu encodings taken\n", d.id, taken, sizeof V / sizeof *V);
    return taken ? 0 : 1;
}
