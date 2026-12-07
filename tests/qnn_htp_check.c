// SPDX-License-Identifier: GPL-3.0-or-later
// For developers who have Qualcomm's SDK (QAIRT 2.52): are demo/qnn_htp.h's layouts, and selftest/qnn_abi.h's at interface 2.41, those of the
// SDK's own headers? demo\build.ps1 -Qairt <SDK> checks it (and tests/qnn_abi_check.c) before building; nothing of the SDK is needed otherwise.
//   clang --target=aarch64-linux-android33 -fsyntax-only -I <SDK>/include/QNN -I selftest -I demo tests/qnn_htp_check.c
// A wrong layout would not crash: it would slow the network down or vote for nothing.
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>

#include "HTP/QnnHtpDevice.h"
#include "HTP/QnnHtpMem.h"
#include "HTP/QnnHtpPerfInfrastructure.h"
#include "QnnInterface.h"
#include "QnnMem.h"

#include "qnn_htp.h"

#define SAME(kit, qnn) _Static_assert(sizeof(kit) == sizeof(qnn), #kit " is not the size of " #qnn)
#define AT(kit, kf, qnn, qf) _Static_assert(offsetof(kit, kf) == offsetof(qnn, qf), #kit "." #kf " is not at " #qnn "." #qf)

_Static_assert(QNN_API_VERSION_MAJOR == 2 && QNN_API_VERSION_MINOR >= QNN_MORE_MINOR, "the SDK's interface is not 2.41 or later");
// The function table: qnn_functions and qnn_functions_more back to back are the start of QNN_INTERFACE_VER_TYPE
typedef struct { qnn_functions a; qnn_functions_more b; } kit_table;
AT(kit_table, a.backend_create, QNN_INTERFACE_VER_TYPE, backendCreate);
AT(kit_table, a.backend_build_id, QNN_INTERFACE_VER_TYPE, backendGetBuildId);
AT(kit_table, a.backend_free, QNN_INTERFACE_VER_TYPE, backendFree);
AT(kit_table, a.context_create, QNN_INTERFACE_VER_TYPE, contextCreate);
AT(kit_table, a.context_free, QNN_INTERFACE_VER_TYPE, contextFree);
AT(kit_table, a.graph_create, QNN_INTERFACE_VER_TYPE, graphCreate);
AT(kit_table, a.graph_add_node, QNN_INTERFACE_VER_TYPE, graphAddNode);
AT(kit_table, a.graph_finalize, QNN_INTERFACE_VER_TYPE, graphFinalize);
AT(kit_table, a.graph_execute, QNN_INTERFACE_VER_TYPE, graphExecute);
AT(kit_table, a.tensor_create_graph, QNN_INTERFACE_VER_TYPE, tensorCreateGraphTensor);
AT(kit_table, a.log_create, QNN_INTERFACE_VER_TYPE, logCreate);
AT(kit_table, a.log_free, QNN_INTERFACE_VER_TYPE, logFree);
AT(kit_table, b.profile, QNN_INTERFACE_VER_TYPE, profileCreate);
AT(kit_table, b.mem_register, QNN_INTERFACE_VER_TYPE, memRegister);
AT(kit_table, b.mem_deregister, QNN_INTERFACE_VER_TYPE, memDeRegister);
AT(kit_table, b.device_infrastructure, QNN_INTERFACE_VER_TYPE, deviceGetInfrastructure);
AT(kit_table, b.device_create, QNN_INTERFACE_VER_TYPE, deviceCreate);
AT(kit_table, b.device_free, QNN_INTERFACE_VER_TYPE, deviceFree);
// The provider: its version numbers, then the table
AT(qnn_provider, core, QnnInterface_t, apiVersion.coreApiVersion);
AT(qnn_provider, backend, QnnInterface_t, apiVersion.backendApiVersion);
AT(qnn_provider, f, QnnInterface_t, QNN_INTERFACE_VER_NAME);
// Tensors (version 2, the size used from interface 2.14 on), parameters and operations
SAME(qnn_tensor, Qnn_Tensor_t);
AT(qnn_tensor, version, Qnn_Tensor_t, version);
AT(qnn_tensor, id, Qnn_Tensor_t, v2.id);
AT(qnn_tensor, name, Qnn_Tensor_t, v2.name);
AT(qnn_tensor, type, Qnn_Tensor_t, v2.type);
AT(qnn_tensor, data_type, Qnn_Tensor_t, v2.dataType);
AT(qnn_tensor, q, Qnn_Tensor_t, v2.quantizeParams);
AT(qnn_tensor, q.u.axis.so, Qnn_Tensor_t, v2.quantizeParams.axisScaleOffsetEncoding.scaleOffset);
AT(qnn_tensor, rank, Qnn_Tensor_t, v2.rank);
AT(qnn_tensor, dims, Qnn_Tensor_t, v2.dimensions);
AT(qnn_tensor, mem_type, Qnn_Tensor_t, v2.memType);
AT(qnn_tensor, data, Qnn_Tensor_t, v2.clientBuf.data);
AT(qnn_tensor, data, Qnn_Tensor_t, v2.memHandle);
AT(qnn_tensor, bytes, Qnn_Tensor_t, v2.clientBuf.dataSize);
AT(qnn_param, u.tensor, Qnn_Param_t, tensorParam);
AT(qnn_op, params, Qnn_OpConfig_t, v1.params);
AT(qnn_op, in, Qnn_OpConfig_t, v1.inputTensors);
AT(qnn_op, out, Qnn_OpConfig_t, v1.outputTensors);
SAME(qnn_op, Qnn_OpConfig_t);
_Static_assert(QNN_TENSOR_SIZE_2 == sizeof(Qnn_Tensor_t), "a version 2 tensor's stride");
_Static_assert(QNN_TENSORMEMTYPE_MEMHANDLE == QNN_TENSOR_MEM_HANDLE, "the memory handle's tensor memory type");
// The power vote
AT(qnn_htp_infrastructure, perf, QnnHtpDevice_Infrastructure_t, perfInfra);
AT(qnn_htp_infrastructure, perf.create_id, QnnHtpDevice_Infrastructure_t, perfInfra.createPowerConfigId);
AT(qnn_htp_infrastructure, perf.set_power, QnnHtpDevice_Infrastructure_t, perfInfra.setPowerConfig);
AT(qnn_power, u, QnnHtpPerfInfrastructure_PowerConfig_t, dcvsV3Config);
AT(qnn_power, u.value, QnnHtpPerfInfrastructure_PowerConfig_t, rpcPollingTimeConfig);
_Static_assert(sizeof(qnn_power) >= sizeof(QnnHtpPerfInfrastructure_PowerConfig_t), "a power setting is at least QNN's size");
SAME(qnn_dcvs_v3, QnnHtpPerfInfrastructure_DcvsV3_t);
AT(qnn_dcvs_v3, mode, QnnHtpPerfInfrastructure_DcvsV3_t, powerMode);
AT(qnn_dcvs_v3, sleep_disable, QnnHtpPerfInfrastructure_DcvsV3_t, sleepDisable);
AT(qnn_dcvs_v3, bus_max, QnnHtpPerfInfrastructure_DcvsV3_t, busVoltageCornerMax);
AT(qnn_dcvs_v3, core_max, QnnHtpPerfInfrastructure_DcvsV3_t, coreVoltageCornerMax);
_Static_assert(QNN_POWER_DCVS_V3 == QNN_HTP_PERF_INFRASTRUCTURE_POWER_CONFIGOPTION_DCVS_V3 &&
               QNN_POWER_RPC_LATENCY == QNN_HTP_PERF_INFRASTRUCTURE_POWER_CONFIGOPTION_RPC_CONTROL_LATENCY &&
               QNN_POWER_RPC_POLLING == QNN_HTP_PERF_INFRASTRUCTURE_POWER_CONFIGOPTION_RPC_POLLING_TIME, "the power options");
