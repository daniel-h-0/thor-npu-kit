// SPDX-License-Identifier: GPL-3.0-or-later
// net.h: a 2x upscaling network in 8 bits, its reference, and the same network on the NPU through Qualcomm's AI Runtime (QAIRT 2.52).
#define _GNU_SOURCE
#include "net.h"

#include <dirent.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <link.h>
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static double now_ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (double)t.tv_sec * 1e3 + (double)t.tv_nsec / 1e6; }
// A note into a buffer of its own size, cut short if it must be (a note is for a person)
__attribute__((format(printf, 3, 4))) static void put(char *dst, size_t n, const char *fmt, ...)
{
    va_list a;
    va_start(a, fmt);
    vsnprintf(dst, n, fmt, a);
    va_end(a);
}

// ---- the file

static int find(const net_def *d, const char *name)   // -1: the input; -2: none
{
    if (!strcmp(name, "in8")) return -1;
    for (int i = 0; i < d->n; i++) if (!strcmp(d->node[i].name, name)) return i;
    return -2;
}
static int channels(const net_def *d, int i) { return i < 0 ? NET_IN_CH : d->node[i].ch; }
// A number that is the whole of its word, in lo..hi (a word that is not refuses its line: nothing is read in part)
static int whole_l(const char *s, long lo, long hi, long *v)
{
    char *e = NULL;
    if (!s) return 0;
    errno = 0;
    const long x = strtol(s, &e, 10);
    if (e == s || *e || errno || x < lo || x > hi) return 0;
    *v = x;
    return 1;
}
static int whole_f(const char *s, float *v)
{
    char *e = NULL;
    if (!s) return 0;
    const float x = strtof(s, &e);
    if (e == s || *e || !isfinite(x)) return 0;
    *v = x;
    return 1;
}

#define BAD(...) do { snprintf(why, n, __VA_ARGS__); ok = 0; goto next; } while (0)
int net_parse(const char *text, net_def *d, char *why, size_t n)
{
    memset(d, 0, sizeof *d);
    d->out = -2;
    d->sets = 1;
    int ok = 1, cur = 0, numbers0 = 0;   // the set the act and b lines go to; whether the first set has any yet
    for (int pass = 0; pass < 2 && ok; pass++) {
        const char *p = text;
        for (int line = 1; *p && ok; line++) {
            const char *e = strchr(p, '\n');
            size_t len = e ? (size_t)(e - p) : strlen(p);
            char *l = strndup(p, len), *save = NULL;
            p += len + (e != NULL);
            char *hash = strchr(l, '#');
            if (hash) *hash = 0;
            const char *op = strtok_r(l, " \t\r", &save);
            if (!op) goto next;
            const char *name = strtok_r(NULL, " \t\r", &save);
            if (!name || strlen(name) >= (strcmp(op, "id") ? NET_NAME : sizeof d->id)) BAD("line %d: no name, or a name too long", line);
            if (pass == 0) {
                if (!strcmp(op, "id")) { snprintf(d->id, sizeof d->id, "%s", name); goto whole; }
                if (!strcmp(op, "out")) { if ((d->out = find(d, name)) < 0) BAD("line %d: out %s: no such result", line, name); goto whole; }
                if (strcmp(op, "conv") && strcmp(op, "prelu") && strcmp(op, "add")) goto next;   // (the numbers: the second pass)
                if (d->n == NET_NODES) BAD("line %d: more than %d operations", line, NET_NODES);
                if (find(d, name) != -2) BAD("line %d: %s twice", line, name);
                net_node *x = &d->node[d->n];
                memset(x, 0, sizeof *x);
                snprintf(x->name, sizeof x->name, "%s", name);
                const char *a = strtok_r(NULL, " \t\r", &save);
                if (!a || (x->src = find(d, a)) == -2) BAD("line %d: %s reads %s, which comes later or not at all", line, name, a ? a : "nothing");
                x->src2 = -2;
                x->cin = channels(d, x->src);
                if (!strcmp(op, "conv")) {
                    const char *k = strtok_r(NULL, " \t\r", &save), *s = strtok_r(NULL, " \t\r", &save), *c = strtok_r(NULL, " \t\r", &save);
                    long kv = 0, cv = 0;
                    x->kind = 'c';
                    if (!whole_l(k, 1, 5, &kv) || (kv != 1 && kv != 3 && kv != 5) || !s || strcmp(s, "1") || !whole_l(c, 1, 64, &cv))
                        BAD("line %d: conv %s: kernel 1, 3 or 5, stride 1 and 1 to 64 channels only", line, name);
                    x->k = (int)kv; x->ch = (int)cv;
                } else if (!strcmp(op, "prelu")) {
                    x->kind = 'p'; x->ch = x->cin;
                } else {
                    const char *b = strtok_r(NULL, " \t\r", &save);
                    x->kind = 'a'; x->ch = x->cin;
                    if (!b || (x->src2 = find(d, b)) == -2 || channels(d, x->src2) != x->ch) BAD("line %d: add %s: two results of the same channels", line, name);
                }
                d->n++;
                goto whole;
            }
            // the numbers
            if (!strcmp(op, "ranges")) {
                const char *r = strtok_r(NULL, " \t\r", &save);
                char *end = NULL;
                const long rows = r ? strtol(r, &end, 10) : -1;
                if (!r || *end || rows < 0 || rows > 1 << 16 || strtok_r(NULL, " \t\r", &save)) BAD("line %d: ranges %s: one number of rows", line, name);
                if (rows == 0 && cur == 0 && !numbers0 && !d->set_name[0][0]) { snprintf(d->set_name[0], sizeof d->set_name[0], "%s", name); goto next; }
                if (d->sets == NET_SETS) BAD("line %d: ranges %s: more than %d sets", line, name, NET_SETS);
                if (rows <= d->set_rows[cur]) BAD("line %d: ranges %s: %ld rows, not more than the set before", line, name, rows);
                cur = d->sets++;
                d->set_rows[cur] = (int)rows;
                snprintf(d->set_name[cur], sizeof d->set_name[cur], "%s", name);
                goto next;
            }
            int i = find(d, name);
            if (!strcmp(op, "act")) {
                const char *s = strtok_r(NULL, " \t\r", &save), *o = strtok_r(NULL, " \t\r", &save);
                if (i == -2 || !s || !o) BAD("line %d: act %s: no such tensor, or no scale and offset", line, name);
                qnn_scale_offset *enc = i < 0 ? &d->in[cur] : &d->node[i].enc[cur];
                if (enc->scale > 0) BAD("line %d: act %s twice in a set", line, name);
                float sv = 0;
                long ov = 0;
                if (!whole_f(s, &sv) || !(sv > 0) || !whole_l(o, -255, 0, &ov)) BAD("line %d: act %s: a scale above 0 and an offset of 0 to -255", line, name);
                enc->scale = sv; enc->offset = (int32_t)ov;
                numbers0 |= cur == 0;
                goto whole;
            }
            if (strcmp(op, "w") && strcmp(op, "v") && strcmp(op, "b") && strcmp(op, "alpha")) {
                if (strcmp(op, "id") && strcmp(op, "out") && strcmp(op, "conv") && strcmp(op, "prelu") && strcmp(op, "add")) BAD("line %d: unknown item %s", line, op);
                goto next;
            }
            if (i < 0) BAD("line %d: %s %s: no such operation", line, op, name);
            if (cur > 0 && strcmp(op, "b")) BAD("line %d: %s %s: a later set has act and b lines only", line, op, name);
            net_node *x = &d->node[i];
            if (op[0] == 'a') {
                if (x->kind != 'p' || x->alpha) BAD("line %d: alpha %s: not a PReLU, or twice", line, name);
                const char *s = strtok_r(NULL, " \t\r", &save), *o = strtok_r(NULL, " \t\r", &save);
                float sv = 0;
                long ov = 0;
                if (!whole_f(s, &sv) || !(sv > 0) || !whole_l(o, INT32_MIN, INT32_MAX, &ov)) BAD("line %d: alpha %s: a scale above 0 and an offset", line, name);
                x->slope.scale = sv; x->slope.offset = (int32_t)ov;
                x->alpha = malloc((size_t)x->ch);
                for (int c = 0; c < x->ch; c++) {
                    long b = 0;
                    if (!whole_l(strtok_r(NULL, " \t\r", &save), 0, 255, &b)) BAD("line %d: alpha %s: %d bytes of 0..255", line, name, x->ch);
                    x->alpha[c] = (uint8_t)b;
                }
                goto whole;
            }
            if (x->kind != 'c') BAD("line %d: %s %s: not a convolution", line, op, name);
            if (op[0] == 'w') {
                if (x->wscale) BAD("line %d: w %s twice", line, name);
                x->wscale = malloc(sizeof(float) * (size_t)x->ch);
                for (int c = 0; c < x->ch; c++)
                    if (!whole_f(strtok_r(NULL, " \t\r", &save), &x->wscale[c]) || !(x->wscale[c] > 0)) BAD("line %d: w %s: %d scales above 0", line, name, x->ch);
            } else if (op[0] == 'v') {
                if (x->v) BAD("line %d: v %s twice", line, name);
                size_t m = (size_t)x->k * x->k * x->cin * x->ch;
                x->v = malloc(m);
                for (size_t c = 0; c < m; c++) {
                    long b = 0;
                    if (!whole_l(strtok_r(NULL, " \t\r", &save), -128, 127, &b)) BAD("line %d: v %s: %zu weights of -128..127", line, name, m);
                    x->v[c] = (int8_t)b;
                }
            } else {
                if (x->bias[cur]) BAD("line %d: b %s twice in a set", line, name);
                int32_t *b = x->bias[cur] = malloc(sizeof(int32_t) * (size_t)x->ch);
                for (int c = 0; c < x->ch; c++) {
                    long v = 0;
                    if (!whole_l(strtok_r(NULL, " \t\r", &save), INT32_MIN, INT32_MAX, &v)) BAD("line %d: b %s: %d whole values", line, name, x->ch);
                    b[c] = (int32_t)v;
                }
                numbers0 |= cur == 0;
            }
        whole:   // (every line: nothing after its last word)
            if (strtok_r(NULL, " \t\r", &save)) BAD("line %d: %s %s: too many values", line, op, name);
        next:
            free(l);
        }
    }
    if (!ok) { net_free(d); return 0; }
    if (!d->id[0] || d->n == 0 || d->out < 0) { snprintf(why, n, "no id, no operation or no out"); net_free(d); return 0; }
    for (int s = 0; s < d->sets; s++) {
        const char *in_set = d->sets > 1 ? " in the set " : "", *set = d->sets > 1 ? d->set_name[s] : "";
        if (!(d->in[s].scale > 0)) { snprintf(why, n, "no act for in8%s%s", in_set, set); net_free(d); return 0; }
        for (int i = 0; i < d->n; i++) {
            const net_node *x = &d->node[i];
            if (!(x->enc[s].scale > 0) || (x->kind == 'c' && (!x->wscale || !x->v || !x->bias[s])) || (x->kind == 'p' && !x->alpha)) {
                snprintf(why, n, "%s has not all its numbers%s%s", x->name, in_set, set); net_free(d); return 0;
            }
        }
    }
    if (d->node[d->out].ch != NET_OUT_CH) { snprintf(why, n, "the answer has %d channels, not 4", d->node[d->out].ch); net_free(d); return 0; }
    return 1;
}
#undef BAD

