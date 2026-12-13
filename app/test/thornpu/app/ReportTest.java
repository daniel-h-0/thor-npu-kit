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
        check(!exact.allExact() && exact.exactUpTo() == 16, "missing wider runs");
        String ok = "Thor NPU check 4\nRESULT: eligible\nANSWER: module checks passed.\n";
        check(Report.canActivate(ok, "1234abcd", "1234abcd", 0), "fresh compatible report");
        check(!Report.canActivate(ok, "1234abcd", "abcdefff", 0), "old boot");
        check(!Report.canActivate(ok, "1234abcd", "1234abcd", 1), "failed check");
        check(!Report.canActivate(ok.replace("eligible", "unknown"), "1234abcd", "1234abcd", 0), "uncertain match");
        check(!Report.canActivate(read(dir, "check-report.txt"), "1234abcd", "1234abcd", 0), "old prose");
        // a second RESULT line, as a property holding a line break could add after the real one: no result, nothing switched on
        String twice = ok.replace("ANSWER: ", "model: x\nRESULT: eligible\nANSWER: ");
        check("unknown".equals(Report.checkResult(twice)) && !Report.canActivate(twice, "1234abcd", "1234abcd", 0), "two RESULT lines");
        check("unknown".equals(Report.checkResult(ok.replace("eligible", "offline").replace("ANSWER: ", "RESULT: eligible\nANSWER: "))),
                "two RESULT lines, the first offline");
        // off the Thor (since 0.6.1) the check's whole answer is one line, no report: nothing to act on
        String offThor = "RESULT: not-thor: this is not an AYN Thor (samsung, SM-S911B): nothing was written or changed\n";
        check(!Report.currentCheck(offThor) && "unknown".equals(Report.checkResult(offThor)) && !Report.canActivate(offThor, "1234abcd", "1234abcd", 0),
                "one-line not-thor answer");
        check(!Report.currentCheck(read(dir, "check-report.txt")) && "unknown".equals(Report.checkResult(read(dir, "check-report.txt"))),
                "check 3 is an older version's");

        // the app's own run of 2026-12-06 (check 4 and self-test 4, NPU already on)
        String c4 = read(dir, "check-report-4-running.txt");
        check(Report.currentCheck(c4) && "running".equals(Report.checkResult(c4)), "check 4 result: " + Report.checkResult(c4));
        check("this Thor's NPU is on already.".equals(Report.checkAnswer(c4)), "check 4 answer: " + Report.checkAnswer(c4));
        check(!Report.canActivate(c4, "1234abcd", "1234abcd", 0), "a running NPU is not switched on again");
        // the app's check on the factory-state boot of 2026-12-06 (NPU entry "no", no processor), before its switch-on
        String e4 = read(dir, "check-report-4-eligible.txt");
        check("eligible".equals(Report.checkResult(e4)), "factory check result: " + Report.checkResult(e4));
        check(Report.canActivate(e4, "9c42260a", "9c42260a", 0) && !Report.canActivate(e4, "9c42260a", "deb5db7b", 0), "factory check allows this boot only");
        Report.Test t4 = Report.test(read(dir, "test-report-4.txt"));
        check(t4.frameWorks() && t4.vector.size() == 3 && t4.timings.size() == 3 && t4.same == 25 && t4.picture, "test 4 frame generation");
        check(t4.vectorStatus() == Report.Test.VECTOR_EXACT_ALL, "test 4 vector exact all");
        check(t4.timings.get(2).multiplier == 4 && t4.timings.get(2).ms == 27.5 && t4.timings.get(2).longestMs == 28.1, "test 4 4x timing");
        check(t4.exactUpTo() == 16 && t4.worstTensor() != null && t4.worstTensor().oneIn == 12813 && t4.worstTensor().places.size() == 6,
                "test 4 tensor");
        check(t4.worstTensor().repeatStatus == Report.TensorRun.REPEAT_UNKNOWN, "legacy report has unknown repeat status");
        check("Exact at 8 and 16 ch; faults at 24 and 32 ch. At 32 ch: 1 in 12,813 wrong across 6 of 6,144 positions.".equals(t4.tensorSummary()),
                "legacy tensor summary does not claim repeatability, got " + t4.tensorSummary());

        // vector status covers faults, default-only speed, and incomplete runs distinctly
        Report.Test vecFault = Report.test("1. Vector unit\n  at the highest speed: 2 of 600 pictures WRONG\n");
        check(vecFault.vectorStatus() == Report.Test.VECTOR_FAULT, "vector wrong is fault");
        Report.Test vecCrash = Report.test("1. Vector unit\n  FAILED: the NPU stopped answering at the highest speed (error -1)\n");
        check(vecCrash.vectorStatus() == Report.Test.VECTOR_FAULT, "vector failed is fault");
        Report.Test vecDef = Report.test("1. Vector unit\n  at the default (another could not be set) speed: exact, all 200 answers\n");
        check(vecDef.vectorStatus() == Report.Test.VECTOR_EXACT_DEFAULT, "vector default speed");
        Report.Test vecSkip = Report.test("1. Vector unit\n  not tested: no shared memory\n");
        check(vecSkip.vectorStatus() == Report.Test.VECTOR_INCOMPLETE, "vector skipped is incomplete");
        check(empty.vectorStatus() == Report.Test.VECTOR_NONE, "empty vector none");

        // tensor summary handles non-monotonic faults, all-width faults, all-exact, and repeat lines
        Report.Test nonMono = Report.test("3. Tensor unit\n"
                + "   8 channels: 100 of 28.3 million values WRONG (1 in 283000)\n"
                + "      2 of 1536 places are affected, the rest are exact\n"
                + "      repeats: every run gave the same answer\n"
                + "  16 channels: exact, all 56.6 million values\n"
                + "  24 channels: 500 of 84.9 million values WRONG (1 in 169800)\n"
                + "      40 of 4608 places are affected, the rest are exact\n"
                + "      repeats: 7 of 27 outputs differed between runs\n"
                + "  32 channels: exact, all 113.2 million values\n");
        check(nonMono.exactUpTo() == 0 && nonMono.worstTensor().channels == 24
                && nonMono.tensor.get(0).repeatStatus == Report.TensorRun.REPEAT_SAME
                && nonMono.tensor.get(2).repeatStatus == Report.TensorRun.REPEAT_VARIED
                && nonMono.tensor.get(2).notes.isEmpty(), "non-monotonic repeat statuses parsed without polluting notes");
        check("Exact at 16 and 32 ch; faults at 8 and 24 ch. At 24 ch: 1 in 169,800 wrong across 40 of 4,608 positions (varied between repeats)."
                .equals(nonMono.tensorSummary()), "non-monotonic summary, got " + nonMono.tensorSummary());
        Report.Test allBad = Report.test("3. Tensor unit\n"
                + "   8 channels: 50 of 28.3 million values WRONG (1 in 566000)\n      1 of 1536 places are affected, the rest are exact\n"
                + "  16 channels: 90 of 56.6 million values WRONG (1 in 628888)\n      2 of 3072 places are affected, the rest are exact\n"
                + "  24 channels: 120 of 84.9 million values WRONG (1 in 707500)\n      3 of 4608 places are affected, the rest are exact\n"
                + "  32 channels: 200 of 113.2 million values WRONG (1 in 566000)\n      4 of 6144 places are affected, the rest are exact\n"
                + "      repeats: every run gave the same answer\n");
        check("Faults at 8, 16, 24 and 32 channels. At 32 ch: 1 in 566,000 wrong across 4 of 6,144 positions (same across repeats)."
                .equals(allBad.tensorSummary()), "all-bad summary, got " + allBad.tensorSummary());
        Report.Test allGood = Report.test("3. Tensor unit\n"
                + "   8 channels: exact, all 28.3 million values\n"
                + "  16 channels: exact, all 56.6 million values\n"
                + "  24 channels: exact, all 84.9 million values\n"
                + "  32 channels: exact, all 113.2 million values\n");
        check(allGood.allExact() && "All 4 tested widths (8 to 32 channels) were exact.".equals(allGood.tensorSummary()),
                "all-exact summary, got " + allGood.tensorSummary());

        Report.Test wide = Report.test("3. Tensor unit\n 999999999 channels: 1 of 2 million values WRONG (1 in 2)\n");
        check(wide.tensor.isEmpty(), "ignore unsupported grid sizes");
        Report.Test timingFailure = Report.test("2. Frame generation\n  3x timing: request failed\nANSWER\n  Frame generation: incomplete\n");
        check(!timingFailure.frameWorks() && timingFailure.frameNotes.size() == 1, "failed timing retained");

        // frame.c's two repeat lines: every run the same, or some repeats differing from the first run
        String frameHead = "2. Frame generation itself, with your own Lossless.dll\n"
                + "  the generated picture: 36.6 dB from the truth (the old frame shown again: 19.9 dB; more is better): good\n";
        Report.Test allSame = Report.test(frameHead + "  the same answer 25 times out of 25, checksum d4dfc9c6\n");
        check(allSame.same == 25 && allSame.sameOf == 25 && "d4dfc9c6".equals(allSame.checksum) && allSame.frameNotes.isEmpty(),
                "all repeats the same");
        Report.Test varied = Report.test(frameHead
                + "  5 of 24 repeats gave ANOTHER answer (d4dfc9c6, then 0badf00d): motion output varied between runs\n");
        check(varied.same == 20 && varied.sameOf == 25 && "d4dfc9c6".equals(varied.checksum), "varied repeats counted, got "
                + varied.same + " of " + varied.sameOf + ", " + varied.checksum);
        check(varied.frameNotes.size() == 1 && varied.frameNotes.get(0).contains("ANOTHER"), "varied repeats still shown as a note");
        Report.Test everyOther = Report.test(frameHead
                + "  24 of 24 repeats gave ANOTHER answer (1234abcd, then 5678ef90): motion output varied between runs\n");
        check(everyOther.same == 1 && everyOther.sameOf == 25 && "1234abcd".equals(everyOther.checksum), "every repeat differing");
        Report.Test oddVaried = Report.test(frameHead
                + "  99999999999 of 24 repeats gave ANOTHER answer (d4dfc9c6, then 0badf00d): motion output varied between runs\n"
                + "  0 of 24 repeats gave ANOTHER answer (d4dfc9c6, then 0badf00d): motion output varied between runs\n"
                + "  9 of 99999 repeats gave ANOTHER answer (d4dfc9c6, then 0badf00d): motion output varied between runs\n"
                + "  10000000005 of 24 repeats gave ANOTHER answer (d4dfc9c6, then 0badf00d): motion output varied between runs\n");
        check(oddVaried.same < 0 && oddVaried.sameOf < 0 && oddVaried.checksum == null && oddVaried.frameNotes.size() == 4,
                "odd repeat counts left out, the lines kept as notes");

        // Odin2 Portal self-test header line extracts firmware cleanly (matching georgepauna's v0.9.0 community report)
        Report.Test portalTest = Report.test("Thor NPU test 4 (it takes about a minute; the answer is at the end)\n"
                + "Odin2 Portal, Odin2Portal_V1.0.0.338_20260319, chip QCS_KALAMAP (id 603)\n"
                + "1. Vector unit\n  at the highest speed: exact, all 120 answers (187 million values)\n"
                + "3. Tensor unit\n   8 channels: exact, all 28.3 million values\n"
                + "  16 channels: exact, all 56.6 million values\n"
                + "  24 channels: exact, all 84.9 million values\n"
                + "  32 channels: exact, all 113.2 million values\n");
        check(portalTest.version == 4 && "Odin2Portal_V1.0.0.338_20260319".equals(portalTest.firmware) && portalTest.allExact(),
                "Odin2 Portal test header firmware parsed: " + portalTest.firmware);

        // the self-test's picture: IEND's checksum (written as 0 up to self-test 3) is put right, nothing else is touched
        java.util.zip.CRC32 crc = new java.util.zip.CRC32();
        crc.update(new byte[] {'I', 'E', 'N', 'D'});
        byte[] sig = {(byte) 0x89, 'P', 'N', 'G', '\r', '\n', 0x1a, '\n'};
        byte[] body = {0, 0, 0, 1, 'a', 'b', 'C', 'd', 7, 1, 2, 3, 4};
        byte[] png = new byte[sig.length + body.length + 12];
        System.arraycopy(sig, 0, png, 0, sig.length);
        System.arraycopy(body, 0, png, sig.length, body.length);
        System.arraycopy(new byte[] {0, 0, 0, 0, 'I', 'E', 'N', 'D', 0, 0, 0, 0}, 0, png, sig.length + body.length, 12);
        byte[] before = png.clone();
        check(Png.fixEnd(png), "png: a zero IEND checksum is put right");
        long put = ((png[png.length - 4] & 0xffL) << 24) | ((png[png.length - 3] & 0xffL) << 16) | ((png[png.length - 2] & 0xffL) << 8) | (png[png.length - 1] & 0xffL);
        check(put == crc.getValue(), "png: IEND's checksum is crc32(\"IEND\"): " + Long.toHexString(put));
        check(java.util.Arrays.equals(java.util.Arrays.copyOf(png, png.length - 4), java.util.Arrays.copyOf(before, before.length - 4)), "png: only the last four bytes change");
        check(!Png.fixEnd(png), "png: a right IEND checksum is left alone");
        byte[] other = before.clone();
        other[0] = 'x';
        check(!Png.fixEnd(other) && other[other.length - 1] == 0, "png: not a PNG, not touched");
        check(!Png.fixEnd(new byte[5]) && !Png.fixEnd(null), "png: too short or none");

        if (failed > 0) {
            System.out.println(failed + " checks failed");
            System.exit(1);
        }
        System.out.println("report parser: all checks passed");
    }
}
