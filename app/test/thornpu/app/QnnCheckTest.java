package thornpu.app;

import java.util.List;

/**
 * The QNN check's answer read into words (QnnCheck). The lines are made up in demo/check.c's format (tests/test_qnncheck.py checks that the
 * format strings are still check.c's); no in-app run has happened yet.
 * java thornpu.app.QnnCheckTest
 */
public final class QnnCheckTest {
    static int failed;

    static final String RUNTIME = "Qualcomm's QNN: interface 2.29, v2.52.0.261104, from /data/app/~~x==/thornpu.app-y==/lib/arm64; performance vote in place\n";

    static String network(String id, String result) {
        return "network " + id + ": 7 operations, input 960x540x4, answer 960x540x4 (1920x1080 brightness), encoding 0\n"
                + RUNTIME
                + "prepared with every result read back in 812 ms\n"
                + "  c1   conv  16 channels: largest difference 1, 0.21 % one level off, 0 more than one\n"
                + "prepared as the demo runs it in 433 ms\n"
                + "answer written to /data/user/0/thornpu.app/cache/qnncheck/" + id + ".answer\n"
                + "time: QNN's execute 1.90 ms a picture (mean of 29 after the first), longest 2.04; copying in 0.10 and out 0.08; the whole run 2.31\n"
                + "repeats: every answer the same\n"
                + result + "\n";
    }

    static void check(boolean ok, String what) {
        if (!ok) {
            failed++;
            System.out.println("FAILED: " + what);
        }
    }

    static String row(List<String[]> rows, String label) {
        for (String[] r : rows) {
            if (r[0].equals(label)) {
                return r[1];
            }
        }
        return null;
    }

    public static void main(String[] a) {
        String both = "skel folder: /data/user/0/thornpu.app/files/run\n"
                + network("artcnn-c4f16", "RESULT ok: artcnn-c4f16, 1.90 ms, 36.60 dB (bilinear 33.12), largest layer difference 1")
                + network("fsrcnnx-16-0-4-1", "RESULT ok: fsrcnnx-16-0-4-1, 2.47 ms, 36.20 dB (bilinear 33.12), largest layer difference 1")
                + "QNN-CHECK 2 of 2 ok\n";
        QnnCheck c = QnnCheck.parse(both);
        check(c.passed() && c.ok == 2 && c.of == 2, "both: passed");
        check("Both networks ok".equals(c.summary()), "both: summary, got " + c.summary());
        List<String[]> r = c.rows();
        check(r.size() == 3, "both: three rows, got " + r.size());
        check(row(r, "Runtime") != null && row(r, "Runtime").startsWith("interface 2.29, v2.52.0.261104, from /data/app/"), "both: runtime row");
        check(("ok: 1.90 ms a picture (QNN's execute), 36.60 dB (bilinear 33.12), largest layer difference 1; prepared in 433 ms")
                .equals(row(r, "artcnn-c4f16")), "both: ArtCNN row, got " + row(r, "artcnn-c4f16"));
        check(row(r, "fsrcnnx-16-0-4-1") != null && row(r, "fsrcnnx-16-0-4-1").startsWith("ok: 2.47 ms a picture"), "both: FSRCNNX row");

        // one refused at preparing, the other not tested (its file unreadable: no "network" line before it)
        String bad = "skel folder: /x\n"
                + "network artcnn-c4f16: 7 operations, input 960x540x4, answer 960x540x4 (1920x1080 brightness), encoding 0\n"
                + RUNTIME
                + "RESULT refused: preparing the network failed (QNN error 1002)\n"
                + "RESULT not tested: /x/fsrcnnx-16-0-4-1.net: No such file or directory\n"
                + "QNN-CHECK 0 of 2 ok\n";
        QnnCheck b = QnnCheck.parse(bad);
        check(!b.passed() && "0 of 2 ok".equals(b.summary()), "bad: summary, got " + b.summary());
        check("refused: preparing the network failed (QNN error 1002)".equals(row(b.rows(), "artcnn-c4f16")), "bad: refused row");
        check(row(b.rows(), "Network 2") != null && row(b.rows(), "Network 2").startsWith("not tested: "), "bad: unnamed row");

        // cut short (the process ended): no last line
        QnnCheck cut = QnnCheck.parse("skel folder: /x\nnetwork artcnn-c4f16: 7 operations\n");
        check(!cut.passed() && cut.of == -1 && "Not finished".equals(cut.summary()), "cut: not finished");
        check(!QnnCheck.parse(null).passed() && !QnnCheck.parse("QNN-CHECK x of 2 ok").passed(), "empty and garbled");
        check(!QnnCheck.parse("QNN-CHECK 0 of 0 ok").passed(), "no networks is not a pass");

        System.out.println(failed == 0 ? "QnnCheck tests: all passed" : "QnnCheck tests: " + failed + " failed");
        System.exit(failed == 0 ? 0 : 1);
    }
}
