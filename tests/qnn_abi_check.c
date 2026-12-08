// SPDX-License-Identifier: GPL-3.0-or-later
// For developers who have Qualcomm's SDK: are selftest/qnn_abi.h's layouts those of the SDK's own headers? Nothing of the SDK is needed to build the self-test.
//   clang --target=aarch64-linux-android33 -fsyntax-only -I <SDK>/include/QNN -I selftest tests/qnn_abi_check.c
#include <stdarg.h>
#include "QnnInterface.h"
#include "qnn_abi.h"
#define SAME(a, b) _Static_assert((a) == (b), #a " is " #b)
SAME(QNN_TENSOR_SIZE_2, sizeof(Qnn_Tensor_t));
SAME(QNN_TENSOR_SIZE_1, 8 + sizeof(Qnn_TensorV1_t));
SAME(offsetof(qnn_tensor, id), offsetof(Qnn_Tensor_t, v1.id));
SAME(offsetof(qnn_tensor, data_type), offsetof(Qnn_Tensor_t, v1.dataType));
SAME(offsetof(qnn_tensor, q), offsetof(Qnn_Tensor_t, v1.quantizeParams));
SAME(offsetof(qnn_tensor, q.u.so.scale), offsetof(Qnn_Tensor_t, v1.quantizeParams.scaleOffsetEncoding.scale));
SAME(offsetof(qnn_tensor, rank), offsetof(Qnn_Tensor_t, v1.rank));
SAME(offsetof(qnn_tensor, dims), offsetof(Qnn_Tensor_t, v1.dimensions));
SAME(offsetof(qnn_tensor, mem_type), offsetof(Qnn_Tensor_t, v1.memType));
SAME(offsetof(qnn_tensor, data), offsetof(Qnn_Tensor_t, v1.clientBuf.data));
SAME(offsetof(qnn_tensor, bytes), offsetof(Qnn_Tensor_t, v1.clientBuf.dataSize));
SAME(QNN_PARAM_SIZE(QNN_TENSOR_SIZE_2), sizeof(Qnn_Param_t));
SAME(offsetof(qnn_param, u.scalar.u32), offsetof(Qnn_Param_t, scalarParam.uint32Value));
SAME(offsetof(qnn_op, params), offsetof(Qnn_OpConfig_t, v1.params));
SAME(offsetof(qnn_op, in), offsetof(Qnn_OpConfig_t, v1.inputTensors));
SAME(offsetof(qnn_op, out), offsetof(Qnn_OpConfig_t, v1.outputTensors));
SAME(sizeof(qnn_op), sizeof(Qnn_OpConfig_t));
SAME(offsetof(qnn_provider, core), offsetof(QnnInterface_t, apiVersion));
SAME(offsetof(qnn_provider, f), offsetof(QnnInterface_t, QNN_INTERFACE_VER_NAME));
#define FN(mine, theirs) SAME(offsetof(qnn_functions, mine), offsetof(QNN_INTERFACE_VER_TYPE, theirs))
FN(backend_create, backendCreate); FN(backend_build_id, backendGetBuildId); FN(backend_free, backendFree); FN(context_create, contextCreate); FN(context_free, contextFree);
FN(graph_create, graphCreate); FN(graph_add_node, graphAddNode); FN(graph_finalize, graphFinalize); FN(graph_execute, graphExecute); FN(tensor_create_graph, tensorCreateGraphTensor);
FN(log_create, logCreate); FN(log_free, logFree);
SAME(QNN_U32, QNN_DATATYPE_UINT_32); SAME(QNN_U8Q, QNN_DATATYPE_UFIXED_POINT_8); SAME(QNN_S32Q, QNN_DATATYPE_SFIXED_POINT_32);
SAME(QNN_APP_WRITE, QNN_TENSOR_TYPE_APP_WRITE); SAME(QNN_APP_READ, QNN_TENSOR_TYPE_APP_READ); SAME(QNN_STATIC, QNN_TENSOR_TYPE_STATIC);
// the upscaling demo's per-channel numbers (demo/net.c)
SAME(sizeof(qnn_scale_offset), sizeof(Qnn_ScaleOffset_t));
SAME(offsetof(qnn_tensor, q.u.axis.axis), offsetof(Qnn_Tensor_t, v1.quantizeParams.axisScaleOffsetEncoding.axis));
SAME(offsetof(qnn_tensor, q.u.axis.n), offsetof(Qnn_Tensor_t, v1.quantizeParams.axisScaleOffsetEncoding.numScaleOffsets));
SAME(offsetof(qnn_tensor, q.u.axis.so), offsetof(Qnn_Tensor_t, v1.quantizeParams.axisScaleOffsetEncoding.scaleOffset));
SAME(QNN_S8Q, QNN_DATATYPE_SFIXED_POINT_8); SAME(QNN_NATIVE, QNN_TENSOR_TYPE_NATIVE); SAME(1, QNN_DEFINITION_DEFINED);
SAME(QNN_SCALE_OFFSET, QNN_QUANTIZATION_ENCODING_SCALE_OFFSET); SAME(QNN_AXIS_SCALE_OFFSET, QNN_QUANTIZATION_ENCODING_AXIS_SCALE_OFFSET);
