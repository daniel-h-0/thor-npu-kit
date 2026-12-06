// SPDX-License-Identifier: GPL-3.0-or-later
// thor-npu-demo serve-check <uid> <network> ...: the live demos' helper (serve.c) from end to end without the app or a screen, as root. For each
// demo it starts the helper (a child, as root, as demo.sh would) and a client (a child that becomes <uid>, an app's uid that no app has) that
// does what the app does: a sealed memfd, the socket, HELLO, FRAMEs from the scene, BYE. Frame generation needs Lossless.dll in the working
// directory. It prints the times, and the pictures' distance from the truth: for frame generation each generated frame (LSFG's generate step
// at its timestamp, as the app's shader does it) against the scene drawn at that moment, beside the frame before shown again; for the
// upscaler the helper's own scores. The last line starts "SERVE-CHECK".
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include "demo.h"
#include "proto.h"
#include "scene.h"

#ifndef MFD_ALLOW_SEALING
#define MFD_ALLOW_SEALING 2u
#endif
#ifndef F_ADD_SEALS
#define F_ADD_SEALS 1033
#endif
#ifndef F_SEAL_SHRINK
#define F_SEAL_SHRINK 0x0002
#endif

enum { REAL = 6, PACED_MS = 3000, MAXF = PACED_MS / 16 + 4 };
static double now_ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (double)t.tv_sec * 1e3 + (double)t.tv_nsec / 1e6; }

