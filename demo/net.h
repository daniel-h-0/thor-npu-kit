// SPDX-License-Identifier: GPL-3.0-or-later
// A 2x upscaling network in 8 bits (a .net file): its plan and numbers, a plain reference for each operation, and the same network on the
// NPU's tensor unit through Qualcomm's AI Runtime (QAIRT 2.52's QNN HTP libraries, from a folder the caller names; a device's own older QNN
// cannot run these networks exactly). The interface is written out in qnn_abi.h and qnn_htp.h; nothing of Qualcomm's is in these files.
// With this runtime and its power vote, the reference times on an AYN Thor (Snapdragon 8 Gen 2): ArtCNN C4F16 1.73 ms and FSRCNNX 16-0-4-1
// 2.31 ms a 540p picture.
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
//   ranges <name> <rows>               the act and b lines that follow, up to the next ranges line, are a set of the network's numbers for
//                                      pictures of <rows> rows or more (activation ranges calibrated on pictures of that size). Act and b
//                                      lines before any ranges line, or after one with 0 rows at the start, are the first set, for every
//                                      size up to the next. Each set gives every act and every b once; w, v and alpha are the same for all
//                                      and come before the second set. At most NET_SETS sets, their rows increasing.
// The input, "in8", has 4 channels: the brightness in the first, zeros in the other three (faster on this NPU than one channel).
// ArtCNN's and FSRCNNX's files carry two sets: q540 for pictures of up to 600 rows, q720 from 601.
#pragma once
#include <stddef.h>
#include <stdint.h>

#include <limits.h>

#include "qnn_htp.h"

enum { NET_NODES = 24, NET_NAME = 16, NET_IN_CH = 4, NET_OUT_CH = 4, NET_SETS = 4 };
typedef struct {
    char kind;                       // 'c' conv, 'p' prelu, 'a' add
    char name[NET_NAME];
    int src, src2;                   // the inputs: node indexes, -1 the network's input
    int k, cin, ch;                  // ch: the result's channels
    qnn_scale_offset enc[NET_SETS];  // the result's encoding, in each set
    float *wscale; int8_t *v; int32_t *bias[NET_SETS];   // conv (the bias in each set)
    qnn_scale_offset slope; uint8_t *alpha;              // prelu
} net_node;
typedef struct {
    char id[32];
    qnn_scale_offset in[NET_SETS];   // the input's encoding, in each set
    int n, out;
    net_node node[NET_NODES];
    int sets;                        // 1 to NET_SETS
    int set_rows[NET_SETS];          // set s is for pictures of set_rows[s] rows up to the next set's (set_rows[0] is 0)
    char set_name[NET_SETS][NET_NAME];   // (may be empty)
} net_def;

int net_parse(const char *text, net_def *d, char *why, size_t n);   // 1: parsed and complete
void net_free(net_def *d);
// The set of numbers for a picture of h rows
int net_set_for(const net_def *d, int h);

// The reference, each with the set of numbers for h rows. Node i on 8-bit inputs (in[0], and in[1] for an add; h x w x their channels), to
// its 8-bit result (rounded to nearest; the NPU rounds its own way: within one level). With pre, a PReLU reads pre (its convolution's real
// result before rounding, h x w x ch) instead of in[0]: that is how the NPU computes a PReLU right after a convolution. real (may be NULL)
// receives the result before rounding.
void net_ref(const net_def *d, int i, const uint8_t *const in[2], const float *pre, int h, int w, uint8_t *out, float *real);
// The whole network on the reference (the set for h), in8 (h x w x 4) to the answer (h x w x 4)
void net_ref_all(const net_def *d, const uint8_t *in8, int h, int w, uint8_t *answer);
// The answer (h x w x 4) as the brightness at twice the size (2h x 2w)
void net_unpack(const uint8_t *answer, int h, int w, uint8_t *y2);

// How the convolutions' numbers go to QNN: NET_ENC_FILE as the file has them (signed 8-bit weights, one scale an output channel, the bias a
// scale a channel); NET_ENC_U8 the same numbers as unsigned 8 bits with offset -128. Never requantized.
enum { NET_ENC_FILE = 0, NET_ENC_U8 = 1 };
extern int net_encoding;      // for the next net_graph_build

// One thread at a time: a runtime, the graphs made on it and net_encoding (read by every build and load) are used by one thread, and every
// graph is freed (net_graph_free) before its runtime is closed (net_runtime_close frees the device and backend the graphs were made on).

// Qualcomm's runtime, opened once for the process
typedef struct {
    qnn_functions f;
    const qnn_functions_more *m;
    uint32_t minor;                  // QNN's interface: 2.minor
    char build[96], dir[PATH_MAX];   // the backend's build id; the folder the runtime must come from
    qnn_handle log, backend, device;
    uint32_t power_id;
    int power;                       // 1: the performance vote is in place
    void *(*rpc_alloc)(int heap, uint32_t flags, int size);
    void (*rpc_free)(void *p);
    int (*rpc_to_fd)(void *p);
    const qnn_system_functions *sys; // QNN's System library, opened from dir at the first net_graph_load (NULL: not yet, or not there)
    int sys_tried;
    char sys_why[160];               // why not, if not
} net_runtime;
// Opens the runtime in dir: libQnnHtp.so must load from there (LD_LIBRARY_PATH and ADSP_LIBRARY_PATH start with dir), then its device and the
// performance vote the reference times were taken with (DCVS off, performance mode, the highest corners, the DSP kept awake, RPC polling
// 9999 us). 0: ok; else the failing step (demo_step) and the reason in why. Nothing here starts the NPU: without it the device is refused.
int net_runtime_open(net_runtime *rt, const char *dir, char *why, size_t n);
// 0 if every QNN library this process has loaded is a file of the runtime's folder; else the first other one in why
int net_runtime_own(const net_runtime *rt, char *why, size_t n);
void net_runtime_close(net_runtime *rt);