void net_free(net_def *d)
{
    for (int i = 0; i < NET_NODES; i++) {
        free(d->node[i].wscale); free(d->node[i].v); free(d->node[i].alpha);
        for (int s = 0; s < NET_SETS; s++) free(d->node[i].bias[s]);
    }
    memset(d, 0, sizeof *d);
}

int net_set_for(const net_def *d, int h)
{
    int s = 0;
    while (s + 1 < d->sets && h >= d->set_rows[s + 1]) s++;
    return s;
}

// ---- the reference

static float real_of(qnn_scale_offset e, uint8_t q) { return ((float)q + (float)e.offset) * e.scale; }
static uint8_t code_of(qnn_scale_offset e, float y)
{
    float q = rintf(y / e.scale) - (float)e.offset;
    return (uint8_t)(q < 0.f ? 0.f : q > 255.f ? 255.f : q);
}
static void conv_real(const net_node *c, const int32_t *bias, qnn_scale_offset ein, const uint8_t *in, int h, int w, float *real)
{
    const int k = c->k, r = (k - 1) / 2, ci = c->cin, co = c->ch;
    int32_t acc[64];
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            for (int o = 0; o < co; o++) acc[o] = bias[o];
            for (int ky = 0; ky < k; ky++) {
                const int sy = y + ky - r;
                if (sy < 0 || sy >= h) continue;
                for (int kx = 0; kx < k; kx++) {
                    const int sx = x + kx - r;
                    if (sx < 0 || sx >= w) continue;   // (zero padding: a real 0, which adds nothing)
                    const uint8_t *px = in + ((size_t)sy * w + sx) * ci;
                    const int8_t *wv = c->v + (size_t)(ky * k + kx) * ci * co;
                    for (int i = 0; i < ci; i++) {
                        const int32_t xv = (int32_t)px[i] + ein.offset;
                        if (!xv) continue;
                        const int8_t *wr = wv + (size_t)i * co;
                        for (int o = 0; o < co; o++) acc[o] += xv * wr[o];
                    }
                }
            }
            float *out = real + ((size_t)y * w + x) * co;
            for (int o = 0; o < co; o++) out[o] = (float)((double)ein.scale * c->wscale[o] * acc[o]);
        }
}
void net_ref(const net_def *d, int i, const uint8_t *const in[2], const float *pre, int h, int w, uint8_t *out, float *real)
{
    const net_node *x = &d->node[i];
    const int s = net_set_for(d, h);
    const size_t m = (size_t)h * w * x->ch;
    float *y = real ? real : malloc(m * sizeof(float));
    const qnn_scale_offset ea = x->src < 0 ? d->in[s] : d->node[x->src].enc[s];
    if (x->kind == 'c') conv_real(x, x->bias[s], ea, in[0], h, w, y);
    else if (x->kind == 'a') {
        const qnn_scale_offset eb = x->src2 < 0 ? d->in[s] : d->node[x->src2].enc[s];
        for (size_t j = 0; j < m; j++) y[j] = real_of(ea, in[0][j]) + real_of(eb, in[1][j]);
    } else {
        float slope[64];
        for (int c = 0; c < x->ch; c++) slope[c] = ((float)x->alpha[c] + (float)x->slope.offset) * x->slope.scale;
        for (size_t j = 0; j < m; j++) {
            const float v = pre ? pre[j] : real_of(ea, in[0][j]);
            y[j] = v >= 0.f ? v : slope[j % (size_t)x->ch] * v;
        }
    }
    for (size_t j = 0; j < m; j++) out[j] = code_of(x->enc[s], y[j]);
    if (!real) free(y);
}
void net_ref_all(const net_def *d, const uint8_t *in8, int h, int w, uint8_t *answer)
{
    uint8_t *res[NET_NODES] = {0};
    float *pre = NULL;   // the last convolution's real result, for a PReLU right after it
    int pre_of = -2;
    for (int i = 0; i < d->n; i++) {
        const net_node *x = &d->node[i];
        const uint8_t *in[2] = {x->src < 0 ? in8 : res[x->src], x->src2 < 0 ? in8 : x->src2 >= 0 ? res[x->src2] : NULL};
        res[i] = malloc((size_t)h * w * x->ch);
        if (x->kind == 'c') {
            pre = realloc(pre, (size_t)h * w * x->ch * sizeof(float));
            net_ref(d, i, in, NULL, h, w, res[i], pre);
            pre_of = i;
        } else net_ref(d, i, in, x->kind == 'p' && x->src == pre_of ? pre : NULL, h, w, res[i], NULL);
    }
    memcpy(answer, res[d->out], (size_t)h * w * NET_OUT_CH);
    for (int i = 0; i < d->n; i++) free(res[i]);
    free(pre);
}
void net_unpack(const uint8_t *answer, int h, int w, uint8_t *y2)
{
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++)
            for (int c = 0; c < 4; c++) y2[(size_t)(2 * y + c / 2) * 2 * w + 2 * x + c % 2] = answer[((size_t)y * w + x) * 4 + c];
}

