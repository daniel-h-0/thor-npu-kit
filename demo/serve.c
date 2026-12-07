// SPDX-License-Identifier: GPL-3.0-or-later
// thor-npu-demo serve <app uid> <app folder>: the live demos' helper, as root (the protocol: proto.h). demo.sh starts it in a private copy of
// the app's files (its working directory: this program, libthorflow_skel.so, the networks, Qualcomm's QNN runtime when the app carries it, the
// user's Lossless.dll if chosen); the app's folder only receives the socket. One app, one connection, one demo; it ends with the connection.
// The two demos never share a process: frame generation's engine holds the DSP's fast memory (VTCM) from its start to its end, and QNN must
// not run while it does.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <sched.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>
#if defined(__aarch64__)
#include <arm_neon.h>
#endif

#include "demo.h"
#include "lsfg_npu_local.h"
#include "net.h"
#include "proto.h"

#ifndef F_GET_SEALS
#define F_GET_SEALS 1034
#endif
#ifndef F_SEAL_SHRINK
#define F_SEAL_SHRINK 0x0002
#endif

enum { WAIT_APP_MS = 15000, IDLE_MS = 30000, PREPARE_S = 150, CALL_S = 10 };
enum { UW = DEMO_W / 2, UH = DEMO_H / 2 };

static double now_ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (double)t.tv_sec * 1e3 + (double)t.tv_nsec / 1e6; }
static void say(const char *fmt, ...)
{
    struct timespec t;
    clock_gettime(CLOCK_REALTIME, &t);
    struct tm tm;
    gmtime_r(&t.tv_sec, &tm);
    printf("%02d:%02d:%02dZ ", tm.tm_hour, tm.tm_min, tm.tm_sec);
    va_list a;
    va_start(a, fmt);
    vprintf(fmt, a);
    va_end(a);
    putchar('\n');
}
static void on_line(void *ctx, const char *line) { (void)ctx; say("engine: %s", line); }

typedef struct {
    int sock, mode;
    uint8_t *mem;            // the app's shared memory, DEMO_SIZE bytes
    char dir[PATH_MAX];      // the working directory (the private copy)
    // frame generation
    char params[PATH_MAX + 8], dll[PATH_MAX + 16];
    lsfg_npu_local_config cfg;
    lsfg_npu *eng;
    const lsfg_npu_msg *lay;
    int region[DEMO_REGIONS];   // g0m, d0o1, d0_o2: their places in the layout's motion regions
    uint32_t plan, mults;
    uint8_t *lv, *mot;          // ordinary (cached) memory: the levels as they are made, one motion set while it is converted
    void (*halve)(const uint8_t *, uint32_t, uint32_t, uint8_t *, uint32_t, uint32_t);   // the NEON paths once proved equal at HELLO, else the plain ones
    void (*to_halves)(const uint16_t *, size_t, int32_t, float, uint8_t *);
    // upscale
    int qnn, have;
    net_runtime rt;
    net_def d;
    net_graph g;
    uint8_t *y, *y2, *b2;    // 960x540 brightness, the NPU's and bilinear's 1920x1080
} demo_state;

// ---- messages
static int put(demo_state *s, demo_msg *m, uint32_t type, uint32_t seq)
{
    m->magic = DEMO_MAGIC; m->type = type; m->seq = seq;
    return send(s->sock, m, sizeof *m, MSG_NOSIGNAL) == (ssize_t)sizeof *m ? 0 : -1;
}
// FAIL with a reason the app shows as it is; returns -1 (the helper ends after a FAIL unless the caller goes on)
static int fail(demo_state *s, uint32_t seq, uint32_t code, const char *fmt, ...)
{
    demo_msg m = {0};
    va_list a;
    va_start(a, fmt);
    vsnprintf(m.text, sizeof m.text, fmt, a);
    va_end(a);
    m.status = code;
    say("FAIL %u: %s", code, m.text);
    put(s, &m, DEMO_FAIL, seq);
    return -1;
}
// 1: a message (fd: the descriptor it carried, or -1); 0: the app left or said nothing for timeout_ms; -1: not a message of this protocol
static int take(int sock, demo_msg *m, int *fd, int timeout_ms)
{
    *fd = -1;
    struct pollfd p = {sock, POLLIN, 0};
    int r;
    while ((r = poll(&p, 1, timeout_ms)) < 0 && errno == EINTR) {}
    if (r <= 0) return 0;
    union { char buf[CMSG_SPACE(sizeof(int))]; struct cmsghdr align; } c;
    struct iovec io = {m, sizeof *m};
    struct msghdr h = {.msg_iov = &io, .msg_iovlen = 1, .msg_control = c.buf, .msg_controllen = sizeof c.buf};
    ssize_t n;
    while ((n = recvmsg(sock, &h, MSG_CMSG_CLOEXEC)) < 0 && errno == EINTR) {}
    for (struct cmsghdr *x = n >= 0 ? CMSG_FIRSTHDR(&h) : NULL; x; x = CMSG_NXTHDR(&h, x))
        if (x->cmsg_level == SOL_SOCKET && x->cmsg_type == SCM_RIGHTS)
            for (size_t i = 0; i < (x->cmsg_len - CMSG_LEN(0)) / sizeof(int); i++) {
                int got;
                memcpy(&got, CMSG_DATA(x) + i * sizeof(int), sizeof got);
                if (*fd < 0) *fd = got; else close(got);
            }
    if (n <= 0) { if (*fd >= 0) close(*fd); *fd = -1; return 0; }
    if (n != (ssize_t)sizeof *m || (h.msg_flags & (MSG_TRUNC | MSG_CTRUNC)) || m->magic != DEMO_MAGIC) { if (*fd >= 0) close(*fd); *fd = -1; return -1; }
    m->text[sizeof m->text - 1] = 0;
    return 1;
}

