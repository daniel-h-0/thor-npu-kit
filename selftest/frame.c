// SPDX-License-Identifier: GPL-3.0-or-later
// Frame generation on the NPU, as a game would use it: LSFG's motion estimation at 1920x1080, with the weights from the owner's own Lossless.dll.
// A small moving scene is drawn here, so what it looks like between two frames is known. The NPU gets the frames, its motion makes the picture in between, and that picture
// is saved beside the two real ones and compared with the truth. Apps draw that last step on the GPU; here the CPU does, which is slow and not part of any time below.
#include <errno.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include <zlib.h>

#include "lsfg_npu_local.h"
#include "selftest.h"

enum { W = 1920, H = 1080, LAST = 3 };   // frames 0..LAST are real; the picture is made between the last two

static double now_ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (double)t.tv_sec * 1e3 + (double)t.tv_nsec / 1e6; }
static void on_line(void *ctx, const char *line) { (void)ctx; if (getenv("NPU_TEST_DEBUG")) fprintf(stderr, "  engine: %s\n", line); }

// ---- the scene (plain arithmetic only: the same picture on every device)
static float hash(int x, int y) { uint32_t h = (uint32_t)x * 374761393u + (uint32_t)y * 668265263u; h = (h ^ (h >> 13)) * 1274126177u; return (float)((h ^ (h >> 16)) & 0xffff) / 65535.f; }
static float noise(float x, float y)
{
    int ix = (int)floorf(x), iy = (int)floorf(y);
    float fx = x - (float)ix, fy = y - (float)iy;
    fx = fx * fx * (3.f - 2.f * fx); fy = fy * fy * (3.f - 2.f * fy);
    float a = hash(ix, iy), b = hash(ix + 1, iy), c = hash(ix, iy + 1), d = hash(ix + 1, iy + 1);
    return a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy;
}
static float clamp01(float v) { return v < 0.f ? 0.f : v > 1.f ? 1.f : v; }
static void over(float *rgb, float a, float r, float g, float b) { rgb[0] += (r - rgb[0]) * a; rgb[1] += (g - rgb[1]) * a; rgb[2] += (b - rgb[2]) * a; }
static void draw(uint8_t *p, float t)
{
    for (int y = 0; y < H; y++)
        for (int x = 0; x < W; x++, p += 3) {
            float fx = (float)x, fy = (float)y, c[3], k, v;
            k = fy / 620.f; c[0] = .32f + .5f * k; c[1] = .55f + .3f * k; c[2] = .9f - .1f * k;             // sky
            v = noise((fx + 3.f * t) / 210.f, fy / 90.f); over(c, clamp01((v - .55f) * 3.f) * .8f, 1.f, 1.f, 1.f);   // clouds
            for (int l = 0; l < 3; l++) {                                                                   // hills, the nearer the faster
                static const float SPEED[3] = {6.f, 13.f, 24.f}, TOP[3] = {430.f, 600.f, 800.f}, TALL[3] = {230.f, 190.f, 130.f}, WIDE[3] = {260.f, 330.f, 420.f};
                static const float COLOR[3][3] = {{.36f, .46f, .62f}, {.22f, .48f, .3f}, {.44f, .34f, .22f}};
                float sx = fx + SPEED[l] * t, top = TOP[l] - TALL[l] * noise(sx / WIDE[l], 7.f * (float)l + 1.f);
                v = .62f + .5f * noise(sx / (9.f + 5.f * (float)l), fy / (9.f + 5.f * (float)l)) + .25f * noise(sx / 47.f, fy / 47.f);
                over(c, clamp01(fy - top + .5f), COLOR[l][0] * v, COLOR[l][1] * v, COLOR[l][2] * v);
            }
            float bx = fx - 620.f - 27.f * t, by = fy - 470.f + 11.f * t, d = sqrtf(bx * bx + by * by);      // a ball that flies the other way
            int check = ((int)floorf((bx + 400.f) / 44.f) + (int)floorf((by + 400.f) / 44.f)) & 1;
            k = 1.f - .0035f * (d + .4f * (bx + by));
            over(c, clamp01(150.5f - d), (check ? .95f : .85f) * k, (check ? .9f : .18f) * k, (check ? .85f : .12f) * k);
            float px = fx + 34.f * t; px -= floorf(px / 760.f) * 760.f;                                    // poles in front
            over(c, clamp01(13.5f - fabsf(px - 300.f)), .14f + .006f * (px - 290.f), .14f, .16f);
            for (int i = 0; i < 3; i++) p[i] = (uint8_t)(clamp01(c[i]) * 255.f + .5f);
        }
}
static void flow_inputs(const uint8_t *rgb, const lsfg_npu_msg *lay, uint8_t *mem)   // grey, and six times halved
{
    uint8_t *m = mem + lay->mip[0].off;
    for (size_t i = 0; i < (size_t)W * H; i++) m[i] = (uint8_t)((rgb[3 * i] * 77 + rgb[3 * i + 1] * 150 + rgb[3 * i + 2] * 29 + 128) >> 8);
    for (int l = 1; l < LSFG_NPU_LEVELS; l++) {
        const lsfg_npu_region *a = &lay->mip[l - 1], *b = &lay->mip[l];
        const uint8_t *s = mem + a->off; uint8_t *d = mem + b->off;
        for (uint32_t y = 0; y < b->h; y++)
            for (uint32_t x = 0; x < b->w; x++) {
                const uint8_t *q = s + (size_t)2 * y * a->w + 2 * x;
                d[y * b->w + x] = (uint8_t)((q[0] + q[1] + q[a->w] + q[a->w + 1] + 2) >> 2);
            }
    }
}

