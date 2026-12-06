// SPDX-License-Identifier: GPL-3.0-or-later
// thor-npu-demo upscale-check <folder> <network file> [runs] [encoding]   the upscaler's check, as root (check.c)
// thor-npu-demo upscale-probe <folder> <network file>          which encodings the system's QNN takes (check.c)
// thor-npu-demo serve <app uid> <app folder>                  the app's live demos, as root (serve.c, proto.h; started by app/assets/demo.sh)
// thor-npu-demo serve-check <unused uid> [network id ...]     the helper from end to end, without the app (selfcheck.c)
#define _GNU_SOURCE
#include <errno.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>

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

int demo_soc_view(const char *folder)
{
    static const char *ID = "/sys/devices/soc0/soc_id";
    char id[16] = "", file[512];
    FILE *f = fopen(ID, "r");
    if (f) { if (!fgets(id, sizeof id, f)) id[0] = 0; fclose(f); }
    if (atoi(id) != 603 && atoi(id) != 604) return 0;
    snprintf(file, sizeof file, "%s/soc_id", folder);
    if (!(f = fopen(file, "w"))) return -1;
    fputs("519\n", f);
    fclose(f);
    if (unshare(CLONE_NEWNS) || mount("none", "/", NULL, MS_REC | MS_PRIVATE, NULL)) return -1;   // (private first: nothing reaches the others' view)
    return mount(file, ID, NULL, MS_BIND, NULL);
}

int main(int n, char **a)
{
    setvbuf(stdout, NULL, _IOLBF, 0);
    if (n >= 4 && !strcmp(a[1], "upscale-check")) return upscale_check(a[2], a[3], n > 4 ? atoi(a[4]) : 30, n > 5 ? atoi(a[5]) : 0);
    if (n == 4 && !strcmp(a[1], "upscale-probe")) return upscale_probe(a[2], a[3]);
    if (n == 4 && !strcmp(a[1], "serve")) return demo_serve(a[2], a[3]);
    if (n >= 3 && !strcmp(a[1], "serve-check")) return serve_check(a[2], n - 3, a + 3);
    fprintf(stderr, "thor-npu-demo upscale-check <folder> <network file> [runs] [encoding]\nthor-npu-demo upscale-probe <folder> <network file>\nthor-npu-demo serve <app uid> <app folder>\n");
    return 2;
}