// ---- the connection: a socket in the app's folder that only the app can open, and a peer that is the app
// The folder is held open and everything after the check is done relative to it: the app owns the folder's path and could swap a name in
// it for a link between a check by name and a use by name, and this runs as root. For the same reason nothing in the folder is chowned or
// chmodded by name: the socket stays root's, mode 0666, inside the app's private folder (which no other app can enter), and only a peer
// with the app's uid is served (SO_PEERCRED).
static int await_app(uid_t uid, const char *folder)
{
    struct stat st;
    const int dir = open(folder, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (dir < 0 || fstat(dir, &st) || !S_ISDIR(st.st_mode) || st.st_uid != uid) { say("the folder %s is not the app's", folder); if (dir >= 0) close(dir); return -1; }
    struct sockaddr_un a = {.sun_family = AF_UNIX};
    snprintf(a.sun_path, sizeof a.sun_path, "/proc/self/fd/%d/demo.sock", dir);   // (the folder itself, whatever its name now leads to)
    unlinkat(dir, "demo.sock", 0);
    int l = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
    const mode_t old = umask(0111);
    int ok = l >= 0 && !bind(l, (struct sockaddr *)&a, sizeof a);
    umask(old);
    ok = ok && !listen(l, 1);
    if (!ok) { say("no socket (%s)", strerror(errno)); if (l >= 0) close(l); unlinkat(dir, "demo.sock", 0); close(dir); return -1; }
    int s = -1;
    for (double end = now_ms() + WAIT_APP_MS; s < 0 && now_ms() < end;) {
        struct pollfd p = {l, POLLIN, 0};
        if (poll(&p, 1, (int)(end - now_ms()) + 1) <= 0) continue;
        int c = accept4(l, NULL, NULL, SOCK_CLOEXEC);
        struct ucred who;
        socklen_t n = sizeof who;
        if (c < 0) continue;
        if (getsockopt(c, SOL_SOCKET, SO_PEERCRED, &who, &n) || who.uid != uid) { say("a connection from uid %d refused", (int)who.uid); close(c); continue; }
        s = c;
    }
    close(l);
    unlinkat(dir, "demo.sock", 0);
    close(dir);
    if (s < 0) say("the app did not connect");
    return s;
}

static int map_memory(demo_state *s, int fd, uint32_t size)
{
    struct stat st;
    const int seals = fcntl(fd, F_GET_SEALS);
    if (size != DEMO_SIZE || fstat(fd, &st) || !S_ISREG(st.st_mode) || st.st_size != DEMO_SIZE || seals < 0 || !(seals & F_SEAL_SHRINK)) return -1;
    void *p = mmap(NULL, DEMO_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (p == MAP_FAILED) return -1;
    s->mem = p;
    return 0;
}

// ---- frame generation
static void choose_paths(demo_state *s);
static int fg_hello(demo_state *s, const demo_msg *m)
{
    char why[256] = "";
    snprintf(s->params, sizeof s->params, "%s/params", s->dir);
    snprintf(s->dll, sizeof s->dll, "%s/Lossless.dll", s->dir);
    mkdir(s->params, 0700);
    lsfg_npu_local_config_init(&s->cfg);
    s->cfg.dsp_dir = s->dir; s->cfg.params_dir = s->params; s->cfg.dll_path = s->dll; s->cfg.log = on_line;
    if (access(s->dll, R_OK)) return fail(s, m->seq, 1, "No Lossless.dll. Choose yours (from Lossless Scaling) under Self-test, then start again.");
    lsfg_npu_local_status ps;
    alarm(PREPARE_S);
    if (lsfg_npu_local_probe(&s->cfg, &ps) != LSFG_NPU_LOCAL_OK) return fail(s, m->seq, 2, "%s", ps.reason);
    if (!lsfg_npu_local_check_dll(&s->cfg, why, sizeof why)) return fail(s, m->seq, 3, "%s", why);
    const double t = now_ms();
    if (!(s->eng = lsfg_npu_local_open(&s->cfg, DEMO_W, DEMO_H))) return fail(s, m->seq, 4, "The frame-generation engine did not start (%s).", strerror(errno));
    int ready, gone = 0;
    while (!(ready = lsfg_npu_ready(s->eng)) && now_ms() - t < (PREPARE_S - 10) * 1000.) {
        struct pollfd p = {s->sock, POLLIN | POLLRDHUP, 0};   // (the app left, or said BYE, while the engine prepared: end now)
        if (poll(&p, 1, 5) > 0) { gone = 1; break; }
    }
    alarm(0);
    if (gone) { say("the app left while the engine prepared"); return -1; }
    if (ready != 1) return fail(s, m->seq, 5, "The engine could not prepare 1920x1080. Is another app using the NPU just now?");
    const lsfg_npu_msg *lay = s->lay = lsfg_npu_layout(s->eng);
    static const char *NAME[DEMO_REGIONS] = {"g0m", "d0o1", "d0_o2"};
    int found = 0;
    for (int i = 0; i < DEMO_REGIONS; i++) {
        s->region[i] = -1;
        for (uint32_t k = 0; k < lay->nmotion && k < LSFG_NPU_MOTIONS; k++) {
            const lsfg_npu_region *r = &lay->motion[k];
            if (!strncmp(r->name, NAME[i], sizeof r->name) && r->ch == 4 && r->bytes == 2 && r->w == DEMO_MW && r->h == DEMO_MH && r->off + (uint64_t)DEMO_MW * DEMO_MH * 8 <= lay->mem_size) { s->region[i] = (int)k; found++; break; }
        }
    }
    int mips = lay->mip[0].w == DEMO_W && lay->mip[0].h == DEMO_H && lay->mip[0].ch == 1 && lay->mip[0].bytes == 1;
    for (int l = 1; mips && l < LSFG_NPU_LEVELS; l++) mips = lay->mip[l].w * 2 <= lay->mip[l - 1].w + 1 && lay->mip[l].h * 2 <= lay->mip[l - 1].h + 1 && lay->mip[l].w && lay->mip[l].h;
    if (found != DEMO_REGIONS || !mips) return fail(s, m->seq, 6, "The engine's layout is not the one this demo knows.");
    if (!(lay->plan & (1u << LSFG_NPU_PLAN_MOTION)) && !(lay->plan & (1u << LSFG_NPU_PLAN_FULL))) return fail(s, m->seq, 6, "The engine offers no plan with motion.");
    s->plan = lay->plan & (1u << LSFG_NPU_PLAN_MOTION) ? LSFG_NPU_PLAN_MOTION : LSFG_NPU_PLAN_FULL;
    s->lv = malloc((size_t)DEMO_W * DEMO_H / 4 + (size_t)DEMO_W * DEMO_H / 16);
    s->mot = malloc(DEMO_SET);
    if (!s->lv || !s->mot) return fail(s, m->seq, 7, "out of memory");
    choose_paths(s);
    s->mults = 1u << 2;
    if (lay->plan & (1u << LSFG_NPU_PLAN_AGAIN))
        for (uint32_t k = 3; k <= 4; k++) if (lay->status & (1u << k)) s->mults |= 1u << k;
    demo_msg r = {0};
    r.a = s->mults;
    r.f[0] = (float)(now_ms() - t);
    snprintf(r.text, sizeof r.text, "lsfg-hexagon 1920x1080");
    say("frame generation ready in %.0f ms, multipliers 0x%x", r.f[0], r.a);
    return put(s, &r, DEMO_READY, m->seq);
}

// The engine's motion (unsigned 16 bits with a zero point and a scale) as half floats
static void to_halves(const uint16_t *src, size_t n, int32_t zero, float scale, uint8_t *dst)
{
    for (size_t i = 0; i < n; i++) {
        const _Float16 h = (_Float16)((float)((int32_t)src[i] + zero) * scale);
        memcpy(dst + 2 * i, &h, 2);
    }
}

// One halving, each pixel the rounded mean of four (selftest/frame.c's arithmetic); at an odd edge the last row or column is taken again
static void halve(const uint8_t *src, uint32_t sw, uint32_t sh, uint8_t *dst, uint32_t dw, uint32_t dh)
{
    for (uint32_t y = 0; y < dh; y++) {
        const uint8_t *r0 = src + (size_t)(2 * y < sh ? 2 * y : sh - 1) * sw, *r1 = src + (size_t)(2 * y + 1 < sh ? 2 * y + 1 : sh - 1) * sw;
        uint8_t *d = dst + (size_t)y * dw;
        uint32_t x = 0;
        for (; x < dw && 2 * x + 1 < sw; x++) d[x] = (uint8_t)((r0[2 * x] + r0[2 * x + 1] + r1[2 * x] + r1[2 * x + 1] + 2) >> 2);
        for (; x < dw; x++) {
            const uint32_t c = 2 * x < sw ? 2 * x : sw - 1;
            d[x] = (uint8_t)((r0[c] + r0[sw - 1] + r1[c] + r1[sw - 1] + 2) >> 2);
        }
    }
}

#if defined(__aarch64__)
// The same two with NEON, 8 or 16 values at a time (the same arithmetic: integer sums with the rounding shift, and int -> float, a multiply,
// float -> half, each rounded to nearest as in the plain code). choose_paths proves them equal on this phone before they are used.
static void to_halves_neon(const uint16_t *src, size_t n, int32_t zero, float scale, uint8_t *dst)
{
    const int32x4_t z = vdupq_n_s32(zero);
    const float32x4_t sc = vdupq_n_f32(scale);
    size_t i = 0;
    for (; i + 8 <= n; i += 8) {
        const uint16x8_t v = vld1q_u16(src + i);
        const int32x4_t lo = vaddq_s32(vreinterpretq_s32_u32(vmovl_u16(vget_low_u16(v))), z);
        const int32x4_t hi = vaddq_s32(vreinterpretq_s32_u32(vmovl_high_u16(v)), z);
        const float16x8_t h = vcvt_high_f16_f32(vcvt_f16_f32(vmulq_f32(vcvtq_f32_s32(lo), sc)), vmulq_f32(vcvtq_f32_s32(hi), sc));
        vst1q_u16((uint16_t *)(void *)(dst + 2 * i), vreinterpretq_u16_f16(h));
    }
    if (i < n) to_halves(src + i, n - i, zero, scale, dst + 2 * i);
}

static void halve_neon(const uint8_t *src, uint32_t sw, uint32_t sh, uint8_t *dst, uint32_t dw, uint32_t dh)
{
    const uint32_t inner = dw < sw / 2 ? dw : sw / 2;   // the pixels whose two columns are both inside (2x + 1 < sw)
    for (uint32_t y = 0; y < dh; y++) {
        const uint8_t *r0 = src + (size_t)(2 * y < sh ? 2 * y : sh - 1) * sw, *r1 = src + (size_t)(2 * y + 1 < sh ? 2 * y + 1 : sh - 1) * sw;
        uint8_t *d = dst + (size_t)y * dw;
        uint32_t x = 0;
        for (; x + 16 <= inner; x += 16) {
            const uint16x8_t s0 = vaddq_u16(vpaddlq_u8(vld1q_u8(r0 + 2 * x)), vpaddlq_u8(vld1q_u8(r1 + 2 * x)));
            const uint16x8_t s1 = vaddq_u16(vpaddlq_u8(vld1q_u8(r0 + 2 * x + 16)), vpaddlq_u8(vld1q_u8(r1 + 2 * x + 16)));
            vst1q_u8(d + x, vcombine_u8(vrshrn_n_u16(s0, 2), vrshrn_n_u16(s1, 2)));
        }
        for (; x < inner; x++) d[x] = (uint8_t)((r0[2 * x] + r0[2 * x + 1] + r1[2 * x] + r1[2 * x + 1] + 2) >> 2);
        for (; x < dw; x++) {
            const uint32_t c = 2 * x < sw ? 2 * x : sw - 1;
            d[x] = (uint8_t)((r0[c] + r0[sw - 1] + r1[c] + r1[sw - 1] + 2) >> 2);
        }
    }
}
#endif

// Once at HELLO: the NEON paths against the plain ones on made-up brightness (the engine's own level sizes) and made-up motion (each
// region's own zero point and scale). The same bytes: the NEON ones are used; else, or without NEON, the plain ones. The times are logged.
static void choose_paths(demo_state *s)
{
    s->halve = halve;
    s->to_halves = to_halves;
#if defined(__aarch64__)
    const lsfg_npu_msg *lay = s->lay;
    const size_t P = (size_t)DEMO_W * DEMO_H, N = (size_t)DEMO_MW * DEMO_MH * 4;
    uint8_t *src = malloc(P), *chain[2] = {malloc(P / 4 + 64), malloc(P / 4 + 64)}, *y = malloc(P / 4 + 64), *h1 = malloc(DEMO_REGION), *h2 = malloc(DEMO_REGION);
    uint16_t *q = malloc(N * 2);
    int same = src && chain[0] && chain[1] && y && h1 && h2 && q;
    double lp = 0, lf = 0, cp = 0, cf = 0;
    if (same) {
        uint32_t r = 0x9e3779b9u;
        for (size_t i = 0; i < P; i++) { r = r * 1664525u + 1013904223u; src[i] = (uint8_t)(r >> 24); }
        for (size_t i = 0; i < N; i++) { r = r * 1664525u + 1013904223u; q[i] = (uint16_t)(r >> 16); }
        for (int pass = 0; pass < 2; pass++) {   // (the second pass is timed: the first warms the caches)
            const uint8_t *a = src;
            uint32_t aw = DEMO_W, ah = DEMO_H;
            double tp = 0, tf = 0;
            for (int l = 1; l < LSFG_NPU_LEVELS; l++) {
                const lsfg_npu_region *b = &lay->mip[l];
                uint8_t *x = chain[(l - 1) & 1];
                double t = now_ms();
                halve(a, aw, ah, x, b->w, b->h);
                tp += now_ms() - t;
                t = now_ms();
                halve_neon(a, aw, ah, y, b->w, b->h);
                tf += now_ms() - t;
                same = same && !memcmp(x, y, (size_t)b->w * b->h);
                a = x; aw = b->w; ah = b->h;
            }
            double up = 0, uf = 0;
            for (int i = 0; i < DEMO_REGIONS; i++) {
                const lsfg_npu_region *g = &lay->motion[s->region[i]];
                double t = now_ms();
                to_halves(q, N, g->zero, g->scale, h1);
                up += now_ms() - t;
                t = now_ms();
                to_halves_neon(q, N, g->zero, g->scale, h2);
                uf += now_ms() - t;
                same = same && !memcmp(h1, h2, DEMO_REGION);
            }
            lp = tp; lf = tf; cp = up; cf = uf;
        }
    }
    if (same) { s->halve = halve_neon; s->to_halves = to_halves_neon; }
    say("NEON paths %s: the six levels %.2f ms (plain %.2f), a motion set converted %.2f ms (plain %.2f), from ordinary memory", same ? "equal to the plain ones, used" : "not equal (or not checked): the plain ones used", lf, lp, cf, cp);
    free(src); free(chain[0]); free(chain[1]); free(y); free(h1); free(h2); free(q);
#endif
}

// A game frame: its brightness and six halvings to the engine, then the motion at every moment the multiplier needs, as half floats into the
// output bank. The levels are made in ordinary memory and copied into the engine's shared memory. From 3x on, each moment but the last is
// copied out first and converted while the engine computes the next; the last is converted where the engine left it. Every part is timed
// (proto.h: DONE's f[0] to f[6]).
static int fg_frame(demo_state *s, const demo_msg *m)
{
    const double t_in = now_ms();
    const uint32_t mult = m->b, frame = m->a, bank = m->c;
    if (mult < 2 || mult > 4 || !(s->mults & (1u << mult))) return fail(s, m->seq, 10, "This engine cannot make %ux.", mult);
    if (bank > 1) return fail(s, m->seq, 10, "No bank %u.", bank);
    const lsfg_npu_msg *lay = s->lay;
    uint8_t *npu = lsfg_npu_mem(s->eng);
    double halving = 0, copy_in = 0, copy_out = 0, conv = 0, busy = 0, engine = 0, c = now_ms();
    const uint8_t *a = s->mem + DEMO_IN + (size_t)bank * DEMO_INB;
    uint32_t aw = DEMO_W, ah = DEMO_H;
    memcpy(npu + lay->mip[0].off, a, (size_t)DEMO_W * DEMO_H);
    copy_in += now_ms() - c;
    uint8_t *buf[2] = {s->lv, s->lv + (size_t)DEMO_W * DEMO_H / 4};   // (level 1 in the first, 2 in the second, and so on: each fits)
    for (int l = 1; l < LSFG_NPU_LEVELS; l++) {
        const lsfg_npu_region *b = &lay->mip[l];
        c = now_ms();
        s->halve(a, aw, ah, buf[(l - 1) & 1], b->w, b->h);
        const double h = now_ms();
        halving += h - c;
        memcpy(npu + b->off, buf[(l - 1) & 1], (size_t)b->w * b->h);
        copy_in += now_ms() - h;
        a = buf[(l - 1) & 1]; aw = b->w; ah = b->h;
    }
    demo_msg r = {0};
    double t = now_ms();
    alarm(CALL_S);
    int ok = mult > 2 ? lsfg_npu_send_ts(s->eng, s->plan, frame, LSFG_NPU_TS(1, mult), 0, 0) : lsfg_npu_send(s->eng, s->plan, frame);
    for (uint32_t k = 1; k < mult; k++) {
        lsfg_npu_msg d;
        ok = ok && lsfg_npu_recv(s->eng, 2000, &d);
        alarm(0);
        busy += now_ms() - t;
        if (!ok) return fail(s, m->seq, 11, "The NPU did not answer (game frame %u, %u/%u).", frame, k, mult);
        engine += d.exec_us[1] / 1000.;
        if (!d.has_motion) break;   // the first frame, or the first after a gap: nothing to generate from yet
        if (mult > 2 && d.status != LSFG_NPU_TS(k, mult)) return fail(s, m->seq, 12, "The engine answered for another moment (%u/%u, asked %u/%u).", lsfg_npu_ts_num(d.status), lsfg_npu_ts_den(d.status), k, mult);
        const int last = k + 1 == mult;
        if (!last) {   // copied out, then the next moment while this one is converted
            c = now_ms();
            for (int i = 0; i < DEMO_REGIONS; i++) memcpy(s->mot + (size_t)i * DEMO_REGION, npu + lay->motion[s->region[i]].off, DEMO_REGION);
            copy_out += now_ms() - c;
            t = now_ms();
            alarm(CALL_S);
            ok = lsfg_npu_send_ts(s->eng, LSFG_NPU_PLAN_AGAIN, frame, LSFG_NPU_TS(k + 1, mult), 0, 0);
        }
        c = now_ms();
        for (int i = 0; i < DEMO_REGIONS; i++) {
            const lsfg_npu_region *g = &lay->motion[s->region[i]];
            const uint8_t *from = last ? npu + g->off : s->mot + (size_t)i * DEMO_REGION;
            s->to_halves((const uint16_t *)(const void *)from, (size_t)DEMO_MW * DEMO_MH * 4, g->zero, g->scale,
                         s->mem + DEMO_OUT + (size_t)bank * DEMO_OUTB + (size_t)(k - 1) * DEMO_SET + (size_t)i * DEMO_REGION);
        }
        conv += now_ms() - c;
        r.a = 1; r.b = k;
    }
    alarm(0);
    r.f[0] = (float)busy; r.f[1] = (float)halving; r.f[2] = (float)conv; r.f[3] = (float)engine;
    r.f[4] = (float)copy_in; r.f[5] = (float)copy_out; r.f[6] = (float)(now_ms() - t_in);
    return put(s, &r, DEMO_DONE, m->seq);
}

// ---- upscale
static int valid_id(const char *id)
{
    size_t n = strlen(id);
    if (!n || n >= sizeof ((net_def *)0)->id) return 0;
    for (size_t i = 0; i < n; i++) if (!((id[i] >= 'a' && id[i] <= 'z') || (id[i] >= '0' && id[i] <= '9') || id[i] == '-')) return 0;
    return 1;
}

static int up_net(demo_state *s, const demo_msg *m)
{
    char why[256] = "", file[64];
    if (s->have) { net_graph_free(&s->g); net_free(&s->d); s->have = 0; }   // (whatever follows: no network until a NET succeeds)
    if (!valid_id(m->text)) return fail(s, m->seq, 20, "No such network.");
    snprintf(file, sizeof file, "%s.net", m->text);
    char *text = demo_read_text(file, NET_FILE_MAX);
    if (!text) return fail(s, m->seq, 20, "No network %s.", m->text);
    int ok = net_parse(text, &s->d, why, sizeof why);
    free(text);
    if (!ok) return fail(s, m->seq, 21, "%s: %s", m->text, why);
    // The network's own numbers, as the file gives them or as unsigned 8 bits with offset -128: the same numbers either way, never requantized
    alarm(PREPARE_S);
    static const int ENC[] = {NET_ENC_FILE, NET_ENC_U8};
    int where = 1;
    for (size_t e = 0; e < sizeof ENC / sizeof *ENC && where; e++) {
        net_encoding = ENC[e];
        where = net_graph_build(&s->g, &s->rt, &s->d, UH, UW, 0, why, sizeof why);
        if (where == 99 || where == 12) break;   // (memory: no other encoding helps)
    }
    alarm(0);
    if (where) { net_free(&s->d); return fail(s, m->seq, 22, "QNN refused %s: %s failed (%s).", m->text, demo_step(where), why); }
    if (net_runtime_own(&s->rt, why, sizeof why)) {   // (QNN loads its preparer and the DSP's stub as it builds: they must be the app's too)
        net_graph_free(&s->g); net_free(&s->d);
        return fail(s, m->seq, 27, "A QNN library came from elsewhere: %s.", why);
    }
    s->have = 1;
    demo_msg r = {0};
    r.a = 1u << 2;
    r.c = (uint32_t)s->d.n;
    r.d = (uint32_t)net_encoding;
    r.f[0] = (float)s->g.prepare_ms;
    snprintf(r.text, sizeof r.text, "%s", s->d.id);
    say("network %s ready in %.0f ms (encoding %d)", s->d.id, s->g.prepare_ms, net_encoding);
    return put(s, &r, DEMO_READY, m->seq);
}

static int up_hello(demo_state *s, const demo_msg *m)
{
    char why[256] = "";
    alarm(PREPARE_S);
    const int where = net_runtime_open(&s->rt, s->dir, why, sizeof why);
    alarm(0);
    if (where) return fail(s, m->seq, 23, "%s: %s.", demo_step(where), why);
    s->qnn = 1;
    say("Qualcomm's QNN: interface 2.%u, %s, from %s; performance vote in place", s->rt.minor, s->rt.build, s->rt.dir);
    s->y = malloc((size_t)UW * UH); s->y2 = malloc((size_t)DEMO_W * DEMO_H); s->b2 = malloc((size_t)DEMO_W * DEMO_H);
    if (!s->y || !s->y2 || !s->b2) return fail(s, m->seq, 24, "out of memory");
    return up_net(s, m);
}

static int up_frame(demo_state *s, const demo_msg *m)
{
    if (!s->have) return fail(s, m->seq, 25, "No network is prepared.");
    if (m->c > 1) return fail(s, m->seq, 25, "No bank %u.", m->c);
    const double t_in = now_ms();
    const uint8_t *in8 = s->mem + DEMO_IN + (size_t)m->c * DEMO_INB;
    uint8_t *const answer = s->mem + DEMO_OUT + (size_t)m->c * DEMO_OUTB, *outs[NET_NODES] = {0};
    outs[s->d.out] = answer;
    demo_msg r = {0};
    alarm(CALL_S);
    const int rc = net_graph_run(&s->g, &s->d, in8, outs);
    alarm(0);
    if (rc) return fail(s, m->seq, 26, "The NPU's run failed (QNN error %d).", rc);
    r.f[0] = (float)s->g.exec_ms;
    r.f[3] = (float)s->g.copy_in_ms;
    r.f[4] = (float)s->g.copy_out_ms;
    if (m->a == 1) {   // the scores against the picture drawn at full size
        const uint8_t *truth = s->mem + DEMO_TRUTH;
        for (size_t i = 0; i < (size_t)UW * UH; i++) s->y[i] = in8[4 * i];
        net_unpack(answer, UH, UW, s->y2);
        demo_bilinear2x(s->y, s->b2);
        r.a = 1;
        r.f[1] = (float)demo_psnr(s->y2, truth, (size_t)DEMO_W * DEMO_H);
        r.f[2] = (float)demo_psnr(s->b2, truth, (size_t)DEMO_W * DEMO_H);
    }
    r.f[5] = (float)(now_ms() - t_in);
    return put(s, &r, DEMO_DONE, m->seq);
}

// ---- where the helper runs
static void cpu_list(const cpu_set_t *set, int n, char *b, size_t size)
{
    size_t at = 0;
    b[0] = 0;
    for (int c = 0; c < n && at + 4 < size; c++)
        if (CPU_ISSET(c, set)) at += (size_t)snprintf(b + at, size - at, at ? ",%d" : "%d", c);
    if (!at) snprintf(b, size, "none");
}

// "0-2,5-6" (a kernel cpu list) into a set; 0 if unreadable
static int read_cpus(const char *path, cpu_set_t *set)
{
    char b[128];
    FILE *f = fopen(path, "r");
    if (!f) return 0;
    const int got = fgets(b, sizeof b, f) != NULL;
    fclose(f);
    CPU_ZERO(set);
    for (char *p = b; got && *p >= '0' && *p <= '9';) {
        long lo = strtol(p, &p, 10), hi = lo;
        if (*p == '-') hi = strtol(p + 1, &p, 10);
        for (long c = lo; c <= hi && c < CPU_SETSIZE; c++) CPU_SET((int)c, set);
        if (*p == ',') p++;
    }
    return got && CPU_COUNT(set) > 0;
}

// Its CPU work sits between NPU calls it sleeps through, so left alone it may land on a small core at a low clock. It asks for the faster
// cores (all but the slowest cluster its cpuset allows; first joining the top app's cpuset if its own lacks the fastest cores) and a floor
// under their clock while it runs (uclamp). The cores come from the cpuset's own list, not from the affinity it was started with: AYN's
// root service, which starts it for the app, runs with an affinity of its own (cpus 0-2 and 5-6 on the tested Thor, in the root cpuset).
// The threads the engine starts later inherit both. Logged; nothing outlives the process.
static void place(void)
{
    enum { MAXCPU = 32 };
    char set[128] = "?", joined[48] = "", have_s[96], fast_s[96], floor_s[64] = "on", path[192];
    FILE *f = fopen("/proc/self/cpuset", "r");
    if (f) { if (fgets(set, sizeof set, f)) set[strcspn(set, "\n")] = 0; fclose(f); }
    long fmax[MAXCPU] = {0}, top = 0;
    int n = 0;
    for (int c = 0; c < MAXCPU; c++) {
        char p[96];
        snprintf(p, sizeof p, "/sys/devices/system/cpu/cpu%d/cpufreq/cpuinfo_max_freq", c);
        FILE *q = fopen(p, "r");
        if (!q) continue;
        if (fscanf(q, "%ld", &fmax[c]) != 1) fmax[c] = 0;
        fclose(q);
        if (fmax[c] > top) top = fmax[c];
        n = c + 1;
    }
    cpu_set_t have;
    snprintf(path, sizeof path, "/dev/cpuset%s/cpus", strcmp(set, "/") ? set : "");
    if (!read_cpus(path, &have)) { CPU_ZERO(&have); sched_getaffinity(0, sizeof have, &have); }
    int has_top = 0;
    for (int c = 0; c < n; c++) has_top |= fmax[c] == top && CPU_ISSET(c, &have);
    if (top && !has_top) {
        const int fd = open("/dev/cpuset/top-app/cgroup.procs", O_WRONLY | O_CLOEXEC);
        char pid[16];
        const int len = snprintf(pid, sizeof pid, "%d", (int)getpid());
        const int ok = fd >= 0 && write(fd, pid, (size_t)len) == len;
        snprintf(joined, sizeof joined, ok ? ", joined top-app" : ", top-app not joined (%s)", strerror(errno));
        if (fd >= 0) close(fd);
        if (!ok || !read_cpus("/dev/cpuset/top-app/cpus", &have)) { CPU_ZERO(&have); sched_getaffinity(0, sizeof have, &have); }
    }
    long lowest = 0;
    for (int c = 0; c < n; c++) if (CPU_ISSET(c, &have) && fmax[c] && (!lowest || fmax[c] < lowest)) lowest = fmax[c];
    cpu_set_t fast;
    CPU_ZERO(&fast);
    for (int c = 0; c < n; c++) if (CPU_ISSET(c, &have) && fmax[c] > lowest) CPU_SET(c, &fast);
    const int pinned = CPU_COUNT(&fast) > 0 && !sched_setaffinity(0, sizeof fast, &fast);
    struct { uint32_t size, policy; uint64_t flags; int32_t nice; uint32_t prio; uint64_t runtime, deadline, period; uint32_t umin, umax; } at = {0};
    at.size = sizeof at;                  // (sched_attr, version 1: 56 bytes)
    at.flags = 0x08 | 0x10 | 0x20;        // keep the policy and its parameters; set the clamp's minimum
    at.umin = 1024;
    if (syscall(__NR_sched_setattr, 0, &at, 0)) snprintf(floor_s, sizeof floor_s, "not set (%s)", strerror(errno));
    cpu_list(&have, n, have_s, sizeof have_s);
    cpu_list(&fast, n, fast_s, sizeof fast_s);
    say("placement: cpuset %s%s, its cpus %s; %s %s; clock floor %s; on cpu %d now", set, joined, have_s, pinned ? "pinned to" : "not pinned to", fast_s, floor_s, sched_getcpu());
}

// ---- the helper
int demo_serve(const char *uid_text, const char *folder)
{
    signal(SIGPIPE, SIG_IGN);
    char *end;
    const long uid = strtol(uid_text, &end, 10);
    if (*end || uid < 10000 || uid > 0x7fffffffL) { say("not an app's uid: %s", uid_text); return 2; }
    // one demo at a time (the lock goes with the process), and none beside the kit's own NPU steps
    const int lock = open("/dev/thor-npu-demo.lock", O_RDWR | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (lock < 0 || flock(lock, LOCK_EX | LOCK_NB)) { say("busy: another demo runs"); return 3; }
    struct stat st;
    if (!stat("/dev/thor-npu-test", &st) || !stat("/dev/thor-npu-on", &st)) { say("busy: a step of the kit runs"); return 3; }
    place();
    demo_state s = {.sock = -1};
    if (!getcwd(s.dir, sizeof s.dir)) return 2;
    if ((s.sock = await_app((uid_t)uid, folder)) < 0) return 4;
    say("the app connected");
    int rc = 0;
    for (;;) {
        demo_msg m;
        int fd;
        const int got = take(s.sock, &m, &fd, IDLE_MS);
        if (got <= 0) { say(got ? "not a message of this protocol" : "the app left (or was silent)"); rc = got ? 5 : 0; break; }
        if (m.type == DEMO_HELLO) {
            if (s.mode || fd < 0 || map_memory(&s, fd, m.b)) { if (fd >= 0) close(fd); fail(&s, m.seq, 30, "A HELLO without the right shared memory."); rc = 5; break; }
            close(fd);
            s.mode = (int)m.a;
            const int r = s.mode == DEMO_FG ? fg_hello(&s, &m) : s.mode == DEMO_UP ? up_hello(&s, &m) : fail(&s, m.seq, 31, "No such demo.");
            if (r) { rc = 6; break; }
            continue;
        }
        if (fd >= 0) close(fd);
        demo_msg r = {0};
        int bad;
        switch (m.type) {
        case DEMO_FRAME: bad = !s.mode ? fail(&s, m.seq, 32, "FRAME before HELLO.") : s.mode == DEMO_FG ? fg_frame(&s, &m) : up_frame(&s, &m); break;
        case DEMO_NET: bad = s.mode != DEMO_UP ? fail(&s, m.seq, 33, "NET outside the upscale demo.") : (up_net(&s, &m), 0); break;   // (a refused network: the app may pick another)
        case DEMO_PING: bad = put(&s, &r, DEMO_DONE, m.seq); break;
        case DEMO_BYE: bad = 1; break;
        default: bad = fail(&s, m.seq, 34, "Unknown message %u.", m.type);
        }
        if (bad) { rc = m.type == DEMO_BYE ? 0 : 7; break; }
    }
    if (s.eng) lsfg_npu_close(s.eng);
    if (s.have) { net_graph_free(&s.g); net_free(&s.d); }
    if (s.qnn) net_runtime_close(&s.rt);
    if (s.mem) munmap(s.mem, DEMO_SIZE);
    close(s.sock);
    say("ended (%d)", rc);
    return rc;
}
