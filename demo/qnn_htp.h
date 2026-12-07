// SPDX-License-Identifier: GPL-3.0-or-later
// The rest of QNN's interface that the upscaler needs from Qualcomm's AI Runtime (QAIRT 2.52, QNN interface 2.41): the device, its power
// vote, memory the DSP shares and kept networks (a context's binary form, read back with QNN's System library), written out here like
// selftest/qnn_abi.h (nothing of Qualcomm's is in this repository). The layouts are checked against the SDK's own headers by
// tests/qnn_htp_check.c (where the SDK is at hand: demo\build.ps1 -Qairt).
#pragma once
#include <stdint.h>

#include "qnn_abi.h"

// The functions that follow qnn_functions in a provider of interface 2.41 or later (later versions add only at the end)
enum { QNN_MORE_MINOR = 41 };
typedef struct {
    void *profile[7];   // create, set config, events, sub-events, event data, extended event data, free
    qnn_rc (*mem_register)(qnn_handle context, const void *descriptors, uint32_t n, qnn_handle *handles);
    qnn_rc (*mem_deregister)(const qnn_handle *handles, uint32_t n);
    void *device_platform_info, *device_free_platform_info;
    qnn_rc (*device_infrastructure)(void **infrastructure);
    qnn_rc (*device_create)(qnn_handle log, const void **config, qnn_handle *device);
    void *device_set_config, *device_info;
    qnn_rc (*device_free)(qnn_handle device);
} qnn_functions_more;
// NULL unless the provider is interface 2.41 or later (only those are known to have this layout here)
static inline const qnn_functions_more *qnn_more_of(const qnn_provider *p)
{
    return p->core[0] == 2 && p->core[1] >= QNN_MORE_MINOR ? (const qnn_functions_more *)(const void *)(&p->f + 1) : NULL;
}

// The HTP device's infrastructure: its power vote
typedef struct {
    qnn_rc (*create_id)(uint32_t device, uint32_t core, uint32_t *id);
    qnn_rc (*destroy_id)(uint32_t id);
    qnn_rc (*set_power)(uint32_t id, const void **configs);   // NULL-terminated list of qnn_power
    void *set_memory;
} qnn_htp_perf;
typedef struct { uint32_t type, pad; qnn_htp_perf perf; } qnn_htp_infrastructure;   // type 0: perf

enum { QNN_POWER_DCVS_V3 = 1, QNN_POWER_RPC_LATENCY = 2, QNN_POWER_RPC_POLLING = 3 };
enum { QNN_POWER_MODE_PERFORMANCE = 0x10, QNN_VCORNER_MAX = 0xA0 };
typedef struct {
    uint32_t context, set_dcvs, dcvs, mode, set_sleep_latency, sleep_latency, set_sleep_disable, sleep_disable;
    uint32_t set_bus, bus_min, bus_target, bus_max, set_core, core_min, core_target, core_max;
} qnn_dcvs_v3;
typedef struct {
    uint32_t option;
    union { qnn_dcvs_v3 dcvs; uint32_t value; uint32_t room[32]; } u;   // (room: longer than any member, as QNN may read the whole structure)
} qnn_power;

// Memory the DSP shares, as a tensor's buffer: a window of an rpcmem block (QNN_MEM_TYPE_CUSTOM with an HTP shared-buffer descriptor)
enum { QNN_MEM_CUSTOM = 2, QNN_HTP_SHARED_BUFFER = 1, QNN_TENSOR_MEM_HANDLE = 1 };
typedef struct { uint32_t type, pad; uint64_t size; int32_t fd, pad2; uint64_t offset; } qnn_htp_mem;
typedef struct {
    uint32_t ndim, pad; uint32_t *dims; const char *shape;
    uint32_t data_type, mem_type;
    union { void *custom; uint64_t room[2]; } u;
} qnn_mem_descriptor;

// Kept networks. Four entries of qnn_abi.h's table (void * there), as they are called: a context's binary form, its size, a context made
// from one, and a graph found in it by name
typedef qnn_rc (*qnn_context_binary_size_fn)(qnn_handle context, uint64_t *size);
typedef qnn_rc (*qnn_context_binary_fn)(qnn_handle context, void *buffer, uint64_t size, uint64_t *written);
typedef qnn_rc (*qnn_context_from_binary_fn)(qnn_handle backend, qnn_handle device, const void **config, const void *buffer, uint64_t size,
                                             qnn_handle *context, qnn_handle profile);
typedef qnn_rc (*qnn_graph_retrieve_fn)(qnn_handle context, const char *name, qnn_handle *graph);
enum { QNN_U8 = 0x0108 };   // plain 8 bits (a kept graph's tensors may be listed so)

// QNN's System library (libQnnSystem.so): what a context's binary form holds, which a context made from it does not tell (its tensors' ids)
typedef struct { uint32_t major, minor, patch; } qnn_version;
typedef struct {   // the start of the System interface's table
    qnn_rc (*context_create)(qnn_handle *sys_context);
    qnn_rc (*binary_info)(qnn_handle sys_context, void *buffer, uint64_t size, const void **info, uint64_t *info_size);
    void *metadata;
    qnn_rc (*context_free)(qnn_handle sys_context);
} qnn_system_functions;
typedef struct { uint32_t backend_id; const char *name; qnn_version api; qnn_system_functions f; } qnn_system_provider;
typedef qnn_rc (*qnn_get_system_providers)(const qnn_system_provider ***list, uint32_t *n);
enum { QNN_SYSTEM_MAJOR = 1 };

// A binary form's description: versions 1 and 2 (2 adds a field at the end), and 3 (without the hardware blob), all with the graphs
typedef struct {
    uint32_t backend_id; const char *build; qnn_version core, backend; const char *soc;
    qnn_version hw_blob, context_blob; uint32_t hw_size; void *hw; uint64_t context_size;
    uint32_t ntensors; void *tensors; uint32_t ngraphs; const void *graphs; void *platform;
} qnn_binary_info_v1;
typedef struct {
    uint32_t backend_id; const char *build; qnn_version core, backend; const char *soc;
    qnn_version context_blob; uint64_t context_size;
    uint32_t ntensors; void *tensors; uint32_t ngraphs; const void *graphs; void *platform;
    uint32_t metadata_size; void *metadata; uint32_t soc_model;
} qnn_binary_info_v3;
typedef struct { uint32_t version; union { qnn_binary_info_v1 v1; qnn_binary_info_v3 v3; } u; } qnn_binary_info;
// A graph's description (versions 1 to 3 begin the same: its name, inputs and outputs, as the tensors QNN made them)
typedef struct { const char *name; uint32_t nin; const qnn_tensor *in; uint32_t nout; const qnn_tensor *out; } qnn_graph_info_v1;
typedef struct { uint32_t version; union { qnn_graph_info_v1 v1; uint64_t room[10]; } u; } qnn_graph_info;
