// SPDX-License-Identifier: GPL-3.0-or-later
// The parts of the NPU that frame generation uses (the vector unit and its fast memory), checked to the last bit: the whole frame generation engine on made-up weights
// and computed pictures, against the answers its code gives in Qualcomm's simulator (exact/make.py). It needs no Lossless.dll and nothing of it is in here.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <zlib.h>

#include "lsfg_npu_engine.h"
#include "selftest.h"
#include "exact/sums.h"

__asm__(".section .rodata\n.global exact_params\n.global exact_params_end\n.balign 16\nexact_params:\n.incbin \"exact/params.bin\"\nexact_params_end:\n.byte 0\n.previous\n");
extern const uint8_t exact_params[], exact_params_end[];

static void picture(uint8_t *p, uint32_t w, uint32_t h, uint32_t level, uint32_t n)   // exact/make.py's picture(), bit for bit
{
    for (uint32_t y = 0; y < h; y++)
        for (uint32_t x = 0; x < w; x++) {
            const uint32_t mx = x + 3 * n;
            uint32_t a = (mx * 73856093u) ^ (y * 19349663u) ^ (level * 83492791u), s = (mx * (level + 1) * 2 + y * 3) & 511u;
            a ^= a >> 13; a *= 0x5bd1e995u; a ^= a >> 15;
            p[y * w + x] = (uint8_t)(((mx >> 5) ^ (y >> 5)) & 1u ? a : s < 256 ? s : 511 - s);
        }
}

int test_exact(const char *folder)
{
    char why[256] = "", path[512];
    const lsfg_npu_rpc *rpc = lsfg_npu_rpc_get(why, sizeof why);
    if (!rpc) { printf("  not tested: %s\n", why); return TEST_SKIPPED; }
    snprintf(path, sizeof path, "%s/made-up-weights.bin", folder);
    FILE *f = fopen(path, "wb");
    const size_t np = (size_t)(exact_params_end - exact_params);
    const int written = f && fwrite(exact_params, 1, np, f) == np;
    if (f && fclose(f)) return TEST_SKIPPED;
    lsfg_npu_engine *e = NULL;
    int rc = written ? lsfg_npu_engine_open_frame(rpc, &e, EXACT_W, EXACT_H, path, NULL, why, sizeof why) : -1;
    unlink(path);
    if (rc) { printf("  not tested: the NPU could not be opened (%s)\n", written ? why : "no room for a file"); return TEST_SKIPPED; }

    int w[7], h[7];
    lsfg_npu_engine_sizes(e, w, h, (int[6]){0}, (int[6]){0});
    const size_t no = (size_t)w[0] * (size_t)h[0] * 8;
    size_t frame = 0;
    for (int l = 0; l < 7; l++) frame += (size_t)(EXACT_W >> l) * (EXACT_H >> l) + 128;
    uint8_t *in = rpc->mem_alloc(LSFG_NPU_RPCMEM_HEAP_SYSTEM, LSFG_NPU_RPCMEM_DEFAULT_FLAGS, (int)(frame * EXACT_FRAMES)),
            *out = rpc->mem_alloc(LSFG_NPU_RPCMEM_HEAP_SYSTEM, LSFG_NPU_RPCMEM_DEFAULT_FLAGS, (int)(3 * (no + 128)));
    if (!in || !out) { printf("  not tested: no shared memory\n"); lsfg_npu_engine_close(e); return TEST_SKIPPED; }
    const uint8_t *mips[EXACT_FRAMES][7];
    uint8_t *outs[3], *p = in;
    for (int i = 0; i < 3; i++) outs[i] = out + (size_t)i * ((no + 127) & ~(size_t)127);
    for (uint32_t n = 0; n < EXACT_FRAMES; n++)
        for (uint32_t l = 0; l < 7; l++) {
            const uint32_t pw = EXACT_W >> l, ph = EXACT_H >> l;
            picture(p, pw, ph, l, n);
            mips[n][l] = p;
            p += ((size_t)pw * ph + 127) & ~(size_t)127;
        }

    // (the engine's corners: MAX, TURBO, NOM: a marginal chip may fail at one speed only)
    static const struct { int corner; const char *name; } SPEED[] = {{0, "highest"}, {1, "high"}, {3, "normal"}};
    enum { ROUNDS = 40 };
    int bad = 0;
    for (unsigned s = 0; s < sizeof SPEED / sizeof *SPEED; s++) {
        int wrong[EXACT_SUMS][3] = {{0}}, total = 0, same = 1;
        uint32_t first[EXACT_SUMS][3] = {{0}};
        const char *speed = lsfg_npu_engine_set_power(e, SPEED[s].corner, 0) ? "default (another could not be set)" : SPEED[s].name;
        for (int r = 0; r < ROUNDS; r++)
            for (int n = 0; n < EXACT_FRAMES; n++) {
                int64_t st[TFF_ST_N] = {0};
                memset(out, 0xa5, 3 * (no + 128));
                rc = lsfg_npu_engine_frame(e, mips[n], outs, NULL, NULL, n ? 0 : TFR_RESET, st);
                if (rc) { printf("  FAILED: the NPU stopped answering at the %s speed (error %d)\n", speed, rc); lsfg_npu_engine_close(e); return bad || total ? TEST_FAULT : TEST_INCOMPLETE; }
                if (!n) continue;
                for (int i = 0; i < 3; i++) {
                    const uint32_t c = (uint32_t)crc32(0, outs[i], (uInt)no);
                    if (c == EXACT[n - 1][i]) continue;
                    if (!wrong[n - 1][i]++) first[n - 1][i] = c;
                    else if (c != first[n - 1][i]) same = 0;
                    total++;
                }
            }
        if (!total) { printf("  at the %s speed: exact, all %d answers (%.0f million values)\n", speed, ROUNDS * EXACT_SUMS, ROUNDS * EXACT_SUMS * 3.0 * (double)(no / 2) / 1e6); continue; }
        bad = 1;
        printf("  at the %s speed: %d of %d pictures WRONG%s\n", speed, total, ROUNDS * EXACT_SUMS * 3, same ? ", in the same way every time" : "");
        for (int n = 0; n < EXACT_SUMS; n++) for (int i = 0; i < 3; i++) if (wrong[n][i]) printf("      frame %d, picture %d: %d of %d times\n", n + 1, i + 1, wrong[n][i], ROUNDS);
    }
    lsfg_npu_engine_close(e);
    rpc->mem_free(in); rpc->mem_free(out);
    return bad ? TEST_FAULT : TEST_OK;
}