// ---- the last step: the picture from the two frames and the NPU's motion
typedef struct { int w, h; float *v; } image4;   // four values a texel
static void sample(const image4 *m, float u, float v, float out[4])   // u, v: 0..1
{
    float x = u * (float)m->w - .5f, y = v * (float)m->h - .5f;
    x = x < 0 ? 0 : x > (float)(m->w - 1) ? (float)(m->w - 1) : x; y = y < 0 ? 0 : y > (float)(m->h - 1) ? (float)(m->h - 1) : y;
    int x0 = (int)x, y0 = (int)y, x1 = x0 + (x0 < m->w - 1), y1 = y0 + (y0 < m->h - 1);
    float fx = x - (float)x0, fy = y - (float)y0;
    const float *a = m->v + 4 * (y0 * m->w + x0), *b = m->v + 4 * (y0 * m->w + x1), *c = m->v + 4 * (y1 * m->w + x0), *d = m->v + 4 * (y1 * m->w + x1);
    for (int i = 0; i < 4; i++) out[i] = (a[i] * (1 - fx) + b[i] * fx) * (1 - fy) + (c[i] * (1 - fx) + d[i] * fx) * fy;
}
static void color(const uint8_t *p, float x, float y, float out[3])
{
    x = x < 0 ? 0 : x > W - 1 ? W - 1 : x; y = y < 0 ? 0 : y > H - 1 ? H - 1 : y;
    int x0 = (int)x, y0 = (int)y, x1 = x0 + (x0 < W - 1), y1 = y0 + (y0 < H - 1);
    float fx = x - (float)x0, fy = y - (float)y0;
    for (int i = 0; i < 3; i++)
        out[i] = ((float)p[3 * (y0 * W + x0) + i] * (1 - fx) + (float)p[3 * (y0 * W + x1) + i] * fx) * (1 - fy) + ((float)p[3 * (y1 * W + x0) + i] * (1 - fx) + (float)p[3 * (y1 * W + x1) + i] * fx) * fy;
}
static void blend(const uint8_t *before, const uint8_t *after, const image4 m[3], uint8_t *out)   // halfway
{
    for (int y = 0; y < H; y++)
        for (int x = 0; x < W; x++, out += 3) {
            float mot[2][4], sum = 0, rgb[3] = {0, 0, 0}, u = ((float)x + .5f) / W, v = ((float)y + .5f) / H;
            sample(&m[0], u, v, mot[0]); sample(&m[1], u, v, mot[1]);
            for (int k = 0; k < 4; k++) {   // two motions, each back into the frame before and on into the frame after
                float dx = mot[k / 2][k % 2 * 2], dy = mot[k / 2][k % 2 * 2 + 1], l[4], c[3];
                sample(&m[2], u + dx / W, v + dy / H, l);
                color(k % 2 ? after : before, (float)x + dx, (float)y + dy, c);
                float w = expf(l[k]);
                sum += w;
                for (int i = 0; i < 3; i++) rgb[i] += w * c[i];
            }
            for (int i = 0; i < 3; i++) out[i] = (uint8_t)(clamp01(rgb[i] / sum / 255.f) * 255.f + .5f);
        }
}
static double psnr(const uint8_t *a, const uint8_t *b)
{
    double e = 0;
    for (size_t i = 0; i < (size_t)W * H * 3; i++) { double d = (double)a[i] - b[i]; e += d * d; }
    return e > 0 ? 10 * log10(255. * 255. / (e / ((double)W * H * 3))) : 99;
}

