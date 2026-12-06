// SPDX-License-Identifier: GPL-3.0-or-later
// net.h: a 2x upscaling network in 8 bits, its reference, and the same network on the NPU through the system's own QNN.
#define _GNU_SOURCE
#include "net.h"

#include <dlfcn.h>
#include <math.h>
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

int net_qnn_load(qnn_functions *f, uint32_t *minor, const char **build, char *why, size_t n)
{
    void *h = dlopen("libQnnHtp.so", RTLD_NOW);
    qnn_get_providers get = h ? (qnn_get_providers)dlsym(h, "QnnInterface_getProviders") : NULL;
    const qnn_provider **list = NULL;
    uint32_t count = 0;
    if (!get || get(&list, &count) || !count) { snprintf(why, n, "this firmware has no usable QNN (%s)", h ? "no interface" : dlerror()); return -1; }
    if (list[0]->core[0] != 2) { snprintf(why, n, "unknown QNN interface %u", list[0]->core[0]); return -1; }
    *f = qnn_functions_of(list[0]);
    *minor = list[0]->core[1];
    *build = "?";
    if (f->backend_build_id) f->backend_build_id(build);
    return 0;
}

int net_encoding = NET_ENC_FILE;
qnn_handle net_log;

// The dimensions and encodings a tensor points to stay here until the network is freed
typedef struct {
    uint8_t *wu[NET_NODES];   // the weights as given to QNN, when not the file's own bytes
    int32_t *bq[NET_NODES];   // the bias, when given with one scale
    uint32_t dims[NET_NODES][4], wdims[NET_NODES][4], bdims[NET_NODES][1], adims[NET_NODES][4];
    qnn_scale_offset wso[NET_NODES][64], bso[NET_NODES][64];
    uint32_t in_dims[4], two[1], pads[2], ones[2], pad[NET_NODES][4];
    char names[NET_NODES][5][NET_NAME + 8];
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

#define STEP(where_, call) do { if ((rc = (call))) { where = (where_); goto fail; } } while (0)
int net_graph_build(net_graph *g, const qnn_functions *f, size_t T, const net_def *d, int h, int w, int read_all, char *why, size_t n)
{
    memset(g, 0, sizeof *g);
    g->f = *f; g->T = T; g->h = h; g->w = w;
    keep_t *k = g->keep = calloc(1, sizeof *k);
    if (!k) { snprintf(why, n, "out of memory"); return 99; }
    qnn_rc rc = 0;
    int where = 0;
    const double t0 = now_ms();
    STEP(1, f->backend_create(net_log, NULL, &g->backend));
    STEP(2, f->context_create(g->backend, NULL, NULL, &g->context));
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
            const int enc = net_encoding, one_w = enc & NET_ENC_W1, one_b = enc & (NET_ENC_W1 | NET_ENC_BIAS1), unsig = enc & (NET_ENC_U8 | NET_ENC_W1);
            const uint32_t nw = (uint32_t)(x->k * x->k * x->cin * x->ch);
            float wmax = 0, wmin = 0;
            for (int o = 0; o < x->ch; o++) {
                if (x->wscale[o] > wmax) wmax = x->wscale[o];
                if (x->wscale[o] > 0 && (wmin == 0 || x->wscale[o] < wmin)) wmin = x->wscale[o];
            }
            // A bias with one scale: the weights' own scale when they have one (W1), else the finest of theirs, so that its rounding stays
            // under half a step of the file's own bias in every channel (32 bits leave room; the coarsest if the finest would overflow)
            float bscale = one_w || wmin == 0 ? wmax : wmin;
            for (int o = 0; o < x->ch && !one_w; o++)
                if (fabs((double)x->bias[o] * x->wscale[o] / wmin) > 2147483000.0) bscale = wmax;
            void *wdata = x->v, *bdata = x->bias;
            if (unsig || one_w) {   // ([ky][kx][cin][cout]: the output channel varies fastest)
                if (!(k->wu[i] = malloc(nw))) { snprintf(why, n, "out of memory"); net_graph_free(g); return 99; }
                for (uint32_t j = 0; j < nw; j++) {
                    long q = x->v[j];
                    if (one_w) { q = lrintf((float)q * x->wscale[j % (uint32_t)x->ch] / wmax); q = q < -127 ? -127 : q > 127 ? 127 : q; }
                    k->wu[i][j] = unsig ? (uint8_t)(q + 128) : (uint8_t)(int8_t)q;
                }
                wdata = k->wu[i];
            }
            if (one_b) {
                if (!(k->bq[i] = malloc(4u * (uint32_t)x->ch))) { snprintf(why, n, "out of memory"); net_graph_free(g); return 99; }
                for (int o = 0; o < x->ch; o++) k->bq[i][o] = (int32_t)llrint((double)x->bias[o] * x->wscale[o] / bscale);
                bdata = k->bq[i];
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
                               tensor(nm[1], QNN_STATIC, QNN_S32Q, 1, k->bdims[i], bdata, 4u * (uint32_t)x->ch),
                               tensor(nm[2], QNN_STATIC, QNN_U32, 1, k->two, k->ones, 8),
                               tensor(nm[3], QNN_STATIC, QNN_U32, 2, k->pads, k->pad[i], 16)};
            if (one_w) { t[0].q.u.so.scale = wmax; t[0].q.u.so.offset = unsig ? -128 : 0; }
            else per_axis(&t[0], 3, (uint32_t)x->ch, k->wso[i]);
            if (one_b) t[1].q.u.so.scale = ein.scale * bscale;
            else per_axis(&t[1], 0, (uint32_t)x->ch, k->bso[i]);
            for (int j = 0; j < 4; j++) STEP(5, f->tensor_create_graph(g->graph, &t[j]));
            memcpy(ins + T, &t[0], T); memcpy(ins + 2 * T, &t[1], T);
            static const char *PNAME[2] = {"stride", "pad_amount"};   // (the 2022 QNN cannot build the layer when dilation and group are given too)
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
    uint8_t ins[sizeof(qnn_tensor)] = {0}, outs[NET_NODES * sizeof(qnn_tensor)] = {0};
    qnn_tensor t = g->in;
    t.data = (void *)in8; t.bytes = (uint32_t)((size_t)g->h * g->w * NET_IN_CH);
    memcpy(ins, &t, g->T);
    uint32_t no = 0;
    for (int i = 0; i < d->n; i++) {
        if (g->read[i] != 1) continue;
        if (!out[i]) return -1;
        qnn_tensor r = g->res[i];
        r.data = out[i]; r.bytes = (uint32_t)((size_t)g->h * g->w * d->node[i].ch);
        memcpy(outs + (size_t)no++ * g->T, &r, g->T);
    }
    qnn_rc rc = g->f.graph_execute(g->graph, ins, 1, outs, no, NULL, NULL);
    return rc ? (int)(rc & 0xffff) ? (int)(rc & 0xffff) : -1 : 0;
}

void net_graph_free(net_graph *g)
{
    if (g->context && g->f.context_free) g->f.context_free(g->context, NULL);
    if (g->backend && g->f.backend_free) g->f.backend_free(g->backend);
    keep_t *k = g->keep;
    for (int i = 0; k && i < NET_NODES; i++) { free(k->wu[i]); free(k->bq[i]); }
    free(g->keep);
    g->keep = g->context = g->backend = g->graph = NULL;
}
