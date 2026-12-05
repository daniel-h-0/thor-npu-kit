package thornpu.app;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.Map;

/** The report parser against real reports (the menu run of 2026-12-05) and made-up edge cases. java thornpu.app.ReportTest <fixtures folder> */
public final class ReportTest {
    private static int failed;

    private static void check(boolean ok, String what) {
        if (!ok) {
            failed++;
            System.out.println("FAILED: " + what);
        }
    }

    private static String read(String dir, String name) throws Exception {
        return new String(Files.readAllBytes(Paths.get(dir, name)), StandardCharsets.UTF_8);
    }

    public static void main(String[] a) throws Exception {
        String dir = a[0];

        Report.Test t = Report.test(read(dir, "test-report.txt"));
        check("WORKS on this NPU".equals(t.frameAnswer), "frame answer: " + t.frameAnswer);
        check(t.frameWorks(), "frame works");
        check(t.aiAnswer != null && t.aiAnswer.startsWith("a fault in the tensor unit"), "ai answer: " + t.aiAnswer);
        check(t.vector.size() == 3 && t.vector.get(0).contains("exact"), "vector lines: " + t.vector);
        check(t.timings.size() == 3, "timings: " + t.timings.size());
        Report.Timing g = t.timings.get(1);
        check(g.multiplier == 3 && g.fromFps == 40 && g.toFps == 120 && g.ms == 19.9 && g.budgetMs == 25.0 && g.longestMs == 21.5
                && g.verdict.equals("fast enough"), "3x timing");
        check(t.db == 36.6 && t.againDb == 19.9 && "good".equals(t.pictureVerdict), "picture quality");
        check(t.same == 25 && t.sameOf == 25 && "d4dfc9c6".equals(t.checksum), "same answer");
        check(t.picture, "picture mentioned");
        check(t.qnn != null && t.qnn.contains("interface 2.0.0"), "qnn: " + t.qnn);
        check(t.tensor.size() == 4, "tensor runs: " + t.tensor.size());
        check(t.tensor.get(0).channels == 8 && t.tensor.get(0).exact && t.tensor.get(0).millions == 28.3, "8 channels exact");
        check(t.tensor.get(1).channels == 16 && t.tensor.get(1).exact, "16 channels exact");
        check(t.exactUpTo() == 16, "exact up to " + t.exactUpTo());
        Report.TensorRun r24 = t.tensor.get(2);
        check(r24.channels == 24 && r24.wrong == 4394 && r24.oneIn == 19329 && r24.places.size() == 3 && r24.affected == 3 && r24.total == 4608,
                "24 channels");
        check(r24.notes.size() == 1 && r24.notes.get(0).startsWith("every wrong value: bits 5 and 6"), "24 notes: " + r24.notes);
        Report.TensorRun w = t.worstTensor();
        check(w != null && w.channels == 32 && w.places.size() == 6 && w.affected == 6 && w.total == 6144, "worst run");
        Report.Place p = w.places.get(1);
        check(p.layer == 1 && p.channel == 28 && p.column == 4 && p.row == 6 && p.times == 1160, "place 2 of 32 channels");
        for (Report.Place q : w.places) {
            check(q.channel >= 16, "every faulty channel is beyond 16: " + q.channel);
        }

        Report.Test off = Report.test(read(dir, "test-report-npu-off.txt"));
        check(off.frameAnswer == null && off.tensor.isEmpty() && off.timings.isEmpty(), "npu-off report has no results");
        check(Report.checkAnswer(read(dir, "test-report-npu-off.txt")).startsWith("the NPU is off"), "npu-off answer");

        check(Report.checkAnswer(read(dir, "check-report.txt")).equals("this Thor has a switched-off NPU, and the unlock is made for exactly this."),
                "check answer");
        check(Report.onAnswer(read(dir, "on-report.txt")).equals("ON: the NPU is on until the next restart."), "on answer");
        check(Report.onAnswer("NOT ON: \"Force SELinux\" is on\n") != null && Report.onAnswer("NOT ON: x\n").startsWith("NOT ON:"), "not on");
        check(Report.checkAnswer("") == null && Report.onAnswer(null) == null, "empty reports");

        Map<String, String> s = Report.keyValues(read(dir, "status.txt"));
        check("running".equals(s.get("npu_processor")) && "remoteproc-cdsp@32300000 no".equals(s.get("npu_entry")) && "1".equals(s.get("end")),
                "status: " + s);
        check("u:r:pservice:s0".equals(s.get("context")), "status value with '=' free text");

        Report.Test empty = Report.test("");
        check(empty.frameAnswer == null && empty.worstTensor() == null && empty.exactUpTo() == 0 && !empty.allExact(), "empty test report");
        check(!t.allExact(), "the real report is not all exact");

        // odd numbers are left out, never a crash (the report stays on disk: a crash would come back at every start)
        Report.Test odd = Report.test("2. Frame generation itself\n  60 to 120 fps (2x): 1.2.3 ms of 16.7 ms a frame, longest 12.7: fast enough\n"
                + "  the same answer 99999999999 times out of 25, checksum ab\n3. Tensor unit\n  99999999999999999999 channels: exact, all 1 million values\n"
                + "   8 channels: 99999999999999999999 of 28.3 million values WRONG (1 in 5)\n"
                + "      layer 1: channel 99999999999, column 4 and row 6 of every 8x8 block: 3 times\nANSWER\n  Frame generation: WORKS on this NPU\n");
        check(odd.timings.isEmpty() && odd.same < 0 && "WORKS on this NPU".equals(odd.frameAnswer), "odd numbers left out");

        // a width that could not be tested is not "every width exact"
        Report.Test partial = Report.test("3. Tensor unit\n   8 channels: exact, all 28.3 million values\n  16 channels: the test ended by itself (signal 14)\n");
        check(partial.tensor.size() == 2 && partial.tensor.get(1).other != null && partial.worstTensor() == null && !partial.allExact()
                && partial.exactUpTo() == 8, "partial tensor run");
        Report.Test exact = Report.test("3. Tensor unit\n   8 channels: exact, all 28.3 million values\n  16 channels: exact, all 56.6 million values\n");
        check(exact.allExact() && exact.exactUpTo() == 16, "all exact");

        if (failed > 0) {
            System.out.println(failed + " checks failed");
            System.exit(1);
        }
        System.out.println("report parser: all checks passed");
    }
}
