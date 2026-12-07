// SPDX-License-Identifier: GPL-3.0-or-later
// net.h: a 2x upscaling network in 8 bits, its reference, and the same network on the NPU through Qualcomm's AI Runtime (QAIRT 2.52).
#define _GNU_SOURCE
#include "net.h"

#include <dlfcn.h>
#include <link.h>
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static double now_ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (double)t.tv_sec * 1e3 + (double)t.tv_nsec / 1e6; }

// ---- the file

static int find(const net_def *d, const char *name)   // -1: the input; -2: none
{
    if (!strcmp(name, "in8")) return -1;
    for (int i = 0; i < d->n; i++) if (!strcmp(d->node[i].name, name)) return i;
    return -2;
}
static int channels(const net_def *d, int i) { return i < 0 ? NET_IN_CH : d->node[i].ch; }

#define BAD(...) do { snprintf(why, n, __VA_ARGS__); ok = 0; goto next; } while (0)
int net_parse(const char *text, net_def *d, char *why, size_t n)
{
    memset(d, 0, sizeof *d);
    d->out = -2;
    int ok = 1;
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
                if (!strcmp(op, "id")) { snprintf(d->id, sizeof d->id, "%s", name); goto next; }
                if (!strcmp(op, "out")) { if ((d->out = find(d, name)) < 0) BAD("line %d: out %s: no such result", line, name); goto next; }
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
                    x->kind = 'c'; x->k = k ? atoi(k) : 0; x->ch = c ? atoi(c) : 0;
                    if (!s || strcmp(s, "1") || (x->k != 1 && x->k != 3 && x->k != 5) || x->ch < 1 || x->ch > 64)
                        BAD("line %d: conv %s: kernel 1, 3 or 5, stride 1 and 1 to 64 channels only", line, name);
                } else if (!strcmp(op, "prelu")) {
                    x->kind = 'p'; x->ch = x->cin;
                } else {
                    const char *b = strtok_r(NULL, " \t\r", &save);
                    x->kind = 'a'; x->ch = x->cin;
                    if (!b || (x->src2 = find(d, b)) == -2 || channels(d, x->src2) != x->ch) BAD("line %d: add %s: two results of the same channels", line, name);
                }
                d->n++;
                goto next;
            }
            // the numbers
            int i = find(d, name);
            if (!strcmp(op, "act")) {
                const char *s = strtok_r(NULL, " \t\r", &save), *o = strtok_r(NULL, " \t\r", &save);
                if (i == -2 || !s || !o) BAD("line %d: act %s: no such tensor, or no scale and offset", line, name);
                qnn_scale_offset *enc = i < 0 ? &d->in : &d->node[i].enc;
                enc->scale = strtof(s, NULL); enc->offset = (int32_t)strtol(o, NULL, 10);
                if (!(enc->scale > 0) || enc->offset > 0 || enc->offset < -255) BAD("line %d: act %s: a scale above 0 and an offset of 0 to -255", line, name);
                goto next;
            }
            if (strcmp(op, "w") && strcmp(op, "v") && strcmp(op, "b") && strcmp(op, "alpha")) {
                if (strcmp(op, "id") && strcmp(op, "out") && strcmp(op, "conv") && strcmp(op, "prelu") && strcmp(op, "add")) BAD("line %d: unknown item %s", line, op);
                goto next;
            }
            if (i < 0) BAD("line %d: %s %s: no such operation", line, op, name);
            net_node *x = &d->node[i];
            if (op[0] == 'a') {
                if (x->kind != 'p' || x->alpha) BAD("line %d: alpha %s: not a PReLU, or twice", line, name);
                const char *s = strtok_r(NULL, " \t\r", &save), *o = strtok_r(NULL, " \t\r", &save);
                if (!s || !o) BAD("line %d: alpha %s: no scale and offset", line, name);
                x->slope.scale = strtof(s, NULL); x->slope.offset = (int32_t)strtol(o, NULL, 10);
                x->alpha = malloc((size_t)x->ch);
                for (int c = 0; c < x->ch; c++) {
                    const char *v = strtok_r(NULL, " \t\r", &save);
                    long b = v ? strtol(v, NULL, 10) : -1;
                    if (b < 0 || b > 255) BAD("line %d: alpha %s: %d bytes of 0..255", line, name, x->ch);
                    x->alpha[c] = (uint8_t)b;
                }
                if (!(x->slope.scale > 0)) BAD("line %d: alpha %s: a scale above 0", line, name);
                goto next;
            }
            if (x->kind != 'c') BAD("line %d: %s %s: not a convolution", line, op, name);
            if (op[0] == 'w') {
                if (x->wscale) BAD("line %d: w %s twice", line, name);
                x->wscale = malloc(sizeof(float) * (size_t)x->ch);
                for (int c = 0; c < x->ch; c++) {
                    const char *v = strtok_r(NULL, " \t\r", &save);
                    if (!v || !((x->wscale[c] = strtof(v, NULL)) > 0)) BAD("line %d: w %s: %d scales above 0", line, name, x->ch);
                }
            } else if (op[0] == 'v') {
                if (x->v) BAD("line %d: v %s twice", line, name);
                size_t m = (size_t)x->k * x->k * x->cin * x->ch;
                x->v = malloc(m);
                for (size_t c = 0; c < m; c++) {
                    const char *v = strtok_r(NULL, " \t\r", &save);
                    long b = v ? strtol(v, NULL, 10) : 999;
                    if (b < -128 || b > 127) BAD("line %d: v %s: %zu weights of -128..127", line, name, m);
                    x->v[c] = (int8_t)b;
                }
            } else {
                if (x->bias) BAD("line %d: b %s twice", line, name);
                x->bias = malloc(sizeof(int32_t) * (size_t)x->ch);
                for (int c = 0; c < x->ch; c++) {
                    const char *v = strtok_r(NULL, " \t\r", &save);
                    if (!v) BAD("line %d: b %s: %d values", line, name, x->ch);
                    x->bias[c] = (int32_t)strtol(v, NULL, 10);
                }
            }
            if (strtok_r(NULL, " \t\r", &save)) BAD("line %d: %s %s: too many values", line, op, name);
        next:
            free(l);
        }
    }
    if (!ok) { net_free(d); return 0; }
    if (!d->id[0] || d->n == 0 || d->out < 0) { snprintf(why, n, "no id, no operation or no out"); net_free(d); return 0; }
    if (!(d->in.scale > 0)) { snprintf(why, n, "no act for in8"); net_free(d); return 0; }
    for (int i = 0; i < d->n; i++) {
        const net_node *x = &d->node[i];
        if (!(x->enc.scale > 0) || (x->kind == 'c' && (!x->wscale || !x->v || !x->bias)) || (x->kind == 'p' && !x->alpha)) {
            snprintf(why, n, "%s has not all its numbers", x->name); net_free(d); return 0;
        }
    }
    if (d->node[d->out].ch != NET_OUT_CH) { snprintf(why, n, "the answer has %d channels, not 4", d->node[d->out].ch); net_free(d); return 0; }
    return 1;
}
#undef BAD