// ---- on the NPU

static void on_qnn_log(const char *fmt, uint32_t level, uint64_t time, va_list args)
{
    (void)time;
    if (level > 2) return;   // errors and warnings
    char line[300];
    vsnprintf(line, sizeof line, fmt, args);
    for (char *c = line; *c; c++) if (*c == '\n' || *c == '\r') *c = ' ';
    printf("  qnn[%u] %s\n", level, line);
}

// The folder of a loaded file: its real path's directory
static int folder_of(const char *file, char *dir, size_t n)
{
    char real[PATH_MAX];
    if (!file || !realpath(file, real)) return -1;
    char *slash = strrchr(real, '/');
    if (!slash) return -1;
    *slash = 0;
    snprintf(dir, n, "%s", real);
    return 0;
}

int net_runtime_open(net_runtime *rt, const char *dir, char *why, size_t n)
{
    memset(rt, 0, sizeof *rt);
    if (!realpath(dir, rt->dir)) { snprintf(why, n, "no folder %s", dir); return 10; }
    void *h = dlopen("libQnnHtp.so", RTLD_NOW | RTLD_GLOBAL);
    qnn_get_providers get = h ? (qnn_get_providers)dlsym(h, "QnnInterface_getProviders") : NULL;
    const qnn_provider **list = NULL;
    uint32_t count = 0;
    if (!get || get(&list, &count) || !count) { snprintf(why, n, "Qualcomm's QNN runtime is not with the app (%s)", h ? "no interface" : dlerror()); return 10; }
    Dl_info di;
    char from[PATH_MAX] = "?";
    if (!dladdr((void *)get, &di) || folder_of(di.dli_fname, from, sizeof from) || strcmp(from, rt->dir)) {
        snprintf(why, n, "QNN came from %s, not from the app's runtime in %s", from, rt->dir);
        return 10;
    }
    rt->m = qnn_more_of(list[0]);
    rt->minor = list[0]->core[1];
    if (!rt->m) { snprintf(why, n, "QNN interface %u.%u: the app needs 2.%d or later (QAIRT 2.52)", list[0]->core[0], rt->minor, QNN_MORE_MINOR); return 10; }
    rt->f = qnn_functions_of(list[0]);
    const char *build = "?";
    if (rt->f.backend_build_id) rt->f.backend_build_id(&build);
    snprintf(rt->build, sizeof rt->build, "%s", build ? build : "?");
    if (rt->f.log_create && rt->f.log_create(on_qnn_log, 2, &rt->log)) rt->log = NULL;
    qnn_rc rc;
    if ((rc = rt->f.backend_create(rt->log, NULL, &rt->backend))) { snprintf(why, n, "QNN error %d", (int)(rc & 0xffff)); net_runtime_close(rt); return 1; }
    if ((rc = rt->m->device_create(rt->log, NULL, &rt->device))) { snprintf(why, n, "QNN error %d: is the NPU on?", (int)(rc & 0xffff)); net_runtime_close(rt); return 2; }
    // The performance vote (the one the reference times were taken with)
    void *infra = NULL;
    const qnn_htp_infrastructure *hi = NULL;
    if (!rt->m->device_infrastructure(&infra) && infra) hi = infra;
    if (hi && hi->type == 0 && hi->perf.create_id && hi->perf.set_power && !hi->perf.create_id(0, 0, &rt->power_id)) {
        qnn_power dcvs, lat, poll;
        memset(&dcvs, 0, sizeof dcvs); memset(&lat, 0, sizeof lat); memset(&poll, 0, sizeof poll);
        dcvs.option = QNN_POWER_DCVS_V3;
        qnn_dcvs_v3 *v = &dcvs.u.dcvs;
        v->context = rt->power_id;
        v->set_dcvs = 1; v->dcvs = 0;
        v->mode = QNN_POWER_MODE_PERFORMANCE;
        v->set_sleep_latency = 1; v->sleep_latency = 40;
        v->set_sleep_disable = 1; v->sleep_disable = 1;
        v->set_bus = 1; v->bus_min = v->bus_target = v->bus_max = QNN_VCORNER_MAX;
        v->set_core = 1; v->core_min = v->core_target = v->core_max = QNN_VCORNER_MAX;
        lat.option = QNN_POWER_RPC_LATENCY; lat.u.value = 100;
        poll.option = QNN_POWER_RPC_POLLING; poll.u.value = 9999;
        const void *cfg[] = {&dcvs, &lat, &poll, NULL};
        rt->power = !hi->perf.set_power(rt->power_id, cfg);
        if (!rt->power) hi->perf.destroy_id(rt->power_id);
    }
    if (!rt->power) { snprintf(why, n, "the NPU refused the performance vote"); net_runtime_close(rt); return 11; }
    void *rpc = dlopen("libcdsprpc.so", RTLD_NOW);
    if (rpc) {
        rt->rpc_alloc = (void *(*)(int, uint32_t, int))dlsym(rpc, "rpcmem_alloc");
        rt->rpc_free = (void (*)(void *))dlsym(rpc, "rpcmem_free");
        rt->rpc_to_fd = (int (*)(void *))dlsym(rpc, "rpcmem_to_fd");
    }
    if (!rt->rpc_alloc || !rt->rpc_free || !rt->rpc_to_fd) { snprintf(why, n, "no rpcmem in libcdsprpc.so"); net_runtime_close(rt); return 12; }
    return 0;
}

typedef struct { const char *dir; char *why; size_t n; int bad; } own_walk;
static int own_one(struct dl_phdr_info *info, size_t size, void *data)
{
    (void)size;
    own_walk *w = data;
    const char *base = info->dlpi_name ? strrchr(info->dlpi_name, '/') : NULL;
    if (!base || strncmp(base + 1, "libQnn", 6)) return 0;
    char from[PATH_MAX];
    if (folder_of(info->dlpi_name, from, sizeof from) || strcmp(from, w->dir)) { snprintf(w->why, w->n, "%s", info->dlpi_name); w->bad = 1; return 1; }
    return 0;
}
int net_runtime_own(const net_runtime *rt, char *why, size_t n)
{
    own_walk w = {rt->dir, why, n, 0};
    dl_iterate_phdr(own_one, &w);
    return w.bad;
}

