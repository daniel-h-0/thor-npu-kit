// SPDX-License-Identifier: GPL-3.0-or-later
// For tests/test_dspinfo_native.py: stand-ins for a vendor's libcdsprpc.so on a PC, so that app/native/dspinfo.c (This device's capability
// query) is tried without a device. Built three ways:
//   -DFAKE_THOR    answers as the Thor's cDSP did from an app (2026-12-03): indexes 0 to 10, AEE_EBADPARM (14) from 11 up; only for the
//                  compute DSP (domain 3) and request 2 with a 12-byte argument, anything else refused with 39
//   -DFAKE_REFUSE  refuses every question (a DSP that is not there, or a library that will not answer apps)
//   -DFAKE_NOSYM   no remote_handle_control at all
#include <stdint.h>

#if defined(FAKE_THOR) || defined(FAKE_REFUSE)
struct remote_dsp_capability { uint32_t domain, attribute_ID, capability; };

int remote_handle_control(uint32_t req, void *data, uint32_t len) {
#ifdef FAKE_REFUSE
    (void)req; (void)data; (void)len;
    return (int)0x80000406;
#else
    static const uint32_t thor[11] = {0, 1, 0, 4, 0x800000, 1, 0x1008c73, 0, 0, 1, 1};
    struct remote_dsp_capability *c = data;
    if (req != 2 || len != sizeof *c || c->domain != 3) return 39;
    if (c->attribute_ID > 10) return 14;
    c->capability = thor[c->attribute_ID];
    return 0;
#endif
}
#else
int remote_handle_open(const char *name, void **h) { (void)name; (void)h; return 0; }
#endif