_Static_assert(QNN_POWER_MODE_PERFORMANCE == QNN_HTP_PERF_INFRASTRUCTURE_POWERMODE_PERFORMANCE_MODE &&
               QNN_VCORNER_MAX == DCVS_VOLTAGE_VCORNER_MAX_VOLTAGE_CORNER, "the power mode and the corner");
// Shared memory
SAME(qnn_htp_mem, QnnMemHtp_Descriptor_t);
AT(qnn_htp_mem, size, QnnMemHtp_Descriptor_t, size);
AT(qnn_htp_mem, fd, QnnMemHtp_Descriptor_t, sharedBufferConfig.fd);
AT(qnn_htp_mem, offset, QnnMemHtp_Descriptor_t, sharedBufferConfig.offset);
_Static_assert(QNN_HTP_SHARED_BUFFER == QNN_HTP_MEM_SHARED_BUFFER && QNN_MEM_CUSTOM == QNN_MEM_TYPE_CUSTOM, "the shared buffer's types");
SAME(qnn_mem_descriptor, Qnn_MemDescriptor_t);
AT(qnn_mem_descriptor, dims, Qnn_MemDescriptor_t, memShape.dimSize);
AT(qnn_mem_descriptor, shape, Qnn_MemDescriptor_t, memShape.shapeConfig);
AT(qnn_mem_descriptor, data_type, Qnn_MemDescriptor_t, dataType);
AT(qnn_mem_descriptor, mem_type, Qnn_MemDescriptor_t, memType);
AT(qnn_mem_descriptor, u.custom, Qnn_MemDescriptor_t, customInfo);