typedef struct { const char *file; int found; } loaded_walk;
static int loaded_one(struct dl_phdr_info *info, size_t size, void *data)
{
    (void)size;
    loaded_walk *w = data;
    const char *base = info->dlpi_name ? strrchr(info->dlpi_name, '/') : NULL;
    base = base ? base + 1 : info->dlpi_name;
    return (w->found = base && !strcmp(base, w->file));
}

void net_runtime_close(net_runtime *rt)
{
    const qnn_htp_infrastructure *hi = NULL;
    void *infra = NULL;
    if (rt->power && rt->m && !rt->m->device_infrastructure(&infra) && infra) hi = infra;
    if (hi && hi->perf.destroy_id) hi->perf.destroy_id(rt->power_id);
    if (rt->device && rt->m) rt->m->device_free(rt->device);
    if (rt->backend && rt->f.backend_free) rt->f.backend_free(rt->backend);
    if (rt->log && rt->f.log_free) rt->f.log_free(rt->log);
    rt->power = 0; rt->device = rt->backend = rt->log = NULL;
}

int net_encoding = NET_ENC_FILE;

// The dimensions and encodings a tensor points to stay here until the network is freed
typedef struct {
    uint8_t *wu[NET_NODES];   // the weights as given to QNN, when not the file's own bytes
    uint32_t dims[NET_NODES][4], wdims[NET_NODES][4], bdims[NET_NODES][1], adims[NET_NODES][4];
    qnn_scale_offset wso[NET_NODES][64], bso[NET_NODES][64];
    uint32_t in_dims[4], two[1], pads[2], ones[2], pad[NET_NODES][4];
    char names[NET_NODES][5][NET_NAME + 8];
    qnn_htp_mem shared[2];
    void *payload;           // a kept network: its binary form, and QNN's System context that read it (while the network is in use)
    qnn_handle sys_context;
    uint32_t kept_dims[2][8];   // and its input's and answer's shapes, as QNN lists them
} keep_t;

static const char GRAPH[] = "upscale";   // the network's one graph

static qnn_tensor tensor(const char *name, uint32_t type, uint32_t data_type, uint32_t rank, uint32_t *dims, void *data, uint32_t bytes)
{
    qnn_tensor t = {.version = 1, .name = name, .type = type, .data_type = data_type, .rank = rank, .dims = dims, .data = data, .bytes = bytes};
    if (data_type == QNN_U32) t.q.defined = t.q.encoding = QNN_UNDEFINED;
    else { t.q.defined = 1; t.q.encoding = QNN_SCALE_OFFSET; t.q.u.so.scale = 1.f; }
    return t;
}
static void per_axis(qnn_tensor *t, int32_t axis, uint32_t count, const qnn_scale_offset *so)
{
    t->q.defined = 1; t->q.encoding = QNN_AXIS_SCALE_OFFSET;
    memset(&t->q.u, 0, sizeof t->q.u);
    t->q.u.axis.axis = axis; t->q.u.axis.n = count; t->q.u.axis.so = so;
}

// The answer-only network's input and answer: windows of one rpcmem block, registered so that the DSP reads and writes it in place
static int share(net_graph *g, const net_def *d, char *why, size_t n)
{
    const net_runtime *rt = g->rt;
    keep_t *k = g->keep;
    const size_t bytes = (size_t)g->h * g->w * NET_IN_CH;
    g->out_off = (bytes + 4095) & ~(size_t)4095;
    g->mem_size = (g->out_off + bytes + 4095) & ~(size_t)4095;
    g->mem = rt->rpc_alloc(25 /* the system heap */, 1 /* the default flags */, (int)g->mem_size);
    g->fd = g->mem ? rt->rpc_to_fd(g->mem) : -1;
    if (!g->mem || g->fd < 0) { snprintf(why, n, "rpcmem refused %zu bytes", g->mem_size); return -1; }
    memset(g->mem, 0, g->mem_size);
    for (int j = 0; j < 2; j++) {
        qnn_htp_mem *hm = &k->shared[j];
        memset(hm, 0, sizeof *hm);
        hm->type = QNN_HTP_SHARED_BUFFER; hm->size = g->mem_size; hm->fd = g->fd; hm->offset = j ? g->out_off : 0;
        qnn_mem_descriptor md;
        memset(&md, 0, sizeof md);
        const qnn_tensor *t = j ? &g->res[d->out] : &g->in;   // registered as the tensor is described (a kept one: as QNN lists it)
        md.ndim = t->rank; md.dims = t->dims; md.data_type = t->data_type; md.mem_type = QNN_MEM_CUSTOM; md.u.custom = hm;
        const qnn_rc rc = rt->m->mem_register(g->context, &md, 1, j ? &g->hout : &g->hin);
        if (rc) { snprintf(why, n, "QNN error %d registering the %s", (int)(rc & 0xffff), j ? "answer" : "input"); if (j) g->hout = NULL; else g->hin = NULL; return -1; }
    }
    return 0;
}

// A kept network for the next time: QNN's binary form of the finalized context, written to path
static void keep_binary(const net_graph *g, const char *path, uint64_t hash, int *saved, char *note, size_t n)
{
    const net_runtime *rt = g->rt;
    qnn_context_binary_size_fn size_of = NULL;
    qnn_context_binary_fn binary = NULL;
    memcpy(&size_of, &rt->f.context_binary_size, sizeof size_of);
    memcpy(&binary, &rt->f.context_binary, sizeof binary);
    uint64_t size = 0, written = 0;
    qnn_rc rc;
    if (!size_of || !binary) { put(note, n, "this QNN gives no binary form: not kept"); return; }
    if ((rc = size_of(g->context, &size)) || !size || size > (uint64_t)1 << 30) { put(note, n, "QNN gave no binary form's size (error %d): not kept", (int)(rc & 0xffff)); return; }
    void *buf = malloc((size_t)size);
    if (!buf) { put(note, n, "out of memory for %llu bytes: not kept", (unsigned long long)size); return; }
    if ((rc = binary(g->context, buf, size, &written)) || !written || written > size)
        put(note, n, "QNN gave no binary form (error %d): not kept", (int)(rc & 0xffff));
    else *saved = !net_kept_write(path, rt->build, hash, g->h, g->w, net_encoding, buf, (size_t)written, note, n);
    free(buf);
}

