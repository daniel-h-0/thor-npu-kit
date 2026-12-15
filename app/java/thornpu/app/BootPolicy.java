package thornpu.app;

import java.util.Map;

/** Stock, runtime activation only. Keep the existing manual path for unusual boots and other owners of the DSP. */
final class BootPolicy {
    static final long EARLIEST = 120_000L;
    static final long LATEST = 600_000L;

    private BootPolicy() {}

    static boolean confirmed(Map<String, String> s, String started, int exit) {
        return exit == 0 && started != null && started.matches("[0-9a-f]{8}") && started.equals(s.get("boot"))
                && started.equals(s.get("last_switch_on")) && "running".equals(s.get("npu_processor"))
                && "loaded".equals(s.get("module")) && "Permissive".equals(s.get("selinux"));
    }

    static String blocked(Map<String, String> s, String previousBoot, long elapsed) {
        String boot = s.get("boot");
        if (boot == null || !boot.matches("[0-9a-f]{8}") || previousBoot == null || !previousBoot.matches("[0-9a-f]{8}")
                || previousBoot.equals(boot)) return "No new boot confirmed.";
        if (elapsed < EARLIEST || elapsed > LATEST) return "Outside the startup window.";
        String reason = s.get("boot_reason");
        if (!"reboot,userrequested".equals(reason) && !"reboot,shell".equals(reason)
                && !"shutdown,userrequested".equals(reason)) return "The restart reason was unexpected or unknown.";
        if (!"Permissive".equals(s.get("selinux"))) return "The system policy changed.";
        if (!"absent".equals(s.get("module")) || s.containsKey("npu_processor")
                || s.containsKey("busy_on") || s.containsKey("busy_test") || s.containsKey("busy_demo"))
            return "The processor is already managed or busy.";
        return null;
    }

    interface Steps {
        Map<String, String> status() throws Exception;
        long elapsed();
        boolean check(String boot) throws Exception;
        boolean start(String boot) throws Exception;
    }

    /** A null result means the new start was verified. Never retry a refused start. */
    static String run(Steps steps, String previousBoot) throws Exception {
        Map<String, String> s = steps.status();
        String reason = blocked(s, previousBoot, steps.elapsed());
        if (reason != null) return reason;
        String boot = s.get("boot");
        if (!steps.check(boot)) return "Check did not confirm a compatible stock boot.";
        s = steps.status();
        reason = blocked(s, previousBoot, steps.elapsed());
        if (reason != null) return reason;
        if (!boot.equals(s.get("boot")) || !steps.start(boot)) return "Switch on did not complete.";
        return confirmed(steps.status(), boot, 0) ? null : "The new start could not be verified.";
    }
}
