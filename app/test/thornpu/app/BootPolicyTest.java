package thornpu.app;

import java.util.HashMap;
import java.util.Map;

public class BootPolicyTest {
    private static final String PREVIOUS = "aaaabbbb", CURRENT = "1234abcd";

    static class Fake implements BootPolicy.Steps {
        Map<String, String> state = new HashMap<>();
        int checks, starts;
        boolean eligible = true, started = true, verified = true;
        String afterCheck, afterWait;
        boolean cancelled, lostEvidence;
        long now = 120_000;
        long startedAt = -1;

        Fake() {
            state.put("boot", CURRENT);
            state.put("module", "absent");
            state.put("boot_reason", "reboot,userrequested");
            state.put("selinux", "Permissive");
        }
        public long elapsed() { return now; }
        public boolean waitUntil(long deadline) {
            if (cancelled) return false;
            if (deadline <= now) throw new AssertionError("redundant wait");
            now = deadline;
            if (afterWait != null) state.put(afterWait, "1");
            if (lostEvidence) state.remove("writer_finished");
            return true;
        }
        public Map<String, String> status() { return state; }
        public boolean check(String boot) {
            checks++;
            if (afterCheck != null) state.put(afterCheck, "1");
            return eligible;
        }
        public boolean start(String boot) {
            starts++;
            startedAt = now;
            if (verified) {
                state.put("npu_processor", "running");
                state.put("module", "loaded");
                state.put("last_switch_on", boot);
            }
            return started;
        }
        void expect(boolean success, int checked, int attempted) throws Exception {
            String result = BootPolicy.run(this, PREVIOUS);
            if ((result == null) != success || checked != checks || attempted != starts)
                throw new AssertionError(state + " checks=" + checks + " starts=" + starts + " result=" + result);
        }
    }

    private static Fake thor(long elapsed, boolean evidence) {
        Fake f = new Fake();
        f.now = elapsed;
        f.state.put("model", "AYN Thor");
        f.state.put("firmware", "Thor_V1.0.0.377_20260206_165408_user");
        if (evidence) f.state.put("writer_finished", "1");
        return f;
    }

    private static void expectTime(Fake f, long expected) throws Exception {
        f.expect(true, 1, 1);
        if (f.startedAt != expected) throw new AssertionError("started at " + f.startedAt + ", expected " + expected);
    }

    public static void main(String[] args) throws Exception {
        String success = "Last automatic start verified.";
        if (!BootPolicy.startupNote(success, PREVIOUS, CURRENT, true).contains("whitelist")
                || !success.equals(BootPolicy.startupNote(success, CURRENT, CURRENT, true))
                || !"skipped".equals(BootPolicy.startupNote("skipped", PREVIOUS, CURRENT, true))
                || !BootPolicy.startupNote("", PREVIOUS, CURRENT, true).contains("whitelist")
                || !"failed".equals(BootPolicy.startupNote("failed", null, CURRENT, false))
                || !BootPolicy.startupNote("", CURRENT, CURRENT, true).isEmpty())
            throw new AssertionError("startup note must distinguish this boot from a previous success");
        String first = "First complete Check and Switch on in this app on a stock boot.", demo = "A live demo is running. Stop it first.";
        if (!demo.equals(BootPolicy.lockedHint(true, true, true, true, demo))
                || !first.equals(BootPolicy.lockedHint(true, true, true, false, demo))
                || !first.equals(BootPolicy.lockedHint(true, true, true, false, null))
                || !first.equals(BootPolicy.lockedHint(true, true, true, true, null))
                || !"Reading device state...".equals(BootPolicy.lockedHint(false, false, false, false, demo))
                || !"Needs the root service.".equals(BootPolicy.lockedHint(true, false, false, true, demo))
                || !"For the device's main user only.".equals(BootPolicy.lockedHint(true, true, false, true, demo)))
            throw new AssertionError("a locked Startup switch must name what unlocks it, the lasting reason before a passing one");
        thor(69_999, true).expect(false, 0, 0);
        expectTime(thor(70_000, true), 75_000);
        expectTime(thor(74_999, true), 75_000);
        expectTime(thor(82_000, true), 82_000);
        expectTime(thor(75_000, false), 120_000);
        expectTime(thor(120_000, false), 120_000);
        Fake early = thor(80_000, true);
        early.state.put("writer_finished", "unknown");
        expectTime(early, 120_000);
        early = thor(70_000, true);
        early.lostEvidence = true;
        expectTime(early, 120_000);
        early = thor(75_000, false);
        early.cancelled = true;
        early.expect(false, 1, 0);
        for (String key : new String[]{"busy_demo", "busy_test", "npu_processor", "boot", "boot_reason", "selinux"}) {
            early = thor(75_000, false);
            early.afterWait = key;
            early.expect(false, 1, 0);
        }
        for (String key : new String[]{"firmware", "model"}) {
            early = thor(119_999, true);
            early.state.put(key, "unvalidated");
            early.expect(false, 0, 0);
        }
        early = thor(75_000, true);
        early.started = false;
        early.expect(false, 1, 1);
        for (String reason : new String[]{"reboot,userrequested", "shutdown,userrequested", "reboot,shell"}) {
            Fake f = new Fake();
            f.state.put("boot_reason", reason);
            f.expect(true, 1, 1);
            if (BootPolicy.confirmed(f.state, PREVIOUS, 0) || BootPolicy.confirmed(f.state, CURRENT, 1))
                throw new AssertionError("old or failed run");
        }
        for (String[] change : new String[][]{{"boot", PREVIOUS}, {"boot", "?"}, {"module", "loaded"},
                {"npu_processor", "running"}, {"npu_processor", "offline"}, {"busy_test", "1"}, {"busy_on", "1"},
                {"busy_demo", "1"}, {"boot_reason", "reboot"}, {"boot_reason", "kernel_panic"},
                {"boot_reason", ""}, {"selinux", "Enforcing"}}) {
            Fake f = new Fake();
            f.state.put(change[0], change[1]);
            f.expect(false, 0, 0);
        }
        for (long t : new long[]{119_999, 600_001}) {
            Fake f = new Fake(); f.now = t; f.expect(false, 0, 0);
        }
        Fake f = new Fake(); f.eligible = false; f.expect(false, 1, 0);
        f = new Fake(); f.afterCheck = "busy_demo"; f.expect(false, 1, 0);
        f = new Fake(); f.afterCheck = "boot"; f.expect(false, 1, 0);
        f = new Fake(); f.started = false; f.expect(false, 1, 1);
        f = new Fake(); f.verified = false; f.expect(false, 1, 1);
        System.out.println("BootPolicyTest passed");
    }
}
