package thornpu.app;

/** Which names Save to Download takes for its own earlier copies of a script (SavedName). java thornpu.app.SavedNameTest */
public final class SavedNameTest {
    public static void main(String[] a) {
        int failed = 0;
        String s = "thor-npu-check.sh";
        String[] copies = {"thor-npu-check.sh", "thor-npu-check.sh (1)", "thor-npu-check.sh (12)", "thor-npu-check (1).sh", "thor-npu-check (2).sh"};
        String[] not = {"thor-npu-on.sh", "thor-npu-on.sh (1)", "thor-npu-check.sh.bak", "thor-npu-check.sh(1)", "thor-npu-check.sh (x)",
                        "thor-npu-check.sh (1) (2)", "old-thor-npu-check.sh", "thor-npu-check.txt", "thor-npu-check (1).txt", "thor-npu-check.sh ()",
                        "thor-npu-check.sh (12345)", "THOR-NPU-CHECK.SH", "", null};
        for (String n : copies) {
            if (!SavedName.copyOf(s, n)) {
                failed++;
                System.out.println("FAILED: not taken for a copy: " + n);
            }
        }
        for (String n : not) {
            if (SavedName.copyOf(s, n)) {
                failed++;
                System.out.println("FAILED: taken for a copy: " + n);
            }
        }
        if (SavedName.copyOf(null, s)) {
            failed++;
            System.out.println("FAILED: a copy of no script");
        }
        if (SavedName.copyOf("thor-npu-test.sh", "thor-npu-test (1).sh") && SavedName.copyOf("thor-npu-on.sh", "thor-npu-on.sh (3)")) {
            System.out.println("ok: the other two scripts");
        } else {
            failed++;
            System.out.println("FAILED: the other two scripts");
        }
        if (failed > 0) {
            System.exit(1);
        }
        System.out.println("the saved-name tests pass");
    }
}
