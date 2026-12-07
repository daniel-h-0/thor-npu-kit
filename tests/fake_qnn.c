// SPDX-License-Identifier: GPL-3.0-or-later
// For tests/test_demo.py: a stand-in for QNN on a PC, so that demo/net.c's kept networks (net_graph_load) run through every path without a
// Thor. Built three times: -DFAKE_HTP as libQnnHtp.so, -DFAKE_SYSTEM as libQnnSystem.so, -DFAKE_RPC as libcdsprpc.so. It is written
// against the Kit's own declarations (qnn_htp.h), so it tests net.c's logic, not QNN's layouts (tests/qnn_htp_check.c does those).
// Its "binary form" records the graph's name, its input and answer (names, ids, sizes, encodings) and the build id; a graph made from it
// computes answer = input ^ 0x5a, only for the tensor ids it was made with, and only when each tensor is described as the memory it points to
// was registered (shape and type, as QNN requires). Environment, read at each call:
//   FAKE_QNN_BUILD          the build id (default "fake 2.52")
//   FAKE_QNN_REFUSE         1: contextCreateFromBinary refuses
//   FAKE_QNN_INFO           the System library's description version, 1 to 3 (default 3); 9: one unknown here
//   FAKE_QNN_DESCRIBE       plain: the input listed as plain 8 bits with another scale; rename: the answer listed under another name;
//                           small: the answer listed half as wide; flat: the input listed in 3 dimensions (1 x h*w x 4), the same bytes
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "qnn_htp.h"

typedef struct { uint32_t id, type; char name[32]; uint32_t dims[4]; qnn_scale_offset so; } fake_tensor;
typedef struct { char magic[8], build[64], graph[32]; fake_tensor in, out; } fake_binary;
#define FAKE_MAGIC "FAKECTX1"

#ifdef FAKE_RPC
enum { MOST = 64 };
static void *block[MOST];
void *rpcmem_alloc(int heap, uint32_t flags, int size)
{
    (void)heap; (void)flags;
    for (int i = 0; i < MOST; i++) if (!block[i]) return block[i] = calloc(1, (size_t)size);
    return NULL;
}
void rpcmem_free(void *p) { for (int i = 0; i < MOST; i++) if (block[i] == p) { free(p); block[i] = NULL; } }
int rpcmem_to_fd(void *p) { for (int i = 0; i < MOST; i++) if (p && block[i] == p) return 100 + i; return -1; }
void *fake_rpcmem_at(int fd) { return fd >= 100 && fd < 100 + MOST ? block[fd - 100] : NULL; }
#endif

#ifdef FAKE_HTP
typedef struct { int finalized; uint32_t next_id; char graph[32]; fake_tensor in, out; int has_in, has_out; } fake_context;
typedef struct { int fd; uint64_t offset; uint32_t ndim, dims[8], data_type; } fake_mem;
static const char *build_id(void) { const char *b = getenv("FAKE_QNN_BUILD"); return b ? b : "fake 2.52"; }
static int on(const char *name) { const char *v = getenv(name); return v && !strcmp(v, "1"); }

static qnn_rc log_create(void (*cb)(const char *, uint32_t, uint64_t, va_list), uint32_t level, qnn_handle *log) { (void)cb; (void)level; *log = (void *)1; return 0; }
static qnn_rc log_free(qnn_handle log) { (void)log; return 0; }
static qnn_rc backend_build(const char **id) { *id = build_id(); return 0; }
static qnn_rc backend_create(qnn_handle log, const void **cfg, qnn_handle *b) { (void)log; (void)cfg; *b = (void *)2; return 0; }
static qnn_rc backend_free(qnn_handle b) { (void)b; return 0; }
static qnn_rc device_create(qnn_handle log, const void **cfg, qnn_handle *d) { (void)log; (void)cfg; *d = (void *)3; return 0; }
static qnn_rc device_free(qnn_handle d) { (void)d; return 0; }
static qnn_rc create_id(uint32_t device, uint32_t core, uint32_t *id) { (void)device; (void)core; *id = 7; return 0; }
static qnn_rc destroy_id(uint32_t id) { (void)id; return 0; }
static qnn_rc set_power(uint32_t id, const void **cfg) { return id == 7 && cfg && cfg[0] ? 0 : 1; }
static qnn_htp_infrastructure infra = {0, 0, {create_id, destroy_id, set_power, NULL}};
static qnn_rc device_infrastructure(void **i) { *i = &infra; return 0; }