void net_free(net_def *d)
{
    for (int i = 0; i < NET_NODES; i++) { free(d->node[i].wscale); free(d->node[i].v); free(d->node[i].bias); free(d->node[i].alpha); }
    memset(d, 0, sizeof *d);
}

// ---- the reference

static float real_of(qnn_scale_offset e, uint8_t q) { return ((float)q + (float)e.offset) * e.scale; }
static uint8_t code_of(qnn_scale_offset e, float y)
{
    float q = rintf(y / e.scale) - (float)e.offset;
    return (uint8_t)(q < 0.f ? 0.f : q > 255.f ? 255.f : q);
}
static void conv_real(const net_node *c, qnn_scale_offset ein, const uint8_t *in, int h, int w, float *real)
{
    const int k = c->k, r = (k - 1) / 2, ci = c->cin, co = c->ch;
    int32_t acc[64];
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            for (int o = 0; o < co; o++) acc[o] = c->bias[o];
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
    const size_t m = (size_t)h * w * x->ch;
    float *y = real ? real : malloc(m * sizeof(float));
    const qnn_scale_offset ea = x->src < 0 ? d->in : d->node[x->src].enc;
    if (x->kind == 'c') conv_real(x, ea, in[0], h, w, y);
    else if (x->kind == 'a') {
        const qnn_scale_offset eb = x->src2 < 0 ? d->in : d->node[x->src2].enc;
        for (size_t j = 0; j < m; j++) y[j] = real_of(ea, in[0][j]) + real_of(eb, in[1][j]);
    } else {
        float slope[64];
        for (int c = 0; c < x->ch; c++) slope[c] = ((float)x->alpha[c] + (float)x->slope.offset) * x->slope.scale;
        for (size_t j = 0; j < m; j++) {
            const float v = pre ? pre[j] : real_of(ea, in[0][j]);
            y[j] = v >= 0.f ? v : slope[j % (size_t)x->ch] * v;
        }
    }
    for (size_t j = 0; j < m; j++) out[j] = code_of(x->enc, y[j]);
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
    // The performance vote (nnupd's, which the reference times were taken with)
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
} keep_t;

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
        md.ndim = 4; md.dims = j ? k->dims[d->out] : k->in_dims; md.data_type = QNN_U8Q; md.mem_type = QNN_MEM_CUSTOM; md.u.custom = hm;
        const qnn_rc rc = rt->m->mem_register(g->context, &md, 1, j ? &g->hout : &g->hin);
        if (rc) { snprintf(why, n, "QNN error %d registering the %s", (int)(rc & 0xffff), j ? "answer" : "input"); if (j) g->hout = NULL; else g->hin = NULL; return -1; }
    }
    return 0;
}

