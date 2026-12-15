package thornpu.app;

import java.util.HashMap;
import java.util.Map;

public class BootPolicyTest {
    private static final String PREVIOUS = "aaaabbbb", CURRENT = "1234abcd";

    static class Fake implements BootPolicy.Steps {
        Map<String, String> state = new HashMap<>();
        int checks, starts;
        boolean eligible = true, started = true, verified = true;
        String afterCheck;
        long now = 120_000;

        Fake() {
            state.put("boot", CURRENT);
            state.put("module", "absent");
            state.put("boot_reason", "reboot,userrequested");
            state.put("selinux", "Permissive");
        }
        public long elapsed() { return now; }
        public Map<String, String> status() { return state; }
        public boolean check(String boot) {
            checks++;
            if (afterCheck != null) state.put(afterCheck, "1");
            return eligible;
        }
        public boolean start(String boot) {
            starts++;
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

    public static void main(String[] args) throws Exception {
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
