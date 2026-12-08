// SPDX-License-Identifier: GPL-3.0-or-later
// For tests/test_demo.py: demo/net.c's reference on a PC.
//   net_ref <network file> <h> <w> <in8 file, h x w x 4> <answer file> [plain]     prints the network's id, operations and set for h
//   net_ref <network file> parsed      what the parser made of the file: id, operations, answer, the sets (name:rows), and each set's
//                                      numbers as net_kept_hash hashes them (every operation, encoding, weight, bias and slope)
// plain: every PReLU on its rounded 8-bit input (an ordinary 8-bit network); else a PReLU right after a convolution on that convolution's real
// result, as the NPU computes it (net_ref_all).
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "demo.h"
#include "net.h"

char *demo_read_text(const char *path, size_t limit)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    char *s = malloc(limit + 1);
    size_t n = fread(s, 1, limit + 1, f);
    fclose(f);
    if (n > limit) { free(s); return NULL; }
    s[n] = 0;
    return s;
}

int main(int n, char **a)
{
    if (n != 3 && n < 6) return 2;
    char why[256];
    net_def d;
    char *text = demo_read_text(a[1], NET_FILE_MAX);
    if (!text || !net_parse(text, &d, why, sizeof why)) { fprintf(stderr, "%s\n", text ? why : "no file"); return 1; }
    free(text);
    if (n == 3) {
        if (strcmp(a[2], "parsed")) return 2;
        printf("%s %d %s", d.id, d.n, d.node[d.out].name);
        for (int s = 0; s < d.sets; s++) printf(" %s:%d", d.set_name[s][0] ? d.set_name[s] : "-", d.set_rows[s]);
        for (int s = 0; s < d.sets; s++)
            for (int e = 0; e < 2; e++) printf(" %016llx", (unsigned long long)net_kept_hash(&d, d.set_rows[s] ? d.set_rows[s] : 1, 8, e));
        printf("\n");
        net_free(&d);
        return 0;
    }
    const int h = atoi(a[2]), w = atoi(a[3]);
    const size_t m = (size_t)h * w;
    uint8_t *in8 = malloc(m * 4), *answer = malloc(m * 4);
    FILE *f = fopen(a[4], "rb");
    if (!f || fread(in8, 1, m * 4, f) != m * 4) return 1;
    fclose(f);
    if (n > 6 && !strcmp(a[6], "plain")) {
        uint8_t *res[NET_NODES] = {0};
        for (int i = 0; i < d.n; i++) {
            const net_node *x = &d.node[i];
            const uint8_t *in[2] = {x->src < 0 ? in8 : res[x->src], x->src2 >= 0 ? res[x->src2] : in8};
            res[i] = malloc(m * x->ch);
            net_ref(&d, i, in, NULL, h, w, res[i], NULL);
        }
        memcpy(answer, res[d.out], m * 4);
    } else net_ref_all(&d, in8, h, w, answer);
    f = fopen(a[5], "wb");
    if (!f || fwrite(answer, 1, m * 4, f) != m * 4) return 1;
    fclose(f);
    printf("%s %d %s\n", d.id, d.n, d.set_name[net_set_for(&d, h)][0] ? d.set_name[net_set_for(&d, h)] : "-");
    net_free(&d);
    return 0;
}
