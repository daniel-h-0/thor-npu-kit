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
        java.util.List<String> empty = java.util.Collections.emptyList();
        java.util.List<String> one = java.util.Collections.singletonList("thor-npu-check.sh");
        java.util.List<String> two = java.util.Arrays.asList("thor-npu-on.sh", "thor-npu-test.sh");
        java.util.List<String> all3 = java.util.Arrays.asList("thor-npu-check.sh", "thor-npu-on.sh", "thor-npu-test.sh");
        String[][] cases = {
            {SavedName.saveSummary(3, empty, empty, null), "Saved: 3 scripts in Download."},
            {SavedName.saveSummary(0, all3, empty, null), "Already up to date: all 3 scripts in Download match this version."},
            {SavedName.saveSummary(1, two, empty, null), "Saved: 1 script in Download; 2 already up to date."},
            {SavedName.saveSummary(0, one, two, null),
                "Saved: 0 scripts in Download; 1 already up to date. Not saved: thor-npu-on.sh, thor-npu-test.sh. Another file in Download, "
                + "not this app's, has those names, and the settings menu finds a script only under its own name. Delete that file in Files, "
                + "then save again."},
            {SavedName.saveSummary(2, empty, one, "disk full"),
                "Not all saved (disk full). Not saved: thor-npu-check.sh. Another file in Download, not this app's, has that name, and the "
                + "settings menu finds a script only under its own name. Delete that file in Files, then save again."},
        };
        for (String[] c : cases) {
            if (!c[0].equals(c[1])) {
                failed++;
                System.out.println("FAILED summary:\n  got:  " + c[0] + "\n  want: " + c[1]);
            }
        }
        if (failed > 0) {
            System.exit(1);
        }
        System.out.println("the saved-name tests pass");
    }
}