// ---- the saved picture: three half-size pictures with a line above each
static void letter(uint8_t *img, int w, int x, int y, char ch)
{
    static const struct { char c; uint8_t row[7]; } F[] = {
        {'A', {14, 17, 17, 31, 17, 17, 17}}, {'B', {30, 17, 17, 30, 17, 17, 30}}, {'D', {30, 17, 17, 17, 17, 17, 30}}, {'E', {31, 16, 16, 30, 16, 16, 31}}, {'F', {31, 16, 16, 30, 16, 16, 16}},
        {'H', {17, 17, 17, 31, 17, 17, 17}}, {'L', {16, 16, 16, 16, 16, 16, 31}}, {'M', {17, 27, 21, 21, 17, 17, 17}}, {'N', {17, 25, 21, 19, 17, 17, 17}}, {'P', {30, 17, 17, 30, 16, 16, 16}},
        {'R', {30, 17, 17, 30, 20, 18, 17}}, {'T', {31, 4, 4, 4, 4, 4, 4}}, {'U', {17, 17, 17, 17, 17, 17, 14}}, {'Y', {17, 17, 10, 4, 4, 4, 4}}};
    for (unsigned i = 0; i < sizeof F / sizeof *F; i++)
        if (F[i].c == ch)
            for (int r = 0; r < 21; r++) for (int c = 0; c < 15; c++) if (F[i].row[r / 3] >> (4 - c / 3) & 1) memset(img + 3 * ((y + r) * w + x + c), 235, 3);
}
static void chunk(FILE *f, const char *type, const uint8_t *data, uint32_t n)
{
    uint8_t b[4] = {(uint8_t)(n >> 24), (uint8_t)(n >> 16), (uint8_t)(n >> 8), (uint8_t)n};
    fwrite(b, 1, 4, f); fwrite(type, 1, 4, f); if (n) fwrite(data, 1, n, f);
    uint32_t c = (uint32_t)crc32(0, (const uint8_t *)type, 4);
    if (n) c = (uint32_t)crc32(c, data, n);   // (crc32() given no data returns 0, not the sum so far: IEND's checksum was 0 up to self-test 3)
    uint8_t d[4] = {(uint8_t)(c >> 24), (uint8_t)(c >> 16), (uint8_t)(c >> 8), (uint8_t)c};
    fwrite(d, 1, 4, f);
}
static int save(const char *path, const uint8_t *const pics[3])
{
    enum { PW = W / 2, PH = H / 2, GAP = 12, TOP = 48, TW = 3 * PW + 2 * GAP, TH = PH + TOP };
    static const char *NAME[3] = {"REAL FRAME", "MADE BY THE NPU", "REAL FRAME"};
    uint8_t *img = malloc((size_t)TW * TH * 3), *raw = malloc((size_t)(TW * 3 + 1) * TH);
    memset(img, 20, (size_t)TW * TH * 3);
    for (int k = 0; k < 3; k++) {
        for (int y = 0; y < PH; y++) for (int x = 0; x < PW; x++) for (int i = 0; i < 3; i++) {
            const uint8_t *q = pics[k] + 3 * (2 * y * W + 2 * x) + i;
            img[3 * ((y + TOP) * TW + k * (PW + GAP) + x) + i] = (uint8_t)((q[0] + q[3] + q[3 * W] + q[3 * W + 3] + 2) >> 2);
        }
        int n = (int)strlen(NAME[k]);
        for (int i = 0; i < n; i++) letter(img, TW, k * (PW + GAP) + (PW - n * 18) / 2 + i * 18, 14, NAME[k][i]);
    }
    for (int y = 0; y < TH; y++) { raw[(size_t)y * (TW * 3 + 1)] = 0; memcpy(raw + (size_t)y * (TW * 3 + 1) + 1, img + (size_t)y * TW * 3, TW * 3); }
    uLongf n = compressBound((uLong)(TW * 3 + 1) * TH);
    uint8_t *z = malloc(n), head[13] = {0, 0, TW >> 8, TW & 255, 0, 0, TH >> 8, TH & 255, 8, 2, 0, 0, 0};
    int ok = compress2(z, &n, raw, (uLong)(TW * 3 + 1) * TH, 6) == Z_OK;
    FILE *f = ok ? fopen(path, "wb") : NULL;
    if (f) { fwrite("\x89PNG\r\n\x1a\n", 1, 8, f); chunk(f, "IHDR", head, 13); chunk(f, "IDAT", z, (uint32_t)n); chunk(f, "IEND", NULL, 0); ok = !fclose(f); } else ok = 0;
    free(img); free(raw); free(z);
    return ok;
}