#define STEP(where_, call) do { if ((rc = (call))) { where = (where_); goto fail; } } while (0)
// The network built and prepared; keep_path: kept there too, after its finalize and before its memory is shared
static int build(net_graph *g, const net_runtime *rt, const net_def *d, int h, int w, int read_all, const char *keep_path, uint64_t hash,
                 int *saved, char *keep_note, size_t kn, char *why, size_t n)
{
    enum { T = QNN_TENSOR_SIZE_2 };   // (interface 2.41: tensors of version 2's size)
    memset(g, 0, sizeof *g);
    g->rt = rt; g->h = h; g->w = w; g->fd = -1;
    const int s = g->set = net_set_for(d, h);
    keep_t *k = g->keep = calloc(1, sizeof *k);
    if (!k) { put(why, n, "out of memory"); return 99; }
    const qnn_functions *f = &rt->f;
    qnn_rc rc = 0;
    int where = 0;
    const double t0 = now_ms();
    STEP(3, f->context_create(rt->backend, rt->device, NULL, &g->context));
    STEP(3, f->graph_create(g->context, GRAPH, NULL, &g->graph));
    k->in_dims[0] = 1; k->in_dims[1] = (uint32_t)h; k->in_dims[2] = (uint32_t)w; k->in_dims[3] = NET_IN_CH;
    k->two[0] = 2; k->pads[0] = 2; k->pads[1] = 2; k->ones[0] = k->ones[1] = 1;
    g->in = tensor("in8", QNN_APP_WRITE, QNN_U8Q, 4, k->in_dims, NULL, 0);
    g->in.q.u.so = d->in[s];
    STEP(4, f->tensor_create_graph(g->graph, &g->in));
    for (int i = 0; i < d->n; i++) {
        const net_node *x = &d->node[i];
        char (*nm)[NET_NAME + 8] = k->names[i];
        snprintf(nm[0], sizeof nm[0], "%s_w", x->name); snprintf(nm[1], sizeof nm[1], "%s_b", x->name);
        snprintf(nm[2], sizeof nm[2], "%s_s", x->name); snprintf(nm[3], sizeof nm[3], "%s_p", x->name); snprintf(nm[4], sizeof nm[4], "op_%s", x->name);
        uint32_t *dims = k->dims[i];
        dims[0] = 1; dims[1] = (uint32_t)h; dims[2] = (uint32_t)w; dims[3] = (uint32_t)x->ch;
        g->read[i] = read_all || i == d->out;
        uint8_t ins[3 * sizeof(qnn_tensor)] = {0}, outs[sizeof(qnn_tensor)] = {0}, params[2 * sizeof(qnn_param)] = {0};
        memcpy(ins, x->src < 0 ? &g->in : &g->res[x->src], T);
        qnn_op op = {.version = 1, .name = nm[4], .package = "qti.aisw", .nin = 1, .in = ins, .nout = 1, .out = outs};
        if (x->kind == 'c') {
            const qnn_scale_offset ein = x->src < 0 ? d->in[s] : d->node[x->src].enc[s];
            const int unsig = net_encoding & NET_ENC_U8;
            const uint32_t nw = (uint32_t)(x->k * x->k * x->cin * x->ch);
            void *wdata = x->v;
            if (unsig) {   // the same numbers, offset by 128
                if (!(k->wu[i] = malloc(nw))) { put(why, n, "out of memory"); net_graph_free(g); return 99; }
                for (uint32_t j = 0; j < nw; j++) k->wu[i][j] = (uint8_t)(x->v[j] + 128);
                wdata = k->wu[i];
            }
            for (int o = 0; o < x->ch; o++) {
                k->wso[i][o].scale = x->wscale[o]; k->wso[i][o].offset = unsig ? -128 : 0;
                k->bso[i][o].scale = ein.scale * x->wscale[o];
            }
            k->wdims[i][0] = k->wdims[i][1] = (uint32_t)x->k; k->wdims[i][2] = (uint32_t)x->cin; k->wdims[i][3] = (uint32_t)x->ch;
            k->bdims[i][0] = (uint32_t)x->ch;
            const uint32_t r = (uint32_t)(x->k - 1) / 2;
            for (int j = 0; j < 4; j++) k->pad[i][j] = r;
            qnn_tensor t[4] = {tensor(nm[0], QNN_STATIC, unsig ? QNN_U8Q : QNN_S8Q, 4, k->wdims[i], wdata, nw),
                               tensor(nm[1], QNN_STATIC, QNN_S32Q, 1, k->bdims[i], x->bias[s], 4u * (uint32_t)x->ch),
                               tensor(nm[2], QNN_STATIC, QNN_U32, 1, k->two, k->ones, 8),
                               tensor(nm[3], QNN_STATIC, QNN_U32, 2, k->pads, k->pad[i], 16)};
            per_axis(&t[0], 3, (uint32_t)x->ch, k->wso[i]);
            per_axis(&t[1], 0, (uint32_t)x->ch, k->bso[i]);
            for (int j = 0; j < 4; j++) STEP(5, f->tensor_create_graph(g->graph, &t[j]));
            memcpy(ins + T, &t[0], T); memcpy(ins + 2 * T, &t[1], T);
            static const char *PNAME[2] = {"stride", "pad_amount"};
            for (int j = 0; j < 2; j++) {
                qnn_param p = {.type = 1, .name = PNAME[j]};
                memcpy(&p.u.tensor, &t[2 + j], T);
                memcpy(params + (size_t)j * QNN_PARAM_SIZE(T), &p, QNN_PARAM_SIZE(T));
            }
            op.op = "Conv2d"; op.nin = 3; op.nparams = 2; op.params = params;
        } else if (x->kind == 'p') {
            k->adims[i][0] = k->adims[i][1] = k->adims[i][2] = 1; k->adims[i][3] = (uint32_t)x->ch;
            qnn_tensor a = tensor(nm[0], QNN_STATIC, QNN_U8Q, 4, k->adims[i], x->alpha, (uint32_t)x->ch);
            a.q.u.so = x->slope;
            STEP(5, f->tensor_create_graph(g->graph, &a));
            memcpy(ins + T, &a, T);
            op.op = "Prelu"; op.nin = 2;
        } else {
            memcpy(ins + T, x->src2 < 0 ? &g->in : &g->res[x->src2], T);
            op.op = "ElementWiseAdd"; op.nin = 2;
        }
        g->res[i] = tensor(x->name, g->read[i] ? QNN_APP_READ : QNN_NATIVE, QNN_U8Q, 4, dims, NULL, 0);
        g->res[i].q.u.so = x->enc[s];
        STEP(6, f->tensor_create_graph(g->graph, &g->res[i]));
        memcpy(outs, &g->res[i], T);
        STEP(7, f->graph_add_node(g->graph, op));
    }
    STEP(8, f->graph_finalize(g->graph, NULL, NULL));
    if (keep_path && !read_all) keep_binary(g, keep_path, hash, saved, keep_note, kn);
    if (!read_all && share(g, d, why, n)) { net_graph_free(g); return 12; }
    g->prepare_ms = now_ms() - t0;
    return 0;
fail:
    put(why, n, "QNN error %d", (int)(rc & 0xffff) ? (int)(rc & 0xffff) : -1);
    net_graph_free(g);
    return where;
}
#undef STEP

int net_graph_build(net_graph *g, const net_runtime *rt, const net_def *d, int h, int w, int read_all, char *why, size_t n)
{
    return build(g, rt, d, h, w, read_all, NULL, 0, NULL, NULL, 0, why, n);
}

// ---- kept networks

enum { KEPT_FORMAT = 1, GRAPH_FORM = 1 };   // the file's layout; how build() makes the graph (raise it when that changes: kept ones go)
#define KEPT_MAGIC "QNNKEPT\n"
#define KEPT_LIMIT ((uint64_t)256 << 20)
typedef struct {
    char magic[8];
    uint32_t format, h, w, encoding;
    uint64_t hash, size, sum;   // what made the network; the payload's length and hash
    char build[96];             // QNN's build id
} kept_head;
_Static_assert(sizeof(kept_head) == 144, "the kept file's header");

static uint64_t fnv(uint64_t k, const void *p, size_t n)
{
    const uint8_t *b = p;
    for (size_t i = 0; i < n; i++) { k ^= b[i]; k *= 1099511628211ull; }
    return k;
}
#define FNV0 1469598103934665603ull