static qnn_rc context_create(qnn_handle b, qnn_handle d, const void **cfg, qnn_handle *c) { (void)b; (void)d; (void)cfg; *c = calloc(1, sizeof(fake_context)); return *c ? 0 : 1; }
static qnn_rc context_free(qnn_handle c, qnn_handle prof) { (void)prof; free(c); return 0; }
static qnn_rc graph_create(qnn_handle c, const char *name, const void **cfg, qnn_handle *g)
{
    (void)cfg;
    fake_context *x = c;
    strncpy(x->graph, name, sizeof x->graph - 1);
    *g = x;
    return 0;
}
static void record(fake_tensor *f, const qnn_tensor *t)
{
    memset(f, 0, sizeof *f);
    f->id = t->id; f->type = t->type; strncpy(f->name, t->name, sizeof f->name - 1);
    for (uint32_t i = 0; i < 4 && i < t->rank; i++) f->dims[i] = t->dims[i];
    f->so = t->q.u.so;
}
static qnn_rc tensor_create_graph(qnn_handle g, void *tensor)
{
    fake_context *x = g;
    qnn_tensor *t = tensor;
    t->id = ++x->next_id;
    if (t->type == QNN_APP_WRITE) { record(&x->in, t); x->has_in = 1; }
    if (t->type == QNN_APP_READ) { record(&x->out, t); x->has_out = 1; }
    return 0;
}
static qnn_rc graph_add_node(qnn_handle g, qnn_op op) { (void)g; (void)op; return 0; }
static qnn_rc graph_finalize(qnn_handle g, qnn_handle prof, qnn_handle sig) { (void)prof; (void)sig; ((fake_context *)g)->finalized = 1; return 0; }
static qnn_rc binary_size(qnn_handle c, uint64_t *size) { *size = ((fake_context *)c)->finalized ? sizeof(fake_binary) : 0; return *size ? 0 : 1; }
static qnn_rc binary(qnn_handle c, void *buf, uint64_t size, uint64_t *written)
{
    const fake_context *x = c;
    if (size < sizeof(fake_binary) || !x->has_in || !x->has_out) return 1;
    fake_binary b;
    memset(&b, 0, sizeof b);
    memcpy(b.magic, FAKE_MAGIC, 8); strncpy(b.build, build_id(), sizeof b.build - 1); memcpy(b.graph, x->graph, sizeof b.graph);
    b.in = x->in; b.out = x->out;
    memcpy(buf, &b, sizeof b);
    *written = sizeof b;
    return 0;
}
static qnn_rc from_binary(qnn_handle back, qnn_handle dev, const void **cfg, const void *buf, uint64_t size, qnn_handle *c, qnn_handle prof)
{
    (void)back; (void)dev; (void)cfg; (void)prof;
    fake_binary b;
    if (on("FAKE_QNN_REFUSE") || size != sizeof b) return 5001;
    memcpy(&b, buf, sizeof b);
    if (memcmp(b.magic, FAKE_MAGIC, 8) || strcmp(b.build, build_id())) return 5002;
    fake_context *x = calloc(1, sizeof *x);
    x->finalized = 1; memcpy(x->graph, b.graph, sizeof x->graph); x->in = b.in; x->out = b.out; x->has_in = x->has_out = 1;
    *c = x;
    return 0;
}
static qnn_rc graph_retrieve(qnn_handle c, const char *name, qnn_handle *g) { *g = c; return strcmp(((fake_context *)c)->graph, name) ? 5003 : 0; }
static qnn_rc mem_register(qnn_handle c, const void *descriptors, uint32_t n, qnn_handle *handles)
{
    (void)c;
    const qnn_mem_descriptor *d = descriptors;
    for (uint32_t i = 0; i < n; i++) {
        const qnn_htp_mem *m = d[i].u.custom;
        if (d[i].mem_type != QNN_MEM_CUSTOM || !m || m->type != QNN_HTP_SHARED_BUFFER || !d[i].dims || d[i].ndim > 8) return 5004;
        fake_mem *h = calloc(1, sizeof *h);
        h->fd = m->fd; h->offset = m->offset;
        h->ndim = d[i].ndim; h->data_type = d[i].data_type;
        memcpy(h->dims, d[i].dims, d[i].ndim * sizeof *h->dims);
        handles[i] = h;
    }
    return 0;
}
static qnn_rc mem_deregister(const qnn_handle *handles, uint32_t n) { for (uint32_t i = 0; i < n; i++) free(handles[i]); return 0; }
static uint8_t *at(const qnn_tensor *t)
{
    static void *(*block_at)(int);
    if (!block_at) block_at = (void *(*)(int))dlsym(dlopen("libcdsprpc.so", RTLD_NOW), "fake_rpcmem_at");
    const fake_mem *m = t->data;
    if (t->mem_type != QNN_TENSOR_MEM_HANDLE || !m || t->rank != m->ndim || t->data_type != m->data_type || !t->dims ||
        memcmp(t->dims, m->dims, t->rank * sizeof *t->dims))
        return NULL;   // a tensor described otherwise than its registered memory
    uint8_t *base = block_at ? block_at(m->fd) : NULL;
    return base ? base + m->offset : NULL;
}
static qnn_rc graph_execute(qnn_handle g, const void *in, uint32_t nin, void *out, uint32_t nout, qnn_handle prof, qnn_handle sig)
{
    (void)prof; (void)sig;
    const fake_context *x = g;
    const qnn_tensor *ti = in, *to = out;
    if (nin != 1 || nout != 1 || ti->id != x->in.id || to->id != x->out.id) return 6001;   // only the ids the graph was made with
    uint8_t *a = at(ti), *b = at(to);
    if (!a || !b) return 6002;
    const size_t n = (size_t)x->in.dims[1] * x->in.dims[2] * x->in.dims[3];
    for (size_t i = 0; i < n; i++) b[i] = a[i] ^ 0x5a;
    return 0;
}

