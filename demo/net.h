// SPDX-License-Identifier: GPL-3.0-or-later
// A 2x upscaling network in 8 bits (demo/nets/*.net): its plan and numbers, a plain reference for each operation, and the same network on the
// NPU's tensor unit through the copy of Qualcomm's QNN that is part of the Thor's own system (selftest/qnn_abi.h; nothing of Qualcomm's is
// brought along).
//
// The file, one item a line ('#' starts a comment):
//   id <name>                          the network's name (the app shows it; DroidDeck's Neural filter uses the same names)
//   conv <name> <input> <k> 1 <ch>     convolution, kernel k x k, stride 1, zero padding (k - 1) / 2, ch channels out
//   prelu <name> <input>               PReLU, one slope a channel
//   add <name> <a> <b>                 sum
//   out <name>                         the answer: 4 channels, the four pixels of each 2x2 block (channel = row * 2 + column)
//   act <tensor> <scale> <offset>      an 8-bit activation's encoding, real = (code + offset) * scale; offset 0 is a ReLU
//   w <conv> <scale> ...               the weights' scales, one an output channel (signed 8-bit, symmetric)
//   v <conv> <value> ...               the weights, -128..127, in [ky][kx][cin][cout] order
//   b <conv> <value> ...               the bias, 32-bit, at the input's scale times each channel's weight scale
//   alpha <prelu> <scale> <offset> <byte> ...   the slopes: slope = (byte + offset) * scale
// The input, "in8", has 4 channels: the brightness in the first, zeros in the other three (faster on this NPU than one channel).
#pragma once
#include <stddef.h>
#include <stdint.h>

#include "qnn_abi.h"

enum { NET_NODES = 24, NET_NAME = 16, NET_IN_CH = 4, NET_OUT_CH = 4 };
typedef struct {
    char kind;                       // 'c' conv, 'p' prelu, 'a' add
    char name[NET_NAME];
    int src, src2;                   // the inputs: node indexes, -1 the network's input
    int k, cin, ch;                  // ch: the result's channels
    qnn_scale_offset enc;            // the result's encoding
    float *wscale; int8_t *v; int32_t *bias;          // conv
    qnn_scale_offset slope; uint8_t *alpha;           // prelu
} net_node;
typedef struct {
    char id[32];
    qnn_scale_offset in;
    int n, out;
    net_node node[NET_NODES];
} net_def;

int net_parse(const char *text, net_def *d, char *why, size_t n);   // 1: parsed and complete
void net_free(net_def *d);

// The reference: node i on 8-bit inputs (in[0], and in[1] for an add; h x w x their channels), to its 8-bit result (rounded to nearest; the
// NPU rounds its own way: within one level). With pre, a PReLU reads pre (its convolution's real result before rounding, h x w x ch)
// instead of in[0]: that is how the NPU computes a PReLU right after a convolution. real (may be NULL) receives the result before rounding.
void net_ref(const net_def *d, int i, const uint8_t *const in[2], const float *pre, int h, int w, uint8_t *out, float *real);
// The whole network on the reference, in8 (h x w x 4) to the answer (h x w x 4)
void net_ref_all(const net_def *d, const uint8_t *in8, int h, int w, uint8_t *answer);
// The answer (h x w x 4) as the brightness at twice the size (2h x 2w)
void net_unpack(const uint8_t *answer, int h, int w, uint8_t *y2);

// How the convolutions' numbers go to QNN. NET_ENC_FILE: as the file has them (signed 8-bit weights, one scale an output channel, the bias a
// scale a channel). NET_ENC_U8: the same numbers as unsigned 8 bits with offset -128 (the form of the kit's self-test; exact). NET_ENC_BIAS1:
// the 32-bit bias with one scale, the finest of the weights' (its rounding under half a step of the file's bias in every channel; the weights
// untouched). NET_ENC_W1 requantizes (no longer the file's numbers; for finding what an old QNN refuses): the
// weights and the bias with one scale each.
enum { NET_ENC_FILE = 0, NET_ENC_U8 = 1, NET_ENC_BIAS1 = 2, NET_ENC_W1 = 4 };
extern int net_encoding;      // for the next net_graph_build
extern qnn_handle net_log;    // QNN's log for the next net_graph_build (NULL: none)

// The network on the NPU
typedef struct {
    qnn_functions f;
    size_t T;                        // the size of one tensor structure in this QNN
    qnn_handle backend, context, graph;
    qnn_tensor in, res[NET_NODES];   // as created (the ids QNN gave them)
    int read[NET_NODES];             // the results read back
    int h, w;
    double prepare_ms;
    void *keep;                      // the dimensions, names and encodings its tensors point to, freed with it
} net_graph;
// Loads the system's QNN once (libQnnHtp.so). 0: ok, else the reason in why. minor: QNN's interface minor version.
int net_qnn_load(qnn_functions *f, uint32_t *minor, const char **build, char *why, size_t n);
// Builds and prepares the network for h x w. read_all: every result is read back (for the check), else only the answer.
// 0: ok; else the failing step's code (where) and QNN's error in why.
int net_graph_build(net_graph *g, const qnn_functions *f, size_t T, const net_def *d, int h, int w, int read_all, char *why, size_t n);
// One run: in8 (h x w x 4) in, each read result into out[i] (h x w x its channels; NULL for the others). 0: ok.
int net_graph_run(net_graph *g, const net_def *d, const uint8_t *in8, uint8_t *const out[NET_NODES]);
void net_graph_free(net_graph *g);
