// SPDX-License-Identifier: GPL-3.0-or-later
// For tests/test_demo.py: demo/net.c's kept networks on a PC.
//   net_kept files <folder>          the kept file alone (no QNN): written, then read back whole, missing, truncated, damaged, not a kept
//                                    network, of another format, build, network, size or encoding. One line a case; exit 0 if all as due.
//   net_kept load <runtime folder> <network file> <h> <w> <kept folder or -> [encoding]
//                                    the network through net_graph_load on the runtime in the folder (tests/fake_qnn.c on a PC), one run on
//                                    a ramp: "kept <word> saved <0|1> set <name> answer <hash> ready", then the note
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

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

static int bad;
static void expect(const char *what, int got, int due, const char *note)
{
    printf("%-34s %-14s %s\n", what, net_kept_word(got), note);
    if (got != due) { printf("  FAILED: %s due\n", net_kept_word(due)); bad = 1; }
}
static long file_size(const char *p) { struct stat st; return stat(p, &st) ? -1 : (long)st.st_size; }
static void poke(const char *p, long at, int value)   // one byte changed in place
{
    const int fd = open(p, O_WRONLY);
    unsigned char b = (unsigned char)value;
    if (fd < 0 || pwrite(fd, &b, 1, at) != 1) { printf("  cannot change %s\n", p); bad = 1; }
    if (fd >= 0) close(fd);
}

static int files(const char *folder)
{
    char path[512], note[1024];
    snprintf(path, sizeof path, "%s/k.qnnctx", folder);
    const char *build = "v2.52.0.261104";
    unsigned char payload[5000];
    for (size_t i = 0; i < sizeof payload; i++) payload[i] = (unsigned char)(i * 7 + 3);
    void *got = NULL;
    size_t size = 0;
#define READ(...) net_kept_read(path, __VA_ARGS__, &got, &size, note, sizeof note)
#define DROP() do { free(got); got = NULL; } while (0)
    unlink(path);
    expect("missing", READ(build, 42, 540, 960, 0), NET_KEPT_MISSING, note);
    if (net_kept_write(path, build, 42, 540, 960, 0, payload, sizeof payload, note, sizeof note)) { printf("write failed: %s\n", note); return 1; }
    char part[600];
    snprintf(part, sizeof part, "%s.%ld.part", path, (long)getpid());   // (written aside under this process's own name, then renamed)
    if (access(part, F_OK) == 0) { printf("the .part file stayed\n"); bad = 1; }
    struct stat st;
    if (stat(path, &st) || (st.st_mode & 0777) != 0600) { printf("not mode 0600\n"); bad = 1; }
    expect("whole", READ(build, 42, 540, 960, 0), NET_KEPT_LOADED, note);
    if (!got || size != sizeof payload || memcmp(got, payload, size)) { printf("  the payload differs\n"); bad = 1; }
    DROP();
    expect("another QNN build", READ("v2.53.0.0", 42, 540, 960, 0), NET_KEPT_OTHER_QAIRT, note);
    expect("other numbers", READ(build, 43, 540, 960, 0), NET_KEPT_OTHER_NETWORK, note);
    expect("another size", READ(build, 42, 720, 1280, 0), NET_KEPT_OTHER_NETWORK, note);
    expect("another encoding", READ(build, 42, 540, 960, 1), NET_KEPT_OTHER_NETWORK, note);
    const long whole = file_size(path);
    poke(path, whole - 100, payload[sizeof payload - 100] ^ 1);
    expect("damaged payload", READ(build, 42, 540, 960, 0), NET_KEPT_UNREADABLE, note);
    net_kept_write(path, build, 42, 540, 960, 0, payload, sizeof payload, note, sizeof note);
    if (truncate(path, whole - 1)) bad = 1;
    expect("truncated payload", READ(build, 42, 540, 960, 0), NET_KEPT_UNREADABLE, note);
    if (truncate(path, 100)) bad = 1;
    expect("truncated header", READ(build, 42, 540, 960, 0), NET_KEPT_UNREADABLE, note);
    if (truncate(path, 0)) bad = 1;
    expect("empty", READ(build, 42, 540, 960, 0), NET_KEPT_UNREADABLE, note);
    net_kept_write(path, build, 42, 540, 960, 0, payload, sizeof payload, note, sizeof note);
    { const int fd = open(path, O_WRONLY | O_APPEND); if (fd < 0 || write(fd, "x", 1) != 1) bad = 1; if (fd >= 0) close(fd); }
    expect("longer than its header says", READ(build, 42, 540, 960, 0), NET_KEPT_UNREADABLE, note);
    net_kept_write(path, build, 42, 540, 960, 0, payload, sizeof payload, note, sizeof note);
    poke(path, 0, 'X');
    expect("not a kept network", READ(build, 42, 540, 960, 0), NET_KEPT_UNREADABLE, note);
    net_kept_write(path, build, 42, 540, 960, 0, payload, sizeof payload, note, sizeof note);
    poke(path, 8, 9);
    expect("another format", READ(build, 42, 540, 960, 0), NET_KEPT_UNREADABLE, note);
    unlink(path);
    if (symlink("/etc/hostname", path) == 0) expect("a link, not a file", READ(build, 42, 540, 960, 0), NET_KEPT_UNREADABLE, note);
    unlink(path);
    if (mkdir(path, 0700) == 0) {
        expect("a folder, not a file", READ(build, 42, 540, 960, 0), NET_KEPT_UNREADABLE, note);
        if (!net_kept_write(path, build, 42, 540, 960, 0, payload, sizeof payload, note, sizeof note)) { printf("written over a folder\n"); bad = 1; }
        rmdir(path);
    }
    DROP();
    printf(bad ? "FAILED\n" : "ok\n");
    return bad;
}