uint64_t net_kept_hash(const net_def *d, int h, int w, int encoding)
{
    const int s = net_set_for(d, h);
    const int32_t head[] = {KEPT_FORMAT, GRAPH_FORM, h, w, encoding, d->n, d->out};
    uint64_t k = fnv(FNV0, head, sizeof head);
    k = fnv(k, d->id, strlen(d->id) + 1);
    k = fnv(k, &d->in[s], sizeof d->in[s]);
    for (int i = 0; i < d->n; i++) {
        const net_node *x = &d->node[i];
        const int32_t shape[] = {x->kind, x->src, x->src2, x->k, x->cin, x->ch};
        k = fnv(k, shape, sizeof shape);
        k = fnv(k, x->name, strlen(x->name) + 1);
        k = fnv(k, &x->enc[s], sizeof x->enc[s]);
        if (x->kind == 'c') {
            k = fnv(k, x->wscale, sizeof(float) * (size_t)x->ch);
            k = fnv(k, x->v, (size_t)x->k * x->k * x->cin * x->ch);
            k = fnv(k, x->bias[s], sizeof(int32_t) * (size_t)x->ch);
        } else if (x->kind == 'p') {
            k = fnv(k, &x->slope, sizeof x->slope);
            k = fnv(k, x->alpha, (size_t)x->ch);
        }
    }
    return k;
}

static int write_all(int fd, const void *p, size_t n)
{
    for (const char *c = p; n;) {
        const ssize_t r = write(fd, c, n);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) return 0;
        c += r; n -= (size_t)r;
    }
    return 1;
}
static int read_all(int fd, void *p, size_t n)
{
    for (char *c = p; n;) {
        const ssize_t r = read(fd, c, n);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) return 0;
        c += r; n -= (size_t)r;
    }
    return 1;
}

int net_kept_write(const char *path, const char *build_id, uint64_t hash, int h, int w, int encoding, const void *payload, size_t size,
                   char *note, size_t n)
{
    kept_head hd;
    memset(&hd, 0, sizeof hd);
    memcpy(hd.magic, KEPT_MAGIC, sizeof hd.magic);
    hd.format = KEPT_FORMAT; hd.h = (uint32_t)h; hd.w = (uint32_t)w; hd.encoding = (uint32_t)encoding;
    hd.hash = hash; hd.size = size; hd.sum = fnv(FNV0, payload, size);
    snprintf(hd.build, sizeof hd.build, "%s", build_id);
    char part[PATH_MAX];   // written aside under a name of this process's own (two keeping the same network never share it), then renamed
    if ((size_t)snprintf(part, sizeof part, "%s.%ld.part", path, (long)getpid()) >= sizeof part) { put(note, n, "the path is too long: not kept"); return -1; }
    const int fd = open(part, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0) { put(note, n, "%s cannot be written (%s): not kept", part, strerror(errno)); return -1; }
    int ok = write_all(fd, &hd, sizeof hd) && write_all(fd, payload, size) && !fsync(fd);
    int e = errno;
    ok = !close(fd) && ok;
    if (ok && rename(part, path)) { ok = 0; e = errno; }
    if (!ok) { unlink(part); put(note, n, "%s could not be written (%s): not kept", path, strerror(e)); return -1; }
    put(note, n, "kept as %s (%zu bytes)", path, size);
    return 0;
}

int net_kept_read(const char *path, const char *build_id, uint64_t hash, int h, int w, int encoding, void **payload, size_t *size,
                  char *note, size_t n)
{
    *payload = NULL; *size = 0;
    const int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) {
        if (errno == ENOENT) { put(note, n, "no network kept as %s", path); return NET_KEPT_MISSING; }
        put(note, n, "%s cannot be opened (%s)", path, strerror(errno)); return NET_KEPT_UNREADABLE;
    }
    struct stat st;
    kept_head hd;
    int r = NET_KEPT_UNREADABLE;
    char build[sizeof hd.build];
    snprintf(build, sizeof build, "%s", build_id);
    if (fstat(fd, &st) || !S_ISREG(st.st_mode)) put(note, n, "%s is not a file", path);
    else if ((uint64_t)st.st_size < sizeof hd || !read_all(fd, &hd, sizeof hd)) put(note, n, "%s is truncated (%lld bytes, shorter than its header)", path, (long long)st.st_size);
    else if (memcmp(hd.magic, KEPT_MAGIC, sizeof hd.magic)) put(note, n, "%s is not a kept network", path);
    else if (hd.format != KEPT_FORMAT) put(note, n, "%s is kept in another format (%u)", path, hd.format);
    else if (hd.build[sizeof hd.build - 1] = 0, strcmp(hd.build, build)) {
        r = NET_KEPT_OTHER_QAIRT;
        put(note, n, "%s was kept by QNN %s; the runtime is %s", path, hd.build, build);
    } else if (hd.h != (uint32_t)h || hd.w != (uint32_t)w || hd.encoding != (uint32_t)encoding || hd.hash != hash) {
        r = NET_KEPT_OTHER_NETWORK;
        put(note, n, "%s was kept for %ux%u, encoding %u, numbers %016llx; this network is %dx%d, encoding %d, numbers %016llx", path, hd.w,
                 hd.h, hd.encoding, (unsigned long long)hd.hash, w, h, encoding, (unsigned long long)hash);
    } else if (!hd.size || hd.size > KEPT_LIMIT || (uint64_t)st.st_size != sizeof hd + hd.size)
        put(note, n, "%s is truncated or too long (%lld bytes; its header says %llu)", path, (long long)st.st_size, (unsigned long long)(sizeof hd + hd.size));
    else {
        void *p = NULL;
        if (posix_memalign(&p, 64, (size_t)hd.size)) { p = NULL; put(note, n, "out of memory for %s", path); }
        else if (!read_all(fd, p, (size_t)hd.size)) put(note, n, "%s could not be read (%s)", path, strerror(errno));
        else if (fnv(FNV0, p, (size_t)hd.size) != hd.sum) put(note, n, "%s is damaged (its payload's hash differs)", path);
        else { *payload = p; *size = (size_t)hd.size; p = NULL; r = NET_KEPT_LOADED; put(note, n, "%s is whole", path); }
        free(p);
    }
    close(fd);
    return r;
}

const char *net_kept_word(int kept)
{
    static const char *WORD[] = {"off", "loaded", "missing", "unreadable", "other QAIRT", "other network", "refused", "no System library"};
    return kept >= 0 && kept <= NET_KEPT_NO_SYSTEM ? WORD[kept] : "?";
}

// QNN's System library, from the runtime's folder only; once a process
static int open_system(net_runtime *rt)
{
    if (rt->sys_tried) return rt->sys ? 0 : -1;
    rt->sys_tried = 1;
    char path[PATH_MAX + 32], from[PATH_MAX] = "?";
    snprintf(path, sizeof path, "%s/libQnnSystem.so", rt->dir);
    void *h = dlopen(path, RTLD_NOW | RTLD_LOCAL);
    if (!h) { put(rt->sys_why, sizeof rt->sys_why, "QNN's System library is not with the runtime (%s)", dlerror()); return -1; }
    qnn_get_system_providers get = (qnn_get_system_providers)dlsym(h, "QnnSystemInterface_getProviders");
    const qnn_system_provider **list = NULL;
    uint32_t count = 0;
    Dl_info di;
    if (!get || get(&list, &count) || !count || !list || !list[0]) { put(rt->sys_why, sizeof rt->sys_why, "libQnnSystem.so has no System interface"); return -1; }
    if (!dladdr((void *)get, &di) || folder_of(di.dli_fname, from, sizeof from) || strcmp(from, rt->dir)) {
        put(rt->sys_why, sizeof rt->sys_why, "QNN's System library came from %s, not from %s", from, rt->dir); return -1;
    }
    const qnn_system_provider *p = list[0];
    if (p->api.major != QNN_SYSTEM_MAJOR || !p->f.context_create || !p->f.binary_info || !p->f.context_free) {
        put(rt->sys_why, sizeof rt->sys_why, "QNN's System interface %u.%u is not one this loader knows (%d.x)", p->api.major, p->api.minor, QNN_SYSTEM_MAJOR);
        return -1;
    }
    rt->sys = &p->f;
    return 0;
}

