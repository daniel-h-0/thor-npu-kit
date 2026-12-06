// SPDX-License-Identifier: GPL-3.0-or-later
// The little of Qualcomm's QNN interface that the tensor-unit check needs, written out here: the check uses the copy of QNN that is part of the Thor's own system
// (/vendor/lib64/libQnnHtp.so) and brings nothing of Qualcomm's along. Only the fields used have names that matter; the rest keeps the layout.
// Later versions of QNN made the tensor structure longer, and tensors are passed as arrays. So their distance (qnn_tensor_size) depends on the version found.
#pragma once
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>

typedef uint64_t qnn_rc;
typedef void *qnn_handle;

enum { QNN_U32 = 0x0132, QNN_U8Q = 0x0408, QNN_S8Q = 0x0308, QNN_S32Q = 0x0332 };    // data types
enum { QNN_APP_WRITE = 0, QNN_APP_READ = 1, QNN_NATIVE = 3, QNN_STATIC = 4 };         // tensor types
enum { QNN_UNDEFINED = 0x7fffffff };
enum { QNN_SCALE_OFFSET = 0, QNN_AXIS_SCALE_OFFSET = 1 };                             // quantization encodings
typedef struct { float scale; int32_t offset; } qnn_scale_offset;                     // float = (code + offset) * scale

typedef struct {
    uint32_t version, pad0;   // 1
    uint32_t id, pad1;
    const char *name;
    uint32_t type, format, data_type, pad2;
    struct {
        uint32_t defined, encoding;
        union {
            qnn_scale_offset so;                                                      // one for the whole tensor
            struct { int32_t axis; uint32_t n; const qnn_scale_offset *so; } axis;  // one for each index along one axis
            uint64_t room[4];
        } u;
    } q;
    uint32_t rank, pad3;
    uint32_t *dims;
    uint32_t mem_type, pad4;  // 0: a plain buffer
    void *data;
    uint32_t bytes, pad5;
    uint64_t longer[3];       // only in later versions: zero, and not counted in an earlier one's size
} qnn_tensor;
#define QNN_TENSOR_SIZE_1 offsetof(qnn_tensor, longer)
#define QNN_TENSOR_SIZE_2 sizeof(qnn_tensor)

typedef struct { uint32_t type, pad; const char *name; union { struct { uint32_t data_type, pad; uint32_t u32, pad2; } scalar; qnn_tensor tensor; } u; } qnn_param;
#define QNN_PARAM_SIZE(tensor_size) (offsetof(qnn_param, u) + (tensor_size))

typedef struct {
    uint32_t version, pad;    // 1
    const char *name, *package, *op;
    uint32_t nparams, pad1; void *params;
    uint32_t nin, pad2; void *in;
    uint32_t nout, pad3; void *out;
} qnn_op;

typedef struct {
    void *property;
    qnn_rc (*backend_create)(qnn_handle log, const void **config, qnn_handle *backend);
    void *backend_set_config, *backend_api_version;
    qnn_rc (*backend_build_id)(const char **id);
    void *backend_register, *backend_supported, *backend_validate;
    qnn_rc (*backend_free)(qnn_handle backend);
    qnn_rc (*context_create)(qnn_handle backend, qnn_handle device, const void **config, qnn_handle *context);
    void *context_set_config, *context_binary_size, *context_binary, *context_from_binary;
    qnn_rc (*context_free)(qnn_handle context, qnn_handle profile);
    qnn_rc (*graph_create)(qnn_handle context, const char *name, const void **config, qnn_handle *graph);
    void *graph_create_sub, *graph_set_config;
    qnn_rc (*graph_add_node)(qnn_handle graph, qnn_op op);
    qnn_rc (*graph_finalize)(qnn_handle graph, qnn_handle profile, qnn_handle signal);
    void *graph_retrieve;
    qnn_rc (*graph_execute)(qnn_handle graph, const void *in, uint32_t nin, void *out, uint32_t nout, qnn_handle profile, qnn_handle signal);
    void *graph_execute_async, *tensor_create_context;
    qnn_rc (*tensor_create_graph)(qnn_handle graph, void *tensor);
    qnn_rc (*log_create)(void (*callback)(const char *fmt, uint32_t level, uint64_t time, va_list args), uint32_t max_level, qnn_handle *log);
    void *log_set_level;
    qnn_rc (*log_free)(qnn_handle log);
} qnn_functions;

typedef struct { uint32_t backend_id, pad; const char *name; uint32_t core[3], backend[3]; qnn_functions f; } qnn_provider;
typedef qnn_rc (*qnn_get_providers)(const qnn_provider ***list, uint32_t *n);

// The functions of the provider found, in the order above: interface 2.9 put two of them in between (backend_set_config and graph_create_sub), and the Thor's own system has 2.0.
static inline qnn_functions qnn_functions_of(const qnn_provider *p)
{
    qnn_functions f;
    void **to = (void **)&f, *const *from = (void *const *)&p->f;
    for (size_t i = 0; i < sizeof f / sizeof *to; i++) {
        int later = i == offsetof(qnn_functions, backend_set_config) / sizeof *to || i == offsetof(qnn_functions, graph_create_sub) / sizeof *to;
        to[i] = later && p->core[1] < 9 ? NULL : *from++;
    }
    return f;
}