static int load(const char *rt_dir, const char *file, int h, int w, const char *folder, int encoding)
{
    char why[512];
    net_def d;
    char *text = demo_read_text(file, NET_FILE_MAX);
    if (!text || !net_parse(text, &d, why, sizeof why)) { printf("parse: %s\n", text ? why : "no file"); free(text); return 1; }
    free(text);
    net_runtime rt;
    int rc = net_runtime_open(&rt, rt_dir, why, sizeof why);
    if (rc) { printf("open: %d %s\n", rc, why); return 1; }
    net_encoding = encoding;
    net_graph g;
    rc = net_graph_load(&g, &rt, &d, h, w, strcmp(folder, "-") ? folder : NULL, why, sizeof why);
    if (rc) { printf("load: %d %s (%s)\n", rc, why, g.kept_note); net_runtime_close(&rt); net_free(&d); return 1; }
    if (net_runtime_own(&rt, why, sizeof why)) { printf("own: %s\n", why); return 1; }
    const size_t m = (size_t)h * w * 4;
    uint8_t *in8 = malloc(m), *answer = malloc(m), *outs[NET_NODES] = {0};
    for (size_t i = 0; i < m; i++) in8[i] = (uint8_t)(i * 13 + 1);
    outs[d.out] = answer;
    rc = net_graph_run(&g, &d, in8, outs);
    uint64_t k = 1469598103934665603ull;
    for (size_t i = 0; i < m; i++) { k ^= answer[i]; k *= 1099511628211ull; }
    int right = !rc;
    for (size_t i = 0; right && i < m; i++) right = answer[i] == (in8[i] ^ 0x5a);
    printf("kept %s saved %d set %s answer %016llx %s\n", net_kept_word(g.kept), g.kept_saved, d.set_name[g.set][0] ? d.set_name[g.set] : "-",
           (unsigned long long)k, right ? "ready" : "WRONG");
    printf("%s\n", g.kept_note);
    net_graph_free(&g);
    net_runtime_close(&rt);
    net_free(&d);
    free(in8); free(answer);
    return right ? 0 : 1;
}

int main(int n, char **a)
{
    if (n == 3 && !strcmp(a[1], "files")) return files(a[2]);
    if (n >= 7 && !strcmp(a[1], "load")) return load(a[2], a[3], atoi(a[4]), atoi(a[5]), a[6], n > 7 ? atoi(a[7]) : 0);
    fprintf(stderr, "net_kept files <folder> | load <runtime folder> <network file> <h> <w> <kept folder or -> [encoding]\n");
    return 2;
}