// The network on the NPU
typedef struct {
    const net_runtime *rt;
    qnn_handle context, graph;
    qnn_tensor in, res[NET_NODES];   // as created (the ids QNN gave them)
    int read[NET_NODES];             // the results read back
    int h, w;
    double prepare_ms;
    uint8_t *mem;                    // answer-only networks: one block the DSP shares, the input at 0, the answer at out_off
    size_t mem_size, out_off;
    int fd;
    qnn_handle hin, hout;
    double copy_in_ms, exec_ms, copy_out_ms;   // the last run: copying the input in, QNN's execute alone, copying the answer out
    void *keep;                      // the dimensions, names and encodings its tensors point to, freed with it
    int set;                         // the set of numbers it was made with (net_set_for its h)
    int kept;                        // net_graph_load: NET_KEPT_*, what became of the kept network
    int kept_saved;                  // net_graph_load: 1 if the network it prepared was kept for the next time
    char kept_note[400];             // net_graph_load: the same in words (with the file, and why not if not)
} net_graph;
// Builds and prepares the network for h x w. read_all: every result is read back through the process's own memory (for a check); else only
// the answer, through the shared block (as an upscaler runs it). 0: ok; else the failing step (demo_step) and QNN's error in why.
int net_graph_build(net_graph *g, const net_runtime *rt, const net_def *d, int h, int w, int read_all, char *why, size_t n);

// Kept networks: a network prepared once is kept as QNN's binary form of it in a folder the caller
// names, and made from that the next time (tens of milliseconds instead of most of a second, and libQnnHtpPrepare.so is not needed).
enum {
    NET_KEPT_OFF,           // no folder given: prepared, nothing kept
    NET_KEPT_LOADED,        // made from the kept network
    NET_KEPT_MISSING,       // none kept yet: prepared (and kept)
    NET_KEPT_UNREADABLE,    // the file could not be read, or is truncated, damaged or not a kept network: prepared (and kept anew)
    NET_KEPT_OTHER_QAIRT,   // kept by another QNN build: prepared (and kept anew)
    NET_KEPT_OTHER_NETWORK, // kept for other numbers, another size or another encoding: prepared (and kept anew)
    NET_KEPT_REFUSED,       // QNN refused it, or it is not this network's graph: prepared (and kept anew)
    NET_KEPT_NO_SYSTEM,     // QNN's System library is not in the runtime's folder: prepared, nothing kept (it could not be read back)
};
const char *net_kept_word(int kept);   // "loaded", "missing", ...
// As net_graph_build for the answer alone (read_all 0), with the network kept in folder (made if missing; the caller's own, such as an
// app's files folder): <folder>/<id>_<w>x<h>.qnnctx is used when it was kept by this runtime's QNN build for these numbers (the set
// for h), this size and net_encoding, and is whole; else the network is prepared, then kept there (written aside as <file>.<pid>.part,
// then renamed in place; a part a process left goes at a later keep, once a minute old).
// g->kept, g->kept_saved and g->kept_note say which happened; g->prepare_ms is the time to ready either way. A kept network that fails
// is never an error: it is prepared. The folder keeps at most NET_KEPT_MAX kept networks (files ending .qnnctx): those used longest ago
// go. folder NULL: net_graph_build. rt: its System library is opened here, at the first call.
enum { NET_KEPT_MAX = 8 };
int net_graph_load(net_graph *g, net_runtime *rt, const net_def *d, int h, int w, const char *folder, char *why, size_t n);
// 1 if the process has a library of this file name loaded (libQnnHtpPrepare.so: is a kept start free of it?)
int net_loaded(const char *file);

// The kept file without QNN (for tests): its header records the QNN build, a hash of what made the network, the size, the encoding,
// and the payload's length and hash. net_kept_read returns NET_KEPT_LOADED with the payload (free it) if all of it holds, else the
// NET_KEPT_* that says why not, with note.
uint64_t net_kept_hash(const net_def *d, int h, int w, int encoding);
int net_kept_write(const char *path, const char *build, uint64_t hash, int h, int w, int encoding, const void *payload, size_t size,
                   char *note, size_t n);
int net_kept_read(const char *path, const char *build, uint64_t hash, int h, int w, int encoding, void **payload, size_t *size,
                  char *note, size_t n);
// One run: in8 (h x w x 4) in, each read result into out[i] (h x w x its channels; NULL for the others). 0: ok.
int net_graph_run(net_graph *g, const net_def *d, const uint8_t *in8, uint8_t *const out[NET_NODES]);
void net_graph_free(net_graph *g);
