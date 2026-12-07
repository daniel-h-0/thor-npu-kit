// SPDX-License-Identifier: GPL-3.0-or-later
// The app <-> helper protocol of the live demos (the app's side: app/java/thornpu/app/DemoLink.java, the same numbers).
//
// demo.sh (run by AYN's root service) starts "thor-npu-demo serve <app uid> <app folder>". The helper listens on <folder>/demo.sock (a
// SOCK_SEQPACKET socket, root's, mode 0666, in the app's private folder) for 15 seconds, takes the first connection whose peer is the app's uid, and serves it
// alone: it ends when the app closes the connection, after 30 seconds without a message, on BYE, or after any FAIL but NET's. Every message
// is one demo_msg (little-endian). One block of shared memory, made by the app (a memfd sealed against shrinking) and sent with HELLO, carries
// the pictures; nothing else crosses: no paths, no sizes but the fixed ones below. Its input and output have two banks each, so that the app
// can fill one while the NPU works on the other: FRAME.c names the bank (0 or 1).
//   HELLO  a = the demo (1 frame generation, 2 upscale), b = the memory's size; text = the network's id (upscale)
//          frame generation: the engine of lsfg-hexagon at 1920x1080 with the user's Lossless.dll; upscale: the network <id>.net at 960x540
//          on Qualcomm's QNN runtime (QAIRT 2.52, carried by the app; never the Thor's own), with nnupd's performance vote. Answer READY (a = the multipliers it can do, as bits 1 << m; c = the network's operations; d = how its
//          numbers went to QNN, net.h's NET_ENC_*; f[0] = ms to prepare; text = what runs) or FAIL. The app may close the connection or
//          send BYE while the engine prepares: the helper ends.
//   NET    text = another network's id (upscale): READY, or FAIL (the helper goes on, with no network until a NET succeeds)
//   FRAME  frame generation: a = the game frame's number (consecutive for motion), b = the multiplier (2..4), c = the bank. IN holds its
//          brightness (1920x1080, 8 bits, row 0 at the top). The helper makes the six smaller levels, asks for the motion at k / b for
//          k = 1 .. b - 1, and puts each set's three regions (g0m, d0o1, d0_o2: 480x270, 4 half floats a texel, already scaled) into OUT,
//          set after set. DONE: a = 1 if the sets hold motion (from the second consecutive frame on), b = the sets written; f[0] = ms on the
//          NPU (each request to its answer, summed: the self-test's timer), f[1] = ms halving (the six levels), f[2] = ms converting the
//          answers, f[3] = the engine's own ms for the motion, f[4] = ms copying the brightness and levels into the engine's memory, f[5] = ms
//          copying motion out of it (every set but the last), f[6] = the helper's ms from the FRAME to its DONE.
//          upscale: c = the bank. IN holds the network's input (960x540x4: the brightness, then three zeros); OUT receives its answer
//          (960x540x4: the four pixels of each 2x2 block, channel = row * 2 + column). a = 1: TRUTH holds the 1920x1080 brightness drawn at
//          full size, for the scores. DONE: f[0] = ms of QNN's execute alone (the figure nnupd reports), f[3] = ms copying IN into the
//          memory the DSP shares, f[4] = ms copying the answer out of it into OUT, f[5] = the helper's ms from the FRAME to its DONE; with
//          a = 1, f[1] and f[2] the brightness PSNR (dB) of the NPU's picture and of a bilinear doubling against TRUTH.
//   PING   DONE, nothing else
//   BYE    the helper ends
#pragma once
#include <stdint.h>

#define DEMO_MAGIC 0x4d444e54u   // "TNDM"
enum { DEMO_HELLO = 1, DEMO_NET, DEMO_FRAME, DEMO_PING, DEMO_BYE, DEMO_READY = 16, DEMO_DONE, DEMO_FAIL };
enum { DEMO_FG = 1, DEMO_UP = 2 };
typedef struct {
    uint32_t magic, type, seq, status;   // status: FAIL's code
    uint32_t a, b, c, d;
    float f[8];
    char text[160];                      // FAIL: the reason; HELLO, NET, READY: the network's id; NUL-terminated
} demo_msg;
_Static_assert(sizeof(demo_msg) == 224, "demo_msg is 224 bytes");

enum {
    DEMO_W = 1920, DEMO_H = 1080,                      // frame generation's flow size, the upscaler's output
    DEMO_MW = 480, DEMO_MH = 270, DEMO_REGIONS = 3,    // a motion region
    DEMO_REGION = DEMO_MW * DEMO_MH * 8,               // its bytes (4 half floats a texel)
    DEMO_SET = DEMO_REGIONS * DEMO_REGION,             // one motion set
    DEMO_INB = 507 * 4096,                             // an input bank: 1920x1080 brightness, or the 960x540x4 input
    DEMO_OUTB = 3 * DEMO_SET,                          // an output bank: up to three motion sets, or the 960x540x4 answer
    DEMO_IN = 0,                                       // bank c at DEMO_IN + c * DEMO_INB
    DEMO_OUT = 2 * DEMO_INB,                           // bank c at DEMO_OUT + c * DEMO_OUTB
    DEMO_TRUTH = DEMO_OUT + 2 * DEMO_OUTB,             // 1920x1080 brightness (upscale scores)
    DEMO_SIZE = DEMO_TRUTH + DEMO_INB,                 // the memory the app makes: 24892416 bytes
};
_Static_assert(DEMO_W * DEMO_H <= DEMO_INB && DEMO_W * DEMO_H <= DEMO_OUTB, "the pictures fit");
_Static_assert(DEMO_SIZE == 24892416, "DemoLink.java has the same size");
