package thornpu.app;

import java.util.List;

/**
 * The QNN check's answer read into words (QnnCheck) and device-aware network notes (Nets). The lines are made up in demo/check.c's format
 * (tests/test_qnncheck.py checks that the format strings are still check.c's).
 * java thornpu.app.QnnCheckTest
 */
public final class QnnCheckTest {
    static int failed;

    static final String RUNTIME = "Qualcomm's QNN: interface 2.29, v2.52.0.261104, from /data/app/~~x==/thornpu.app-y==/lib/arm64; performance vote in place\n";

    static String network(String id, String result) {
        return network(id, result, false);
    }

    static String network(String id, String result, boolean differed) {
        return "network " + id + ": 7 operations, input 960x540x4, answer 960x540x4 (1920x1080 brightness), encoding 0\n"
                + RUNTIME
                + "prepared with every result read back in 812 ms\n"
                + "  c1   conv  16 channels: largest difference 1, 0.21 % one level off, 0 more than one\n"
                + "prepared as the demo runs it in 433 ms\n"
                + "answer written to /data/user/0/thornpu.app/cache/qnncheck/" + id + ".answer\n"
                + "time: QNN's execute 1.90 ms a picture (mean of 29 after the first), longest 2.04; copying in 0.10 and out 0.08; the whole run 2.31\n"
                + "repeats: " + (differed ? "SOME ANSWERS DIFFERED" : "every answer the same") + "\n"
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
        check(c.passed() && !c.partial() && c.ok == 2 && c.of == 2, "both: passed");
        check("Both networks ok".equals(c.summary()), "both: summary, got " + c.summary());
        List<String[]> r = c.rows();
        check(r.size() == 3, "both: three rows, got " + r.size());
        check(row(r, "Runtime") != null && row(r, "Runtime").startsWith("interface 2.29, v2.52.0.261104, from /data/app/"), "both: runtime row");
        check(("ok: 1.90 ms a picture (QNN's execute), 36.60 dB (bilinear 33.12), largest layer difference 1; prepared in 433 ms")
                .equals(row(r, "ArtCNN C4F16")), "both: ArtCNN row, got " + row(r, "ArtCNN C4F16"));
        check(row(r, "FSRCNNX 16-0-4-1") != null && row(r, "FSRCNNX 16-0-4-1").startsWith("ok: 2.47 ms a picture"), "both: FSRCNNX row");
        QnnCheck.Entry art = c.entry("artcnn-c4f16");
        check(art != null && art.status == QnnCheck.Entry.OK && "1.90".equals(art.ms) && art.largestDiff == 1 && !art.repeatsDiffer,
                "both: entry parsed");
        check("2.29".equals(c.qnnInterface) && "v2.52.0.261104".equals(c.qnnBuild),
                "both: clean qnn interface and build without path");
        check(art != null && art.prepareMs == 433.0 && art.execMeanMs == 1.90 && art.execLongestMs == 2.04
                && art.copyInMs == 0.10 && art.copyOutMs == 0.08 && art.wholeRunMs == 2.31
                && art.psnrNpuDb == 36.60 && art.psnrBilinearDb == 33.12,
                "both: numeric timing and PSNR fields parsed");

        // one refused at preparing, the other not tested (its file unreadable: no "network" line before it)
        String bad = "skel folder: /x\n"
                + "network artcnn-c4f16: 7 operations, input 960x540x4, answer 960x540x4 (1920x1080 brightness), encoding 0\n"
                + RUNTIME
                + "RESULT refused: preparing the network failed (QNN error 1002)\n"
                + "RESULT not tested: /x/fsrcnnx-16-0-4-1.net: No such file or directory\n"
                + "QNN-CHECK 0 of 2 ok\n";
        QnnCheck b = QnnCheck.parse(bad);
        check(!b.passed() && !b.partial() && "0 of 2 ok".equals(b.summary()), "bad: summary, got " + b.summary());
        check("refused: preparing the network failed (QNN error 1002)".equals(row(b.rows(), "ArtCNN C4F16")), "bad: refused row");
        check(b.entry("artcnn-c4f16") != null && b.entry("artcnn-c4f16").status == QnnCheck.Entry.REFUSED, "bad: refused entry");
        check(row(b.rows(), "Network 2") != null && row(b.rows(), "Network 2").startsWith("not tested: "), "bad: unnamed row");

        // 0 ok when every network computed wrong values is a total failure (not partial); unknown id keeps its own name
        String wrong = network("artcnn-c4f16", "RESULT FAILED: artcnn-c4f16, 1.90 ms, 30.10 dB (bilinear 33.12), largest layer difference 37")
                + network("other-net", "RESULT FAILED: other-net, 1.00 ms, 30.00 dB (bilinear 33.12), largest layer difference 9")
                + "QNN-CHECK 0 of 2 ok\n";
        QnnCheck w = QnnCheck.parse(wrong);
        check(!w.passed() && !w.partial() && "0 of 2 ok".equals(w.summary()), "all wrong: summary, got " + w.summary());
        check(row(w.rows(), "ArtCNN C4F16").startsWith("FAILED: 1.90 ms a picture") && !row(w.rows(), "ArtCNN C4F16").contains("the Thor tested"),
                "all wrong: objective row");
        check(row(w.rows(), "other-net") != null, "a network the app does not carry: its own name");

        // Unit-agnostic partial grading: any subset passing while others fail is partial (amber), regardless of which channels failed
        QnnCheck widePartial = QnnCheck.parse(
                network("artcnn-c4f16", "RESULT ok: artcnn-c4f16, 1.90 ms, 36.60 dB (bilinear 33.12), largest layer difference 1")
                + network("quicksrnet-small", "RESULT FAILED: quicksrnet-small, 2.80 ms, 36.00 dB (bilinear 33.12), largest layer difference 40", true)
                + "QNN-CHECK 1 of 2 ok\n");
        check(!widePartial.passed() && widePartial.partial(), "wide fail partial");
        check("1 of 2 ok (1 wrong)".equals(widePartial.summary()), "wide fail summary, got " + widePartial.summary());
        String qsRow = row(widePartial.rows(), "QuickSRNet S");
        check(qsRow != null && qsRow.contains("; differed between repeats") && !qsRow.contains("the Thor tested"),
                "wide fail row reports repeats without unit-A prose, got " + qsRow);

        // On another chip, a guarded or narrow network may fail while a 64-ch network passes: graded by the exact same rule
        QnnCheck arbitraryPartial = QnnCheck.parse(
                network("quicksrnet-large", "RESULT ok: quicksrnet-large, 5.10 ms, 37.00 dB (bilinear 33.12), largest layer difference 1")
                + network("quicksrnet-small-guard", "RESULT FAILED: quicksrnet-small-guard, 2.70 ms, 35.10 dB (bilinear 33.12), largest layer difference 22")
                + network("artcnn-c4f16", "RESULT FAILED: artcnn-c4f16, 1.90 ms, 32.00 dB (bilinear 33.12), largest layer difference 19", true)
                + "QNN-CHECK 1 of 3 ok\n");
        check(!arbitraryPartial.passed() && arbitraryPartial.partial(), "arbitrary subset partial");
        check("1 of 3 ok (2 wrong)".equals(arbitraryPartial.summary()), "arbitrary subset summary, got " + arbitraryPartial.summary());

        // Mixed ok + refused is partial without claiming wrong arithmetic
        QnnCheck mixedRefused = QnnCheck.parse(
                network("artcnn-c4f16", "RESULT ok: artcnn-c4f16, 1.90 ms, 36.60 dB (bilinear 33.12), largest layer difference 1")
                + "network quicksrnet-large: 12 operations\n" + RUNTIME
                + "RESULT refused: running it failed (QNN error 1002)\n"
                + "QNN-CHECK 1 of 2 ok\n");
        check(!mixedRefused.passed() && mixedRefused.partial() && "1 of 2 ok".equals(mixedRefused.summary()),
                "mixed ok+refused: summary, got " + mixedRefused.summary());

        // Nets.note / noteKind: unit-neutral before Check QNN, empirically driven after Check QNN
        for (Nets n : Nets.ALL) {
            String before = n.note(null);
            check(n.noteKind(null) == Nets.NOTE_INFO, n.id + ": neutral before Check QNN");
            check(before.contains(n.channels + " channels") && before.contains("Check QNN") && !before.contains("the Thor tested"),
                    n.id + ": unit-neutral pre-check note, got " + before);
            if (n.guarded) {
                check(before.contains("slots 7, 15, 23 and 31"), n.id + ": explains masked slots");
            }
        }
        Nets qsLarge = Nets.of("quicksrnet-large");
        check(qsLarge.noteKind(arbitraryPartial) == Nets.NOTE_GOOD
                && qsLarge.note(arbitraryPartial).contains("Verified exact on this device (5.10 ms QNN execute)"),
                "64-ch exact on this chip: green verified note, got " + qsLarge.note(arbitraryPartial));
        Nets qsSmall = Nets.of("quicksrnet-small");
        check(qsSmall.noteKind(widePartial) == Nets.NOTE_WARN
                && qsSmall.note(widePartial).contains("largest layer diff 40")
                && qsSmall.note(widePartial).contains("outputs differed between repeats"),
                "failed net note includes diff and repeats, got " + qsSmall.note(widePartial));
        Nets qsGuard = Nets.of("quicksrnet-small-guard");
        check(qsGuard.noteKind(arbitraryPartial) == Nets.NOTE_WARN
                && qsGuard.note(arbitraryPartial).contains("largest layer diff 22")
                && qsGuard.note(arbitraryPartial).contains("Masked layout"),
                "failed guarded net warned on chip where it failed, got " + qsGuard.note(arbitraryPartial));
        check(qsLarge.noteKind(mixedRefused) == Nets.NOTE_BAD && qsLarge.note(mixedRefused).contains("refused"),
                "refused net note is bad, got " + qsLarge.note(mixedRefused));
        check(Nets.of("sesr-m5").noteKind(widePartial) == Nets.NOTE_INFO,
                "network absent from partial check stays neutral");

        // cut short (the process ended): no last line
        QnnCheck cut = QnnCheck.parse("skel folder: /x\nnetwork artcnn-c4f16: 7 operations\n");
        check(!cut.passed() && !cut.partial() && cut.of == -1 && "Not finished".equals(cut.summary()), "cut: not finished");
        check(!QnnCheck.parse(null).passed() && !QnnCheck.parse("QNN-CHECK x of 2 ok").passed(), "empty and garbled");
        check(!QnnCheck.parse("QNN-CHECK 0 of 0 ok").passed() && !QnnCheck.parse("QNN-CHECK 0 of 0 ok").partial(), "no networks is not a pass");

        System.out.println(failed == 0 ? "QnnCheck tests: all passed" : "QnnCheck tests: " + failed + " failed");
        System.exit(failed == 0 ? 0 : 1);
    }
}
