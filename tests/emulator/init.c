// SPDX-License-Identifier: GPL-3.0-or-later
/* The only program in the emulator (run.py): loads the modules, says what happened in lines run.py reads, and switches off */
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/syscall.h>
#include <unistd.h>

#define NODE "/proc/device-tree/soc/remoteproc-cdsp@32300000"

static void load(const char *what, const char *file)
{
    int fd = open(file, O_RDONLY | O_CLOEXEC);
    long r = syscall(SYS_finit_module, fd, "", 0);
    printf("RESULT %s %d\n", what, r ? errno : 0);
    close(fd);
}

static void look(const char *when)
{
    char s[32] = "(none)";
    int fd = open(NODE "/status", O_RDONLY);
    if (fd >= 0) { ssize_t n = read(fd, s, sizeof s - 1); s[n > 0 ? n : 0] = 0; close(fd); }
    printf("RESULT status_%s %s\n", when, s);
    int found = 0;
    DIR *d = opendir("/sys/bus/platform/devices");
    for (struct dirent *e; d && (e = readdir(d));)
        if (strstr(e->d_name, "32300000")) { printf("device: %s\n", e->d_name); found++; }
    if (d) closedir(d);
    printf("RESULT devices_%s %d\n", when, found);
}

int main(void)
{
    setvbuf(stdout, NULL, _IONBF, 0);
    mount("proc", "/proc", "proc", 0, NULL);
    mount("sysfs", "/sys", "sysfs", 0, NULL);
    printf("\nSTARTED\n");
    look("before");
    load("check", "/thor_npu_check.ko");
    look("after_check");
    load("on", "/thor_npu.ko");
    look("after_on");
    load("again", "/thor_npu.ko");
    printf("RESULT unload %d\n", syscall(SYS_delete_module, "thor_npu", O_NONBLOCK) ? errno : 0);
    sleep(1);
    printf("FINISHED\n");
    sync();
    reboot(RB_POWER_OFF);
    for (;;) pause();
}