#define STEP(where_, call) do { if ((rc = (call))) { where = (where_); goto fail; } } while (0)
int net_graph_build(net_graph *g, const net_runtime *rt, const net_def *d, int h, int w, int read_all, char *why, size_t n)
{
    enum { T = QNN_TENSOR_SIZE_2 };   // (interface 2.41: tensors of version 2's size)
    memset(g, 0, sizeof *g);
    g->rt = rt; g->h = h; g->w = w; g->fd = -1;
    keep_t *k = g->keep = calloc(1, sizeof *k);
    if (!k) { snprintf(why, n, "out of memory"); return 99; }
    const qnn_functions *f = &rt->f;
    qnn_rc rc = 0;
    int where = 0;
    const double t0 = now_ms();
    STEP(3, f->context_create(rt->backend, rt->device, NULL, &g->context));
    STEP(3, f->graph_create(g->context, "upscale", NULL, &g->graph));
    k->in_dims[0] = 1; k->in_dims[1] = (uint32_t)h; k->in_dims[2] = (uint32_t)w; k->in_dims[3] = NET_IN_CH;
    k->two[0] = 2; k->pads[0] = 2; k->pads[1] = 2; k->ones[0] = k->ones[1] = 1;
    g->in = tensor("in8", QNN_APP_WRITE, QNN_U8Q, 4, k->in_dims, NULL, 0);
    g->in.q.u.so = d->in;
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
            const qnn_scale_offset ein = x->src < 0 ? d->in : d->node[x->src].enc;
            const int unsig = net_encoding & NET_ENC_U8;
            const uint32_t nw = (uint32_t)(x->k * x->k * x->cin * x->ch);
            void *wdata = x->v;
            if (unsig) {   // the same numbers, offset by 128
                if (!(k->wu[i] = malloc(nw))) { snprintf(why, n, "out of memory"); net_graph_free(g); return 99; }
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
                               tensor(nm[1], QNN_STATIC, QNN_S32Q, 1, k->bdims[i], x->bias, 4u * (uint32_t)x->ch),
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
        g->res[i].q.u.so = x->enc;
        STEP(6, f->tensor_create_graph(g->graph, &g->res[i]));
        memcpy(outs, &g->res[i], T);
        STEP(7, f->graph_add_node(g->graph, op));
    }
    STEP(8, f->graph_finalize(g->graph, NULL, NULL));
    if (!read_all && share(g, d, why, n)) { net_graph_free(g); return 12; }
    g->prepare_ms = now_ms() - t0;
    return 0;
fail:
    snprintf(why, n, "QNN error %d", (int)(rc & 0xffff) ? (int)(rc & 0xffff) : -1);
    net_graph_free(g);
    return where;
}
#undef STEP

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
    free(g->keep);
    g->keep = g->context = g->graph = g->hin = g->hout = NULL;
    g->mem = NULL; g->fd = -1;
}