// The tensor a kept graph lists, as this network's input or answer must be: its name, and h x w x 4 bytes of 8 bits (two checks only;
// the header's hash already ties the file to these numbers). Anything else that differs from what net.c made goes into remark only.
static int kept_tensor(const qnn_tensor *t, const char *name, qnn_scale_offset enc, int h, int w, char *why, size_t n, char *remark, size_t rn)
{
    if (!t->name || strcmp(t->name, name)) { put(why, n, "it names a tensor %s where %s belongs", t->name ? t->name : "(none)", name); return -1; }
    uint64_t bytes = t->data_type == QNN_U8Q || t->data_type == QNN_U8 ? 1 : 0;
    for (uint32_t i = 0; i < t->rank && t->rank <= 8 && t->dims; i++) bytes *= t->dims[i];
    if (!t->dims || t->rank > 8 || bytes != (uint64_t)h * w * 4) { put(why, n, "its %s is not %dx%dx4 bytes of 8 bits", name, h, w); return -1; }
    const size_t used = strlen(remark);
    if (t->rank != 4 || t->dims[0] != 1 || t->dims[1] != (uint32_t)h || t->dims[2] != (uint32_t)w || t->dims[3] != 4)
        put(remark + used, rn - used, "; QNN lists its %s otherwise than 1x%dx%dx4 (%u dimensions; used as listed)", name, h, w, t->rank);
    else if (t->data_type != QNN_U8Q || t->q.encoding != QNN_SCALE_OFFSET || t->q.u.so.scale != enc.scale || t->q.u.so.offset != enc.offset)
        put(remark + used, rn - used, "; its %s is described otherwise (type 0x%x, encoding %u, %g, %d; made with %g, %d; used as listed)", name,
            t->data_type, t->q.encoding, t->q.u.so.scale, t->q.u.so.offset, enc.scale, enc.offset);
    return 0;
}

// The network made from its kept binary form (which it owns from here, freed with it): QNN's System library lists the graph's tensors and
// their ids, QNN makes the context, and the input and answer share their memory with the DSP as a prepared network's do. 0: ready
static int load_kept(net_graph *g, const net_runtime *rt, const net_def *d, int h, int w, void *payload, size_t size, char *why, size_t n,
                     char *remark, size_t rn)
{
    memset(g, 0, sizeof *g);
    g->rt = rt; g->h = h; g->w = w; g->fd = -1;
    const int s = g->set = net_set_for(d, h);
    keep_t *k = g->keep = calloc(1, sizeof *k);
    if (!k) { free(payload); put(why, n, "out of memory"); return -1; }
    k->payload = payload;
    qnn_context_from_binary_fn from = NULL;
    qnn_graph_retrieve_fn retrieve = NULL;
    memcpy(&from, &rt->f.context_from_binary, sizeof from);
    memcpy(&retrieve, &rt->f.graph_retrieve, sizeof retrieve);
    const qnn_binary_info *bi = NULL;
    const qnn_graph_info *gs = NULL;
    uint64_t info_size = 0;
    uint32_t ng = 0;
    qnn_rc rc;
    if (!from || !retrieve) { put(why, n, "this QNN makes no context from a binary form"); goto fail; }
    if ((rc = rt->sys->context_create(&k->sys_context))) { k->sys_context = NULL; put(why, n, "QNN's System library refused a context (error %d)", (int)(rc & 0xffff)); goto fail; }
    if ((rc = rt->sys->binary_info(k->sys_context, payload, size, (const void **)&bi, &info_size)) || !bi) {
        put(why, n, "QNN's System library cannot read it (error %d)", (int)(rc & 0xffff)); goto fail;
    }
    if (bi->version == 1 || bi->version == 2) { ng = bi->u.v1.ngraphs; gs = bi->u.v1.graphs; }
    else if (bi->version == 3) { ng = bi->u.v3.ngraphs; gs = bi->u.v3.graphs; }
    else { put(why, n, "its description is of version %u, unknown here", bi->version); goto fail; }
    if (ng != 1 || !gs || gs[0].version < 1 || gs[0].version > 3) { put(why, n, "it holds %u graphs, or one of an unknown description, not the network's one", ng); goto fail; }
    const qnn_graph_info_v1 *gi = &gs[0].u.v1;
    if (!gi->name || strcmp(gi->name, GRAPH) || gi->nin != 1 || gi->nout != 1 || !gi->in || !gi->out) {
        put(why, n, "its graph is not the network's (%s, %u inputs, %u outputs)", gi->name ? gi->name : "unnamed", gi->nin, gi->nout); goto fail;
    }
    if (kept_tensor(gi->in, "in8", d->in[s], h, w, why, n, remark, rn) ||
        kept_tensor(gi->out, d->node[d->out].name, d->node[d->out].enc[s], h, w, why, n, remark, rn)) goto fail;
    if ((rc = from(rt->backend, rt->device, NULL, payload, size, &g->context, NULL))) { g->context = NULL; put(why, n, "QNN refused it (error %d)", (int)(rc & 0xffff)); goto fail; }
    if ((rc = retrieve(g->context, GRAPH, &g->graph))) { g->graph = NULL; put(why, n, "QNN found no graph %s in it (error %d)", GRAPH, (int)(rc & 0xffff)); goto fail; }
    // its input and answer as QNN lists them (ids, shapes, types and encodings, used as they are), with this network's own names
    // and the shapes copied here (kept_tensor checked both: at most 8 dimensions)
    memcpy(&g->in, gi->in, QNN_TENSOR_SIZE_2);
    memcpy(&g->res[d->out], gi->out, QNN_TENSOR_SIZE_2);
    memcpy(k->kept_dims[0], gi->in->dims, gi->in->rank * sizeof(uint32_t));
    memcpy(k->kept_dims[1], gi->out->dims, gi->out->rank * sizeof(uint32_t));
    g->in.name = "in8"; g->in.dims = k->kept_dims[0];
    g->res[d->out].name = d->node[d->out].name; g->res[d->out].dims = k->kept_dims[1];
    g->read[d->out] = 1;
    if (share(g, d, why, n)) goto fail;
    return 0;
fail:
    net_graph_free(g);
    return -1;
}

