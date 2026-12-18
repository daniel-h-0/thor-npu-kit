package thornpu.app;

import java.util.Map;

/** Stock, runtime activation only. Keep the existing manual path for unusual boots and other owners of the DSP. */
final class BootPolicy {
    static final long NORMAL = 120_000L;
    static final long EARLY_START = 75_000L;
    static final long LATEST = 600_000L;
    static final String VERIFIED = "Last automatic start verified.";

    private BootPolicy() {}

    // A stopped package can miss BOOT_COMPLETED entirely. Its last success then belongs to an older boot.
    static String startupNote(String saved, String previous, String current, boolean enabled) {
        if (!enabled || (!saved.isEmpty() && !VERIFIED.equals(saved)) || current == null
                || !current.matches("[0-9a-f]{8}") || current.equals(previous))
            return saved;
        return "No automatic start confirmed this boot. Check AYN’s App whitelist and leave the Kit closed during startup.";
    }

    /**
     * Under the Startup switch while it is off and locked: what unlocks it. The lasting reason comes first. What is at work now (busy: a
     * step, a live demo or a question to the NPU, or null) is named only once this boot's start is confirmed: until then its end unlocks nothing.
     */
    static String lockedHint(boolean stateRead, boolean root, boolean systemUser, boolean confirmed, String busy) {
        if (!stateRead) return "Reading device state...";
        if (!root) return "Needs the root service.";
        if (!systemUser) return "For the device's main user only.";
        return confirmed && busy != null ? busy : "First complete Check and Switch on in this app on a stock boot.";
    }

    // The job can look for the vendor writer's exit before it is allowed to start the DSP.
    static long checkFrom(String model, String firmware) {
        return "AYN Thor".equals(model) && "Thor_V1.0.0.377_20260206_165408_user".equals(firmware)
                ? 70_000L : NORMAL;
    }

    static boolean confirmed(Map<String, String> s, String started, int exit) {
        return exit == 0 && started != null && started.matches("[0-9a-f]{8}") && started.equals(s.get("boot"))
                && started.equals(s.get("last_switch_on")) && "running".equals(s.get("npu_processor"))
                && "loaded".equals(s.get("module")) && "Permissive".equals(s.get("selinux"));
    }

    static String blocked(Map<String, String> s, String previousBoot, long elapsed) {
        String boot = s.get("boot");
        if (boot == null || !boot.matches("[0-9a-f]{8}") || previousBoot == null || !previousBoot.matches("[0-9a-f]{8}")
                || previousBoot.equals(boot)) return "No new boot confirmed.";
        if (elapsed < checkFrom(s.get("model"), s.get("firmware")) || elapsed > LATEST)
            return "Outside the startup window.";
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
        boolean waitUntil(long deadline) throws Exception;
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
        // Wait here, where cancellation still works, never in a detached early Switch on.
        while (true) {
            s = steps.status();
            long now = steps.elapsed();
            reason = blocked(s, previousBoot, now);
            if (reason != null) return reason;
            if (!boot.equals(s.get("boot"))) return "Boot changed during startup.";
            long deadline = "1".equals(s.get("writer_finished")) ? EARLY_START : NORMAL;
            if (now >= deadline) break;
            if (!steps.waitUntil(deadline) || steps.elapsed() < deadline) return "Startup wait was interrupted.";
        }
        if (!steps.start(boot)) return "Switch on did not complete.";
        return confirmed(steps.status(), boot, 0) ? null : "The new start could not be verified.";
    }
}