static struct { qnn_provider p; qnn_functions_more m; } provider;
static const qnn_provider *list[1];
qnn_rc QnnInterface_getProviders(const qnn_provider ***out, uint32_t *n)
{
    qnn_provider *p = &provider.p;
    p->name = "fake"; p->core[0] = 2; p->core[1] = 41;
    qnn_functions *f = &p->f;
    f->backend_create = backend_create; f->backend_build_id = backend_build; f->backend_free = backend_free;
    f->context_create = context_create; f->context_free = context_free;
    f->context_binary_size = (void *)binary_size; f->context_binary = (void *)binary; f->context_from_binary = (void *)from_binary;
    f->graph_create = graph_create; f->graph_add_node = graph_add_node; f->graph_finalize = graph_finalize;
    f->graph_retrieve = (void *)graph_retrieve; f->graph_execute = graph_execute; f->tensor_create_graph = tensor_create_graph;
    f->log_create = log_create; f->log_free = log_free;
    qnn_functions_more *m = &provider.m;
    m->mem_register = mem_register; m->mem_deregister = mem_deregister; m->device_infrastructure = device_infrastructure;
    m->device_create = device_create; m->device_free = device_free;
    list[0] = p;
    *out = list; *n = 1;
    return 0;
}
#endif

#ifdef FAKE_SYSTEM
typedef struct { fake_binary b; qnn_tensor t[2]; uint32_t dims[2][4]; qnn_graph_info g; qnn_binary_info info; } fake_sys;
static qnn_rc sys_create(qnn_handle *s) { *s = calloc(1, sizeof(fake_sys)); return *s ? 0 : 1; }
static qnn_rc sys_free(qnn_handle s) { free(s); return 0; }
static void tensor_of(qnn_tensor *t, uint32_t *dims, const fake_tensor *f)
{
    memset(t, 0, sizeof *t);
    t->version = 2; t->id = f->id; t->name = f->name; t->type = f->type; t->data_type = QNN_U8Q;
    t->q.defined = 1; t->q.encoding = QNN_SCALE_OFFSET; t->q.u.so = f->so;
    memcpy(dims, f->dims, 4 * sizeof *dims);
    t->rank = 4; t->dims = dims;
}
static qnn_rc sys_info(qnn_handle s, void *buf, uint64_t size, const void **info, uint64_t *info_size)
{
    fake_sys *x = s;
    if (size != sizeof x->b) return 7001;
    memcpy(&x->b, buf, sizeof x->b);
    if (memcmp(x->b.magic, FAKE_MAGIC, 8)) return 7002;
    tensor_of(&x->t[0], x->dims[0], &x->b.in);
    tensor_of(&x->t[1], x->dims[1], &x->b.out);
    const char *describe = getenv("FAKE_QNN_DESCRIBE");
    if (describe && !strcmp(describe, "plain")) { x->t[0].data_type = QNN_U8; x->t[0].q.u.so.scale *= 2; }   // described otherwise, same bytes
    if (describe && !strcmp(describe, "rename")) x->t[1].name = "other";
    if (describe && !strcmp(describe, "small")) x->dims[1][2] /= 2;
    if (describe && !strcmp(describe, "flat")) { x->t[0].rank = 3; x->dims[0][1] *= x->dims[0][2]; x->dims[0][2] = 4; }
    x->g.version = 1;
    x->g.u.v1.name = x->b.graph; x->g.u.v1.nin = 1; x->g.u.v1.in = &x->t[0]; x->g.u.v1.nout = 1; x->g.u.v1.out = &x->t[1];
    const char *v = getenv("FAKE_QNN_INFO");
    x->info.version = v ? (uint32_t)atoi(v) : 3;
    if (x->info.version == 3) { x->info.u.v3.ngraphs = 1; x->info.u.v3.graphs = &x->g; }
    else { x->info.u.v1.ngraphs = 1; x->info.u.v1.graphs = &x->g; }
    *info = &x->info;
    *info_size = sizeof x->info;
    return 0;
}
static qnn_system_provider sys_provider;
static const qnn_system_provider *sys_list[1];
qnn_rc QnnSystemInterface_getProviders(const qnn_system_provider ***out, uint32_t *n)
{
    sys_provider.name = "fake"; sys_provider.api.major = 1; sys_provider.api.minor = 16;
    sys_provider.f.context_create = sys_create; sys_provider.f.binary_info = sys_info; sys_provider.f.context_free = sys_free;
    sys_list[0] = &sys_provider;
    *out = sys_list; *n = 1;
    return 0;
}
#endif
