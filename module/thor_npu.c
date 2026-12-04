// SPDX-License-Identifier: GPL-2.0
/*
 * thor_npu: switches the AYN Thor's compute DSP (the NPU's host) on in the running kernel.
 *
 * The Thor's chip is sold as having a partly good NPU, and Qualcomm's bootloader writes status = "no" into the device tree's
 * cDSP entry at every boot. The kernel then never creates the device, although its driver, firmware and memory are all there.
 * This module changes that one word in the running kernel's copy of the tree and asks the kernel to create the device. It does
 * not start the DSP: that is a separate step (scripts/thor-npu.sh), with its own guards.
 *
 * Nothing is written to storage. A restart is the way back, always.
 *
 * It refuses, and is not kept, unless it finds exactly the entry it was made for, switched off. With -DCHECK_ONLY it only says
 * what it finds and is never kept.
 *
 * Built without the kernel's source tree (build.ps1): everything it needs from it is below. The layout of struct module and the
 * checksums of the kernel functions are those of Android 13's frozen 5.15 module interface (android13-8); the kernel itself checks
 * both when the module is loaded, and refuses a module that does not match.
 */
typedef unsigned long u64;

struct device_node;
struct platform_device;
struct device;
struct property {                /* (the kernel's has more behind these; only these are used) */
    char *name;
    int length;
    void *value;
    struct property *next;
};

extern int _printk(const char *fmt, ...);
extern struct device_node *of_find_node_opts_by_path(const char *path, const char **opts);
extern struct property *of_find_property(const struct device_node *np, const char *name, int *lenp);
extern struct platform_device *of_platform_device_create(struct device_node *np, const char *bus_id, struct device *parent);

#define INFO "\0016thor_npu: "
#define ERR  "\0013thor_npu: "
enum { ENOENT_ = 2, EEXIST_ = 17, ENODEV_ = 19, EINVAL_ = 22, ECANCELED_ = 125 };

static const char NODE[] = "/soc/remoteproc-cdsp@32300000";
static const char COMPATIBLE[] = "qcom,kalama-cdsp-pas";
#ifndef CHECK_ONLY
static char on[] = "ok";         /* the new value; it stays in use, so the module is never unloaded (it has no exit function) */
#endif

static int same(const struct property *p, const char *want, int size)
{
    const char *have = p ? p->value : 0;
    if (!have || p->length != size)
        return 0;
    for (int i = 0; i < size; i++)
        if (have[i] != want[i])
            return 0;
    return 1;
}

__attribute__((section(".init.text"), used, visibility("default"))) int init_module(void)
{
    struct device_node *np = of_find_node_opts_by_path(NODE, 0);
    if (!np) {
        _printk(ERR "this device has no %s: nothing done\n", NODE);
        return -ENOENT_;
    }
    if (!same(of_find_property(np, "compatible", 0), COMPATIBLE, sizeof(COMPATIBLE))) {
        _printk(ERR "%s is not a %s: nothing done\n", NODE, COMPATIBLE);
        return -EINVAL_;
    }
    struct property *status = of_find_property(np, "status", 0);
    if (!status || same(status, "ok", 3) || same(status, "okay", 5)) {
        _printk(INFO "the NPU is not switched off on this device: nothing to do\n");
        return -EEXIST_;
    }
    if (!same(status, "no", 3)) {
        _printk(ERR "its status is neither \"ok\" nor \"no\": nothing done\n");
        return -EINVAL_;
    }
#ifdef CHECK_ONLY
    _printk(INFO "check: the NPU is there and switched off (status = \"no\"); this module could switch it on. Nothing done\n");
    return -ECANCELED_;
#else
    void *off = status->value;
    status->value = on;          /* (three bytes, as the old value) */
    if (!of_platform_device_create(np, 0, 0)) {
        status->value = off;
        _printk(ERR "the kernel did not create the device: put back as it was\n");
        return -ENODEV_;
    }
    _printk(INFO "the NPU's host DSP is switched on until the next restart; it is not started yet\n");
    return 0;
#endif
}

/* The kernel is built with control-flow checks (CONFIG_CFI_CLANG) and asks a module itself whether an indirect call into it is allowed. The only such call is
 * the one to init_module above, from the kernel's own loader */
__attribute__((section(".text.__cfi_check"), aligned(4096), used, visibility("default"))) void __cfi_check(u64 id, void *ptr, void *diag)
{
    (void)id; (void)ptr; (void)diag;
}

/* ---- What the kernel's module loader reads */
#ifdef CHECK_ONLY
#define NAME "thor_npu_check"
#else
#define NAME "thor_npu"
#endif
#define INFO_(n, s) __attribute__((section(".modinfo"), used, aligned(1))) static const char modinfo_##n[] = s
INFO_(license, "license=GPL v2");
INFO_(description, "description=Switches the AYN Thor's NPU on until the next restart");
INFO_(name, "name=" NAME);
INFO_(depends, "depends=");
INFO_(vermagic, "vermagic=5.15.0-android13-8 SMP preempt mod_unload modversions aarch64");   /* (the version itself is not compared: the checksums are) */

/* struct module of this interface: 960 bytes, the name at 24, the address of the init function at 376 */
__asm__(".section .gnu.linkonce.this_module,\"aw\",@progbits\n"
        ".balign 64\n"
        ".globl __this_module\n.type __this_module,%object\n.size __this_module,960\n"
        "__this_module:\n"
        ".zero 24\n"
        ".asciz \"" NAME "\"\n"
        ".zero 376 - (. - __this_module)\n"
        ".quad init_module\n"
        ".zero 960 - (. - __this_module)\n"
        ".previous\n");

struct modversion_info { u64 crc; char name[56]; };
#define VERSION(n, c) __attribute__((section("__versions"), used, aligned(8))) static const struct modversion_info ver_##n = { c, #n }
VERSION(module_layout, 0x0222dd63);
VERSION(_printk, 0x92997ed8);
VERSION(of_find_node_opts_by_path, 0x160c9308);
VERSION(of_find_property, 0xba82ac8f);
#ifndef CHECK_ONLY
VERSION(of_platform_device_create, 0x9b0800fe);
#endif

/* room for the loader's own jumps (it refuses a module without these sections) */
__asm__(".section .plt,\"ax\",@progbits\n.byte 0\n.previous\n"
        ".section .init.plt,\"ax\",@progbits\n.byte 0\n.previous\n"
        ".section .text.ftrace_trampoline,\"ax\",@progbits\n.byte 0\n.previous\n");