// At most NET_KEPT_MAX kept networks in the folder: those used longest ago go (a load touches its file's time). A part a process left
// (<kept file>.<pid>.part, or <kept file>.part of an older build), dying as it wrote, goes once it is a minute old.
static void trim_kept(const char *folder)
{
    enum { MOST = 64, PART_S = 60 };
    typedef struct { struct timespec t; char name[256]; } kept_file;
    DIR *dir = opendir(folder);
    if (!dir) return;
    kept_file *f = malloc(MOST * sizeof *f);
    int nf = 0;
    const time_t now = time(NULL);
    for (struct dirent *e; f && nf < MOST && (e = readdir(dir));) {
        const size_t len = strlen(e->d_name);
        struct stat st;
        if (len > 5 && !strcmp(e->d_name + len - 5, ".part") && strstr(e->d_name, ".qnnctx.")) {
            if (!fstatat(dirfd(dir), e->d_name, &st, AT_SYMLINK_NOFOLLOW) && S_ISREG(st.st_mode) && now - st.st_mtim.tv_sec > PART_S)
                unlinkat(dirfd(dir), e->d_name, 0);
            continue;
        }
        if (len < 8 || len >= sizeof f->name || strcmp(e->d_name + len - 7, ".qnnctx")) continue;
        if (fstatat(dirfd(dir), e->d_name, &st, AT_SYMLINK_NOFOLLOW) || !S_ISREG(st.st_mode)) continue;
        f[nf].t = st.st_mtim;
        memcpy(f[nf].name, e->d_name, len + 1);
        nf++;
    }
    for (int done = 0; nf > NET_KEPT_MAX && !done;) {   // the oldest goes, until NET_KEPT_MAX are left
        int old = 0;
        for (int i = 1; i < nf; i++)
            if (f[i].t.tv_sec < f[old].t.tv_sec || (f[i].t.tv_sec == f[old].t.tv_sec && f[i].t.tv_nsec < f[old].t.tv_nsec)) old = i;
        done = unlinkat(dirfd(dir), f[old].name, 0) != 0 && errno != ENOENT;
        f[old] = f[--nf];
    }
    free(f);
    closedir(dir);
}

int net_graph_load(net_graph *g, net_runtime *rt, const net_def *d, int h, int w, const char *folder, char *why, size_t n)
{
    char path[PATH_MAX], note[PATH_MAX + 200] = "", keep_note[PATH_MAX + 100] = "";
    int kept = NET_KEPT_OFF, saved = 0, named = folder && folder[0];
    for (const char *c = d->id; named && *c; c++)
        named = (*c >= 'a' && *c <= 'z') || (*c >= 'A' && *c <= 'Z') || (*c >= '0' && *c <= '9') || *c == '-' || *c == '_' || *c == '.';
    if (named && (size_t)snprintf(path, sizeof path, "%s/%s_%dx%d.qnnctx", folder, d->id, w, h) >= sizeof path - 8) named = 0;
    if (!named) {
        const int rc = net_graph_build(g, rt, d, h, w, 0, why, n);
        g->kept = NET_KEPT_OFF;
        put(g->kept_note, sizeof g->kept_note, "%s: prepared, nothing kept",
                 !folder || !folder[0] ? "no folder given" : "the folder's or the network's name cannot name a kept file");
        return rc;
    }
    const double t0 = now_ms();
    const uint64_t hash = net_kept_hash(d, h, w, net_encoding);
    if (open_system(rt)) { kept = NET_KEPT_NO_SYSTEM; put(note, sizeof note, "%s", rt->sys_why); }
    else {
        void *payload = NULL;
        size_t size = 0;
        kept = net_kept_read(path, rt->build, hash, h, w, net_encoding, &payload, &size, note, sizeof note);
        if (kept == NET_KEPT_LOADED) {
            char lwhy[300] = "", remark[300] = "";
            if (!load_kept(g, rt, d, h, w, payload, size, lwhy, sizeof lwhy, remark, sizeof remark)) {
                utimensat(AT_FDCWD, path, NULL, 0);
                g->kept = NET_KEPT_LOADED;
                g->prepare_ms = now_ms() - t0;
                put(g->kept_note, sizeof g->kept_note, "loaded the network kept as %s (%zu bytes) in %.0f ms%s", path, size, g->prepare_ms, remark);
                return 0;
            }
            kept = NET_KEPT_REFUSED;
            put(note, sizeof note, "%s was not used: %s", path, lwhy);
        }
        if (mkdir(folder, 0700) && errno != EEXIST) put(keep_note, sizeof keep_note, "the folder %s cannot be made (%s): not kept", folder, strerror(errno));
    }
    const int keep = kept != NET_KEPT_NO_SYSTEM && !keep_note[0];
    const int rc = build(g, rt, d, h, w, 0, keep ? path : NULL, hash, &saved, keep_note, sizeof keep_note, why, n);
    g->kept = kept;
    g->kept_saved = saved;
    if (!rc) g->prepare_ms = now_ms() - t0;
    if (rc) put(g->kept_note, sizeof g->kept_note, "%s: %s; preparing failed", net_kept_word(kept), note);
    else put(g->kept_note, sizeof g->kept_note, "%s: %s; prepared in %.0f ms; %s", net_kept_word(kept), note, g->prepare_ms,
             keep_note[0] ? keep_note : "nothing kept");
    if (saved) trim_kept(folder);
    return rc;
}

int net_loaded(const char *file)
{
    loaded_walk w = {file, 0};
    dl_iterate_phdr(loaded_one, &w);
    return w.found;
}

int net_graph_run(net_graph *g, const net_def *d, const uint8_t *in8, uint8_t *const out[NET_NODES])
{
    const size_t in_bytes = (size_t)g->h * g->w * NET_IN_CH;
    qnn_rc rc;
    if (g->mem) {   // the answer alone, through the shared block
        if (!out[d->out]) return -1;
        const size_t out_bytes = (size_t)g->h * g->w * d->node[d->out].ch;
        const double t0 = now_ms();
        memcpy(g->mem, in8, in_bytes);
        const double t1 = now_ms();
        qnn_tensor ti = g->in, to = g->res[d->out];
        ti.mem_type = to.mem_type = QNN_TENSOR_MEM_HANDLE;
        ti.data = g->hin; to.data = g->hout; ti.bytes = to.bytes = 0;
        rc = g->rt->f.graph_execute(g->graph, &ti, 1, &to, 1, NULL, NULL);
        const double t2 = now_ms();
        if (!rc) memcpy(out[d->out], g->mem + g->out_off, out_bytes);
        const double t3 = now_ms();
        g->copy_in_ms = t1 - t0; g->exec_ms = t2 - t1; g->copy_out_ms = t3 - t2;
        return rc ? (int)(rc & 0xffff) ? (int)(rc & 0xffff) : -1 : 0;
    }
    qnn_tensor t = g->in, outs[NET_NODES];
    t.data = (void *)in8; t.bytes = (uint32_t)in_bytes;
    uint32_t no = 0;
    for (int i = 0; i < d->n; i++) {
        if (g->read[i] != 1) continue;
        if (!out[i]) return -1;
        outs[no] = g->res[i];
        outs[no].data = out[i]; outs[no].bytes = (uint32_t)((size_t)g->h * g->w * d->node[i].ch);
        no++;
    }
    const double t0 = now_ms();
    rc = g->rt->f.graph_execute(g->graph, &t, 1, outs, no, NULL, NULL);
    g->copy_in_ms = g->copy_out_ms = 0; g->exec_ms = now_ms() - t0;
    return rc ? (int)(rc & 0xffff) ? (int)(rc & 0xffff) : -1 : 0;
}

void net_graph_free(net_graph *g)
{
    const net_runtime *rt = g->rt;
    qnn_handle hs[2];
    uint32_t nh = 0;
    if (g->hin) hs[nh++] = g->hin;
    if (g->hout) hs[nh++] = g->hout;
    if (rt && nh && rt->m) rt->m->mem_deregister(hs, nh);
    if (rt && g->context && rt->f.context_free) rt->f.context_free(g->context, NULL);
    if (rt && g->mem) rt->rpc_free(g->mem);
    keep_t *k = g->keep;
    for (int i = 0; k && i < NET_NODES; i++) free(k->wu[i]);
    if (k && k->sys_context && rt && rt->sys) rt->sys->context_free(k->sys_context);
    if (k) free(k->payload);
    free(g->keep);
    g->keep = g->context = g->graph = g->hin = g->hout = NULL;
    g->mem = NULL; g->fd = -1;
}