static int motion(lsfg_npu *n, image4 m[3], uint32_t *sum)
{
    static const char *NAME[3] = {"g0m", "d0o1", "d0_o2"};
    const lsfg_npu_msg *lay = lsfg_npu_layout(n);
    int found = 0;
    for (uint32_t k = 0; k < lay->nmotion && k < LSFG_NPU_MOTIONS; k++)
        for (int i = 0; i < 3; i++) {
            const lsfg_npu_region *r = &lay->motion[k];
            if (strcmp(r->name, NAME[i]) || r->ch != 4) continue;
            const uint16_t *s = (const uint16_t *)(lsfg_npu_mem(n) + r->off);
            size_t c = (size_t)r->w * r->h * 4;
            *sum = (uint32_t)crc32(*sum, (const uint8_t *)s, (uInt)(c * 2));
            if (m) {
                m[i].w = (int)r->w; m[i].h = (int)r->h; m[i].v = realloc(m[i].v, c * sizeof(float));
                for (size_t j = 0; j < c; j++) m[i].v[j] = (float)((int)s[j] + r->zero) * r->scale;
            }
            found++;
        }
    return found == 3;
}

int test_frame(const char *dir, const char *dll, const char *picture)
{
    char params[512], why[256] = "";
    snprintf(params, sizeof params, "%s/params", dir);
    mkdir(params, 0700);
    lsfg_npu_local_config cfg;
    lsfg_npu_local_config_init(&cfg);
    cfg.dsp_dir = dir; cfg.params_dir = params; cfg.dll_path = dll; cfg.log = on_line;
    lsfg_npu_local_status st;
    if (lsfg_npu_local_probe(&cfg, &st) != LSFG_NPU_LOCAL_OK) { printf("  not tested: %s\n", st.reason); return TEST_SKIPPED; }
    printf("  the NPU answers: %d vector units, %lld MB of fast memory\n", st.dsp.hvx128, (long long)(st.dsp.vtcm_bytes >> 20));
    if (!dll) { printf("  not tested: put your own Lossless.dll (of Lossless Scaling) beside this script\n"); return TEST_SKIPPED; }
    if (!lsfg_npu_local_check_dll(&cfg, why, sizeof why)) { printf("  not tested: %s\n", why); return TEST_SKIPPED; }

    uint8_t *rgb[LAST + 1], *truth = malloc((size_t)W * H * 3), *made = malloc((size_t)W * H * 3);
    for (int i = 0; i <= LAST; i++) { rgb[i] = malloc((size_t)W * H * 3); draw(rgb[i], (float)i); }
    draw(truth, LAST - .5f);

    lsfg_npu *n = lsfg_npu_local_open(&cfg, W, H);
    if (!n) { printf("  not tested: the engine did not start (%s)\n", strerror(errno)); return TEST_SKIPPED; }
    int ready = 0;
    for (double t = now_ms(); !(ready = lsfg_npu_ready(n)) && now_ms() - t < 60000;) usleep(5000);
    if (ready != 1) { lsfg_npu_close(n); printf("  not tested: the engine could not prepare a 1920x1080 picture. Is an app using the NPU just now?\n"); return TEST_SKIPPED; }
    const lsfg_npu_msg *lay = lsfg_npu_layout(n);

    // the picture, and the same again: a sound NPU gives the same answer every time
    image4 m[3] = {{0}};
    uint8_t *inputs[LAST + 1];
    const size_t span = lay->mip[LSFG_NPU_LEVELS - 1].off + (size_t)lay->mip[LSFG_NPU_LEVELS - 1].w * lay->mip[LSFG_NPU_LEVELS - 1].h;
    for (int i = 0; i <= LAST; i++) { flow_inputs(rgb[i], lay, lsfg_npu_mem(n)); inputs[i] = malloc(span); memcpy(inputs[i], lsfg_npu_mem(n), span); }
    enum { ROUNDS = 25 };
    uint32_t first = 0, other = 0; int differ = 0;
    lsfg_npu_msg d;
    for (int r = 0; r < ROUNDS; r++) {
        uint32_t sum = 0;
        for (int i = 0; i <= LAST; i++) {
            memcpy(lsfg_npu_mem(n), inputs[i], span);
            if (!lsfg_npu_run(n, LSFG_NPU_PLAN_MOTION, (uint32_t)(r * 100 + i), 2000, &d)) { printf("  FAILED: no answer from the NPU (round %d, frame %d)\n", r + 1, i); lsfg_npu_close(n); return TEST_INCOMPLETE; }
        }
        if (!d.has_motion || !motion(n, r ? NULL : m, &sum)) { printf("  FAILED: an answer without motion\n"); lsfg_npu_close(n); return TEST_INCOMPLETE; }
        if (!r) first = sum; else if (sum != first) { differ++; other = sum; }
    }

    // the time a game frame takes, at 2x, 3x and 4x: what is left of it at the frame rate it is meant for?
    static const struct { int mult, fps; } GOAL[3] = {{2, 60}, {3, 40}, {4, 30}};
    double ms[3] = {0}, worst[3] = {0};
    int lost = 0;
    for (int g = 0; g < 3; g++) {
        int mult = GOAL[g].mult, ok = 1;
        if (lost) { printf("  %dx timing: skipped after connection failure\n", mult); continue; }
        if (mult != 2 && (!(lay->plan & (1u << LSFG_NPU_PLAN_AGAIN)) || !(lay->status & (1u << mult)))) {
            printf("  %dx timing: unsupported by this engine\n", mult);
            continue;
        }
        for (int i = 0, k = 0; ok && i < 60; i++) {
            memcpy(lsfg_npu_mem(n), inputs[i % (LAST + 1)], span);
            uint32_t frame = (uint32_t)(10000 * (g + 1) + i);
            double t = now_ms();
            ok = mult == 2 ? lsfg_npu_run(n, LSFG_NPU_PLAN_MOTION, frame, 2000, &d)
                           : lsfg_npu_send_ts(n, LSFG_NPU_PLAN_MOTION, frame, LSFG_NPU_TS(1, mult), 0, 0) && lsfg_npu_recv(n, 2000, &d);
            for (int j = 2; ok && d.has_motion && j < mult; j++) ok = lsfg_npu_send_ts(n, LSFG_NPU_PLAN_AGAIN, frame, LSFG_NPU_TS(j, mult), 0, 0) && lsfg_npu_recv(n, 2000, &d);
            if (!ok || (i >= 10 && !d.has_motion)) {
                printf("  %dx timing: request failed, timed out or returned no motion\n", mult);
                ok = 0;
                break;
            }
            t = now_ms() - t;
            if (i >= 10) { ms[g] += (t - ms[g]) / ++k; if (t > worst[g]) worst[g] = t; }
            double spare = 1000. / GOAL[g].fps - t;   // the gap a game leaves before its next frame
            if (spare > 0) usleep((useconds_t)(spare * 1000));
        }
        if (!ok) { ms[g] = 0; lost = 1; lsfg_npu_close(n); n = NULL; }
    }
    if (n) lsfg_npu_close(n);

    blend(rgb[LAST - 1], rgb[LAST], m, made);
    const uint8_t *pics[3] = {rgb[LAST - 1], made, rgb[LAST]};
    double q = psnr(made, truth), again = psnr(rgb[LAST - 1], truth);
    int good = q > again + 4;   // (a picture that is not clearly closer to the truth than the old frame shown again is not frame generation)
    for (int g = 0; g < 3; g++)
        if (ms[g] > 0) printf("  %d to %d fps (%dx): %.1f ms of %.1f ms a frame, longest %.1f: %s\n", GOAL[g].fps, GOAL[g].fps * GOAL[g].mult, GOAL[g].mult, ms[g], 1000. / GOAL[g].fps, worst[g],
                              ms[g] < 1000. / GOAL[g].fps ? "fast enough" : "too slow");
    printf("  the generated picture: %.1f dB from the truth (the old frame shown again: %.1f dB; more is better): %s\n", q, again, good ? "good" : "BAD");
    if (picture && !save(picture, pics)) { unlink(picture); printf("  the picture could not be saved as %s\n", picture); }
    if (differ) printf("  %d of %d repeats gave ANOTHER answer (%08x, then %08x): motion output varied between runs\n", differ, ROUNDS - 1, first, other);
    else printf("  the same answer %d times out of %d, checksum %08x\n", ROUNDS, ROUNDS, first);
    return differ || !good ? TEST_FAULT : lost ? TEST_INCOMPLETE : TEST_OK;
}
