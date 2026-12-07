// SPDX-License-Identifier: GPL-3.0-or-later
// thor-npu-demo upscale-check <runtime folder> <network file> [runs] [encoding] [answer file]   the upscaler's check, as root (check.c)
// thor-npu-demo serve <app uid> <app folder>                  the app's live demos, as root (serve.c, proto.h; started by app/assets/demo.sh)
// thor-npu-demo serve-check <unused uid> [network id ...]     the helper from end to end, without the app (selfcheck.c)
#define _GNU_SOURCE
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "demo.h"

char *demo_read_text(const char *path, size_t limit)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    char *s = malloc(limit + 1);
    size_t n = s ? fread(s, 1, limit + 1, f) : 0;
    fclose(f);
    if (!s || n > limit) { free(s); errno = EFBIG; return NULL; }
    s[n] = 0;
    return s;
}

int main(int n, char **a)
{
    setvbuf(stdout, NULL, _IOLBF, 0);
    if (n >= 4 && !strcmp(a[1], "upscale-check"))
        return upscale_check(a[2], a[3], n > 4 ? atoi(a[4]) : 30, n > 5 ? atoi(a[5]) : 0, n > 6 ? a[6] : NULL);
    if (n == 4 && !strcmp(a[1], "serve")) return demo_serve(a[2], a[3]);
    if (n >= 3 && !strcmp(a[1], "serve-check")) return serve_check(a[2], n - 3, a + 3);
    fprintf(stderr, "thor-npu-demo upscale-check <runtime folder> <network file> [runs] [encoding] [answer file]\n"
                    "thor-npu-demo serve <app uid> <app folder>\nthor-npu-demo serve-check <unused uid> [network id ...]\n");
    return 2;
}
