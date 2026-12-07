// SPDX-License-Identifier: GPL-3.0-or-later
// The rest of QNN's interface that the upscaler needs from Qualcomm's AI Runtime (QAIRT 2.52, QNN interface 2.41): the device, its power
// vote and memory the DSP shares, written out here like selftest/qnn_abi.h (nothing of Qualcomm's is in this repository). The layouts are
// checked against the SDK's own headers by tests/qnn_htp_check.c (where the SDK is at hand: demo\build.ps1 -Qairt).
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