// ---- the client's side of the protocol (what DemoLink.java does)
typedef struct { int sock; uint8_t *mem; uint32_t seq; } client;
static int client_open(client *c, const char *path, int *memfd)
{
    *memfd = memfd_create("thor-npu-demo", MFD_ALLOW_SEALING);
    if (*memfd < 0 || ftruncate(*memfd, DEMO_SIZE) || fcntl(*memfd, F_ADD_SEALS, F_SEAL_SHRINK)) { printf("  client: no sealed memory (%s)\n", strerror(errno)); return -1; }
    c->mem = mmap(NULL, DEMO_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, *memfd, 0);
    if (c->mem == MAP_FAILED) { printf("  client: mmap failed\n"); return -1; }
    struct sockaddr_un a = {.sun_family = AF_UNIX};
    snprintf(a.sun_path, sizeof a.sun_path, "%s", path);
    for (double end = now_ms() + 10000; now_ms() < end; usleep(50000)) {   // (the helper binds a moment after it starts, as after demo.sh)
        c->sock = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
        if (!connect(c->sock, (struct sockaddr *)&a, sizeof a)) break;
        close(c->sock);
        c->sock = -1;
    }
    struct ucred who;
    socklen_t n = sizeof who;
    if (c->sock < 0 || getsockopt(c->sock, SOL_SOCKET, SO_PEERCRED, &who, &n) || who.uid != 0) { printf("  client: no root helper to talk to\n"); return -1; }
    return 0;
}
// sends m (with fd if >= 0) and waits for its answer: 1 READY or DONE, 0 FAIL (printed), -1 no answer
static int client_ask(client *c, demo_msg *m, int fd, int timeout_ms)
{
    m->magic = DEMO_MAGIC; m->seq = ++c->seq;
    union { char buf[CMSG_SPACE(sizeof(int))]; struct cmsghdr align; } u;
    struct iovec io = {m, sizeof *m};
    struct msghdr h = {.msg_iov = &io, .msg_iovlen = 1};
    if (fd >= 0) {
        h.msg_control = u.buf; h.msg_controllen = sizeof u.buf;
        struct cmsghdr *x = CMSG_FIRSTHDR(&h);
        x->cmsg_level = SOL_SOCKET; x->cmsg_type = SCM_RIGHTS; x->cmsg_len = CMSG_LEN(sizeof(int));
        memcpy(CMSG_DATA(x), &fd, sizeof fd);
    }
    if (sendmsg(c->sock, &h, MSG_NOSIGNAL) != (ssize_t)sizeof *m) return -1;
    struct timeval tv = {timeout_ms / 1000, (timeout_ms % 1000) * 1000};
    setsockopt(c->sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    const uint32_t seq = m->seq;
    if (recv(c->sock, m, sizeof *m, 0) != (ssize_t)sizeof *m || m->magic != DEMO_MAGIC || m->seq != seq) return -1;
    m->text[sizeof m->text - 1] = 0;
    if (m->type == DEMO_FAIL) { printf("  FAIL %u: %s\n", m->status, m->text); return 0; }
    return 1;
}
// sends m without waiting for its answer (0: sent)
static int client_send(client *c, demo_msg *m)
{
    m->magic = DEMO_MAGIC; m->seq = ++c->seq;
    return send(c->sock, m, sizeof *m, MSG_NOSIGNAL) == (ssize_t)sizeof *m ? 0 : -1;
}
// one answer within timeout_ms: 1 (in m), 0 none yet, -1 the helper ended or broke the protocol
static int client_take(client *c, demo_msg *m, int timeout_ms)
{
    struct pollfd p = {c->sock, POLLIN, 0};
    const int r = poll(&p, 1, timeout_ms < 0 ? 0 : timeout_ms);
    if (r < 0) return errno == EINTR ? 0 : -1;
    if (!r) return 0;
    if (recv(c->sock, m, sizeof *m, MSG_DONTWAIT) != (ssize_t)sizeof *m || m->magic != DEMO_MAGIC) return -1;
    m->text[sizeof m->text - 1] = 0;
    return 1;
}
static void client_bye(client *c)
{
    demo_msg m = {.magic = DEMO_MAGIC, .type = DEMO_BYE, .seq = ++c->seq};
    send(c->sock, &m, sizeof m, MSG_NOSIGNAL);
    close(c->sock);
}

// ---- frame generation's last step, as the app's shader does it: LSFG's generate pass at timestamp T. The frame before is sampled at the
// motion's xy times 2T, the frame after at its zw times 2(1 - T); each of the four candidates is weighted by its exp(weight), times 1 - T
// (before) or T (after). At T = 1/2 this is selftest/frame.c's blend.
typedef struct { int w, h; const _Float16 *v; } halves4;
static void sample4(const halves4 *m, float u, float v, float out[4])
{
    float x = u * (float)m->w - .5f, y = v * (float)m->h - .5f;
    x = x < 0 ? 0 : x > (float)(m->w - 1) ? (float)(m->w - 1) : x; y = y < 0 ? 0 : y > (float)(m->h - 1) ? (float)(m->h - 1) : y;
    int x0 = (int)x, y0 = (int)y, x1 = x0 + (x0 < m->w - 1), y1 = y0 + (y0 < m->h - 1);
    float fx = x - (float)x0, fy = y - (float)y0;
    const _Float16 *a = m->v + 4 * (y0 * m->w + x0), *b = m->v + 4 * (y0 * m->w + x1), *c = m->v + 4 * (y1 * m->w + x0), *d = m->v + 4 * (y1 * m->w + x1);
    for (int i = 0; i < 4; i++) out[i] = ((float)a[i] * (1 - fx) + (float)b[i] * fx) * (1 - fy) + ((float)c[i] * (1 - fx) + (float)d[i] * fx) * fy;
}
static void color3(const uint8_t *p, float x, float y, float out[3])
{
    const int W = SCENE_W, H = SCENE_H;
    x = x < 0 ? 0 : x > W - 1 ? W - 1 : x; y = y < 0 ? 0 : y > H - 1 ? H - 1 : y;
    int x0 = (int)x, y0 = (int)y, x1 = x0 + (x0 < W - 1), y1 = y0 + (y0 < H - 1);
    float fx = x - (float)x0, fy = y - (float)y0;
    for (int i = 0; i < 3; i++)
        out[i] = ((float)p[3 * (y0 * W + x0) + i] * (1 - fx) + (float)p[3 * (y0 * W + x1) + i] * fx) * (1 - fy) + ((float)p[3 * (y1 * W + x0) + i] * (1 - fx) + (float)p[3 * (y1 * W + x1) + i] * fx) * fy;
}
static void generate(const uint8_t *before, const uint8_t *after, const halves4 m[3], float T, uint8_t *out)
{
    const int W = SCENE_W, H = SCENE_H;
    for (int y = 0; y < H; y++)
        for (int x = 0; x < W; x++, out += 3) {
            float mot[2][4], sum = 1e-8f, rgb[3] = {0, 0, 0}, u = ((float)x + .5f) / W, v = ((float)y + .5f) / H;
            sample4(&m[0], u, v, mot[0]); sample4(&m[1], u, v, mot[1]);
            for (int k = 0; k < 4; k++) {
                const float f = k % 2 ? 2.f * (1.f - T) : 2.f * T;
                float dx = f * mot[k / 2][k % 2 * 2], dy = f * mot[k / 2][k % 2 * 2 + 1], l[4], c[3];
                sample4(&m[2], u + dx / W, v + dy / H, l);
                color3(k % 2 ? after : before, (float)x + dx, (float)y + dy, c);
                const float w = expf(l[k]) * (k % 2 ? T : 1.f - T);
                sum += w;
                for (int i = 0; i < 3; i++) rgb[i] += w * c[i];
            }
            for (int i = 0; i < 3; i++) { float c = rgb[i] / sum / 255.f; out[i] = (uint8_t)((c < 0 ? 0 : c > 1 ? 1 : c) * 255.f + .5f); }
        }
}

static void grey77(const uint8_t *rgb, uint8_t *g)   // the flow input, as the self-test makes it
{
    for (size_t i = 0; i < (size_t)SCENE_W * SCENE_H; i++) g[i] = (uint8_t)((rgb[3 * i] * 77 + rgb[3 * i + 1] * 150 + rgb[3 * i + 2] * 29 + 128) >> 8);
}

// The app's pace (FgRenderer): a game frame every mult refreshes at 120 Hz, sent at once, numbered one more than the last drawn whether sent
// or not, but not sent while the last frame sent on its bank (of two) has no answer. An answer is in time if it comes within mult + 1
// refreshes of its frame, when the first frame generated from it is due. Answers are read as they come.
typedef struct {
    int sent, not_sent, answers, late, motion, nomotion;
    double wait, wait_max, npu, npu_max, halving, conv, engine, copy_in, copy_out, helper;
} pace;
static int paced(client *c, uint8_t *const grey[REAL], uint32_t mult, uint32_t *frame, pace *st)
{
    const double refresh = 1000. / 120., period = refresh * mult, deadline = refresh * (mult + 1);
    const int nf = (int)(PACED_MS / period);
    double sent_at[MAXF];
    uint32_t seq_of[MAXF];
    char sent[MAXF] = {0}, done[MAXF] = {0};
    int last_on[2] = {-1, -1}, owed = 0;
    memset(st, 0, sizeof *st);
    *frame += 1000;   // (a fresh start of the engine's history)
    const double start = now_ms() + 2;
    for (int i = 0; i <= nf && i < MAXF; i++) {
        const double due = i < nf ? start + i * period : now_ms() + 3000;   // (after the last frame: the answers still owed, for up to 3 s)
        while (!(i == nf && !owed)) {
            const double left = due - now_ms();
            if (left <= 0) break;
            demo_msg a;
            const int r = client_take(c, &a, (int)left + 1);
            if (r < 0) { printf("  %ux: the helper ended\n", mult); return 1; }
            if (!r) continue;
            if (a.type == DEMO_FAIL) { printf("  FAIL %u: %s\n", a.status, a.text); return 1; }
            int j = -1;
            for (int k = 0; k < i && j < 0; k++) if (sent[k] && !done[k] && seq_of[k] == a.seq) j = k;
            if (j < 0) { printf("  %ux: an answer to no frame sent\n", mult); return 1; }
            done[j] = 1;
            owed--;
            const double w = now_ms() - sent_at[j];
            st->answers++; st->wait += w; st->late += w > deadline;
            if (w > st->wait_max) st->wait_max = w;
            if (a.a == 1 && a.b == mult - 1) {
                st->motion++; st->npu += a.f[0]; st->halving += a.f[1]; st->conv += a.f[2]; st->engine += a.f[3];
                st->copy_in += a.f[4]; st->copy_out += a.f[5]; st->helper += a.f[6];
                if (a.f[0] > st->npu_max) st->npu_max = a.f[0];
            } else if (j > 0) st->nomotion++;   // (the first frame has none; after a frame not sent, the next has none either)
        }
        if (i == nf) break;
        const int b = i % 2;
        if (last_on[b] >= 0 && !done[last_on[b]]) { st->not_sent++; continue; }
        memcpy(c->mem + DEMO_IN + (size_t)b * DEMO_INB, grey[i % REAL], (size_t)SCENE_W * SCENE_H);
        demo_msg f = {.type = DEMO_FRAME, .a = *frame + (uint32_t)i, .b = mult, .c = (uint32_t)b};
        if (client_send(c, &f)) { printf("  %ux: the helper is gone (frame %d)\n", mult, i); return 1; }
        sent_at[i] = now_ms(); seq_of[i] = f.seq; sent[i] = 1; last_on[b] = i; owed++; st->sent++;
    }
    *frame += (uint32_t)nf;
    if (owed) { printf("  %ux: %d answers never came\n", mult, owed); return 1; }
    const double n = st->motion ? st->motion : 1;
    printf("  %ux paced (%.0f game frames a second for %.0f s, as the app sends them): %d sent, %d not sent (the bank still busy), %d answers late (after %.1f ms: %u + 1 refreshes), %d without motion after the first; an answer after %.2f ms on average, longest %.2f: %s\n",
           mult, 120. / mult, PACED_MS / 1000., st->sent, st->not_sent, st->late, deadline, mult, st->nomotion, st->answers ? st->wait / st->answers : 0, st->wait_max,
           st->not_sent || st->late || st->nomotion ? "FALLS BEHIND" : "keeps up");
    printf("    a frame with motion (%d): NPU %.2f ms, longest %.2f (budget %.1f); halving %.2f, copy in %.2f, copy out %.2f, conversion %.2f; the engine %.2f; the helper %.2f ms from FRAME to DONE\n",
           st->motion, st->npu / n, st->npu_max, period, st->halving / n, st->copy_in / n, st->copy_out / n, st->conv / n, st->engine / n, st->helper / n);
    return 0;
}

static int client_fg(const char *path, uint8_t *const rgb[REAL], uint8_t *const grey[REAL])
{
    client c = {.sock = -1};
    int memfd, bad = 0;
    if (client_open(&c, path, &memfd)) return 1;
    demo_msg m = {.type = DEMO_HELLO, .a = DEMO_FG, .b = DEMO_SIZE};
    double t = now_ms();
    int r = client_ask(&c, &m, memfd, 170000);
    close(memfd);
    if (r != 1) { printf("  frame generation: %s\n", r ? "no answer to HELLO" : "refused"); client_bye(&c); return 1; }
    const uint32_t mults = m.a;
    printf("  frame generation ready: %s, prepared in %.0f ms (%.0f ms with the start), multipliers%s%s%s\n", m.text, m.f[0], now_ms() - t,
           mults & 4 ? " 2x" : "", mults & 8 ? " 3x" : "", mults & 16 ? " 4x" : "");
    uint32_t frame = 0;
    uint8_t *made = malloc((size_t)SCENE_W * SCENE_H * 3);
    for (uint32_t mult = 2; mult <= 4; mult++) {
        if (!(mults & (1u << mult))) continue;
        pace st;
        if (paced(&c, grey, mult, &frame, &st)) { bad = 1; break; }
        // the picture: a fresh run of the real frames (the jump in the frame number starts the engine's history again), made between the last two
        frame += 1000;
        demo_msg f = {0};
        for (int i = 0; i < REAL; i++, frame++) {
            memcpy(c.mem + DEMO_IN + (size_t)(i % 2) * DEMO_INB, grey[i], (size_t)SCENE_W * SCENE_H);
            f = (demo_msg){.type = DEMO_FRAME, .a = frame, .b = mult, .c = (uint32_t)(i % 2)};
            if (client_ask(&c, &f, -1, 5000) != 1) { bad = 1; break; }
        }
        if (bad || f.a != 1 || f.b != mult - 1) { printf("  %ux: no motion for the picture\n", mult); bad = 1; break; }
        const int bank = (REAL - 1) % 2;
        for (uint32_t k = 1; k < mult; k++) {
            const uint8_t *set = c.mem + DEMO_OUT + (size_t)bank * DEMO_OUTB + (size_t)(k - 1) * DEMO_SET;
            halves4 mo[3];
            for (int i = 0; i < 3; i++) { mo[i].w = DEMO_MW; mo[i].h = DEMO_MH; mo[i].v = (const _Float16 *)(set + (size_t)i * DEMO_REGION); }
            const float T = (float)k / (float)mult;
            generate(rgb[REAL - 2], rgb[REAL - 1], mo, T, made);
            uint8_t *truth = malloc((size_t)SCENE_W * SCENE_H * 3);
            scene_draw(truth, (float)(REAL - 2) + T);
            const double q = demo_psnr(made, truth, (size_t)SCENE_W * SCENE_H * 3), again = demo_psnr(rgb[REAL - 2], truth, (size_t)SCENE_W * SCENE_H * 3);
            printf("    %u/%u: the generated frame %.1f dB from the truth (the frame before again: %.1f dB): %s\n", k, mult, q, again, q > again + 4 ? "good" : "BAD");
            bad |= !(q > again + 4);
            free(truth);
        }
    }
    free(made);
    client_bye(&c);
    return bad;
}

static int client_up(const char *path, int nets, char **id, const uint8_t *in8, const uint8_t *truth)
{
    client c = {.sock = -1};
    int memfd, bad = 0;
    if (client_open(&c, path, &memfd)) return 1;
    for (int b = 0; b < 2; b++) memcpy(c.mem + DEMO_IN + (size_t)b * DEMO_INB, in8, (size_t)DEMO_W / 2 * DEMO_H / 2 * 4);
    memcpy(c.mem + DEMO_TRUTH, truth, (size_t)DEMO_W * DEMO_H);
    for (int k = 0; k < nets; k++) {
        demo_msg m = {.type = k ? DEMO_NET : DEMO_HELLO, .a = DEMO_UP, .b = DEMO_SIZE};
        snprintf(m.text, sizeof m.text, "%s", id[k]);
        const double t = now_ms();
        int r = client_ask(&c, &m, k ? -1 : memfd, 170000);
        if (!k) close(memfd);
        if (r < 0) { printf("  %s: no answer\n", id[k]); bad = 1; break; }
        if (!r) { bad = 1; if (!k) break; continue; }
        printf("  %s ready: %u operations, prepared in %.0f ms (%.0f ms in all)\n", m.text, m.c, m.f[0], now_ms() - t);
        demo_msg f = {.type = DEMO_FRAME, .a = 1, .c = 0};
        if (client_ask(&c, &f, -1, 5000) != 1) { bad = 1; break; }
        printf("    against the 1080p truth: the NPU %.2f dB, bilinear %.2f dB\n", f.f[1], f.f[2]);
        double sum = 0, worst = 0;
        int n = 0;
        for (int i = 0; i < 31; i++) {
            f = (demo_msg){.type = DEMO_FRAME, .c = (uint32_t)(i % 2)};
            if (client_ask(&c, &f, -1, 5000) != 1) { bad = 1; break; }
            if (i) { sum += f.f[0]; n++; if (f.f[0] > worst) worst = f.f[0]; }
        }
        if (n) printf("    NPU %.2f ms a picture (mean of %d), longest %.2f\n", sum / n, n, worst);
    }
    client_bye(&c);
    return bad;
}

// one demo: the helper as root in one child, the client as the app's uid in another
static int round_of(long uid, const char *folder, int fg, int nets, char **id, uint8_t *const rgb[REAL], uint8_t *const grey[REAL], const uint8_t *in8, const uint8_t *truth)
{
    char uid_text[16], path[512];
    snprintf(uid_text, sizeof uid_text, "%ld", uid);
    snprintf(path, sizeof path, "%s/demo.sock", folder);
    fflush(stdout);
    const pid_t helper = fork();
    if (!helper) _exit(demo_serve(uid_text, folder) & 255);
    const pid_t app = fork();
    if (!app) {
        if (setgid((gid_t)uid) || setuid((uid_t)uid)) { printf("  client: cannot become uid %ld\n", uid); _exit(9); }
        _exit(fg ? client_fg(path, rgb, grey) : client_up(path, nets, id, in8, truth));
    }
    int s1 = 0, s2 = 0;
    waitpid(app, &s2, 0);
    waitpid(helper, &s1, 0);
    const int ok = WIFEXITED(s2) && !WEXITSTATUS(s2) && WIFEXITED(s1) && !WEXITSTATUS(s1);
    printf("  (helper: %s %d; client: %s %d)\n", WIFEXITED(s1) ? "exit" : "signal", WIFEXITED(s1) ? WEXITSTATUS(s1) : WTERMSIG(s1),
           WIFEXITED(s2) ? "exit" : "signal", WIFEXITED(s2) ? WEXITSTATUS(s2) : WTERMSIG(s2));
    return ok ? 0 : 1;
}

int serve_check(const char *uid_text, int nets, char **id)
{
    setvbuf(stdout, NULL, _IOLBF, 0);
    char *end;
    const long uid = strtol(uid_text, &end, 10);
    if (*end || uid < 10000 || getuid() != 0) { printf("SERVE-CHECK not tested: run as root with an unused app uid (10000 or more)\n"); return 2; }
    char folder[] = "/data/local/tmp/thor-npu-kit-check.XXXXXX";
    if (!mkdtemp(folder) || chown(folder, (uid_t)uid, (gid_t)uid)) { printf("SERVE-CHECK not tested: no socket folder (%s)\n", strerror(errno)); return 2; }
    // the scene: real frames 0 .. REAL - 1 for frame generation, and the upscaler's input and truth at t = 1.5
    uint8_t *rgb[REAL], *grey[REAL];
    for (int i = 0; i < REAL; i++) {
        rgb[i] = malloc((size_t)SCENE_W * SCENE_H * 3); grey[i] = malloc((size_t)SCENE_W * SCENE_H);
        scene_draw(rgb[i], (float)i);
        grey77(rgb[i], grey[i]);
    }
    uint8_t *big = malloc((size_t)SCENE_W * SCENE_H * 3), *small = malloc((size_t)SCENE_W / 2 * SCENE_H / 2 * 3);
    uint8_t *truth = malloc((size_t)SCENE_W * SCENE_H), *in8 = calloc((size_t)SCENE_W / 2 * SCENE_H / 2, 4);
    scene_draw(big, 1.5f);
    scene_half(big, small);
    for (size_t i = 0; i < (size_t)SCENE_W * SCENE_H; i++) truth[i] = scene_luma(big + 3 * i);
    for (size_t i = 0; i < (size_t)SCENE_W / 2 * SCENE_H / 2; i++) in8[4 * i] = scene_luma(small + 3 * i);
    free(big); free(small);

    int fg = 2, up = 2;
    if (access("Lossless.dll", R_OK)) printf("frame generation: not tested (no Lossless.dll here)\n");
    else { printf("frame generation through the helper:\n"); fg = round_of(uid, folder, 1, 0, NULL, rgb, grey, in8, truth); }
    if (nets < 1) printf("upscale: not tested (no network named)\n");
    else { printf("upscale through the helper:\n"); up = round_of(uid, folder, 0, nets, id, rgb, grey, in8, truth); }
    rmdir(folder);
    static const char *WORD[3] = {"ok", "FAILED", "not tested"};
    printf("SERVE-CHECK frame generation %s, upscale %s\n", WORD[fg], WORD[up]);
    return fg == 1 || up == 1;
}
