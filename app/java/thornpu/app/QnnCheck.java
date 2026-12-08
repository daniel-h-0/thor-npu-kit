package thornpu.app;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The QNN check's answer in words (app/native/qnncheck.c: demo/check.c's lines for each network, then "QNN-CHECK k of n ok"). Grades every unit
 * strictly from its own measured results without assuming which channel widths or slots fail on a particular chip. Plain Java, so the tests run
 * on a PC (app/test/thornpu/app/QnnCheckTest.java).
 */
final class QnnCheck {
    private static final Pattern EXEC_MS = Pattern.compile("^([0-9]+(?:\\.[0-9]+)?) ms, ");
    private static final Pattern RESULT_PSNR = Pattern.compile(", ([0-9]+(?:\\.[0-9]+)?) dB \\(bilinear ([0-9]+(?:\\.[0-9]+)?)\\)");
    private static final Pattern MAX_DIFF = Pattern.compile("largest layer difference (\\d{1,9})\\b");
    private static final Pattern RUNTIME_VER = Pattern.compile("^interface (2\\.\\d{1,6}),\\s*([A-Za-z0-9._-]+)(?:,|$)");
    private static final Pattern PREPARE_MS = Pattern.compile("^([0-9]+(?:\\.[0-9]+)?) ms\\b");
    private static final Pattern TIME_LINE = Pattern.compile(
            "^QNN's execute ([0-9]+(?:\\.[0-9]+)?) ms a picture \\(mean of \\d+ after the first\\), longest ([0-9]+(?:\\.[0-9]+)?);"
            + " copying in ([0-9]+(?:\\.[0-9]+)?) and out ([0-9]+(?:\\.[0-9]+)?); the whole run ([0-9]+(?:\\.[0-9]+)?)");
    private static final Pattern BRIGHTNESS_LINE = Pattern.compile(
            "^NPU ([0-9]+(?:\\.[0-9]+)?) dB, reference ([0-9]+(?:\\.[0-9]+)?) dB, bilinear ([0-9]+(?:\\.[0-9]+)?) dB"
            + " \\(([0-9]+(?:\\.[0-9]+)?) % of the answer more than one level from the reference\\)");

    /** One network's measured result on this device. */
    static final class Entry {
        static final int OK = 0, FAILED = 1, REFUSED = 2, NOT_TESTED = 3;
        final String id, name, detail, ms;
        final int status, largestDiff;
        final boolean repeatsDiffer;
        final double prepareMs, execMeanMs, execLongestMs, copyInMs, copyOutMs, wholeRunMs;
        final double psnrNpuDb, psnrRefDb, psnrBilinearDb, pctOver1FromRef;

        Entry(String id, String name, int status, String detail, String ms, int largestDiff, boolean repeatsDiffer,
              double prepareMs, double execMeanMs, double execLongestMs, double copyInMs, double copyOutMs, double wholeRunMs,
              double psnrNpuDb, double psnrRefDb, double psnrBilinearDb, double pctOver1FromRef) {
            this.id = id;
            this.name = name;
            this.status = status;
            this.detail = detail;
            this.ms = ms;
            this.largestDiff = largestDiff;
            this.repeatsDiffer = repeatsDiffer;
            this.prepareMs = prepareMs;
            this.execMeanMs = execMeanMs;
            this.execLongestMs = execLongestMs;
            this.copyInMs = copyInMs;
            this.copyOutMs = copyOutMs;
            this.wholeRunMs = wholeRunMs;
            this.psnrNpuDb = psnrNpuDb;
            this.psnrRefDb = psnrRefDb;
            this.psnrBilinearDb = psnrBilinearDb;
            this.pctOver1FromRef = pctOver1FromRef;
        }
    }

    final String text;
    /** Parsed QNN interface ("2.29") and build id ("v2.52.0.261104"), without any local library folder path. */
    final String qnnInterface, qnnBuild;
    /** Networks that passed, and networks checked; -1 if the check did not get to its last line. */
    final int ok, of;
    private final List<String[]> rows = new ArrayList<>();
    private final Map<String, Entry> entries = new LinkedHashMap<>();
    private int failedCount, refusedCount, notTestedCount;

    private QnnCheck(String text, int ok, int of, String qnnInterface, String qnnBuild) {
        this.text = text;
        this.ok = ok;
        this.of = of;
        this.qnnInterface = qnnInterface;
        this.qnnBuild = qnnBuild;
    }

    private static double num(String s) {
        try {
            double v = Double.parseDouble(s);
            return Double.isFinite(v) ? v : Double.NaN;
        } catch (NumberFormatException | NullPointerException e) {
            return Double.NaN;
        }
    }

    static QnnCheck parse(String text) {
        String t = text == null ? "" : text;
        int ok = -1, of = -1;
        String runtime = null, qnnInterface = null, qnnBuild = null, network = null, prepared = null;
        boolean repeatsDiffer = false;
        double prepareMs = Double.NaN, execMean = Double.NaN, execLong = Double.NaN, copyIn = Double.NaN, copyOut = Double.NaN, whole = Double.NaN;
        double psnrNpu = Double.NaN, psnrRef = Double.NaN, psnrBilin = Double.NaN, pctOver1 = Double.NaN;
        List<String[]> nets = new ArrayList<>();
        Map<String, Entry> byId = new LinkedHashMap<>();
        int failed = 0, refused = 0, notTested = 0;
        for (String line : t.split("\n")) {
            String l = line.trim();
            if (l.startsWith("QNN-CHECK ")) {
                String[] w = l.split(" ");
                if (w.length >= 5 && w[2].equals("of")) {
                    try {
                        ok = Integer.parseInt(w[1]);
                        of = Integer.parseInt(w[3]);
                    } catch (NumberFormatException e) {
                        ok = of = -1;
                    }
                }
            } else if (l.startsWith("Qualcomm's QNN: ") && runtime == null) {
                runtime = l.substring(16);
                Matcher rm = RUNTIME_VER.matcher(runtime);
                if (rm.find()) {
                    qnnInterface = rm.group(1);
                    qnnBuild = rm.group(2);
                }
            } else if (l.startsWith("network ") && l.indexOf(':') > 8) {
                network = l.substring(8, l.indexOf(':'));
                prepared = null;
                repeatsDiffer = false;
                prepareMs = execMean = execLong = copyIn = copyOut = whole = Double.NaN;
                psnrNpu = psnrRef = psnrBilin = pctOver1 = Double.NaN;
            } else if (l.startsWith("prepared as the demo runs it in ")) {
                prepared = l.substring(32);
                Matcher pm = PREPARE_MS.matcher(prepared);
                if (pm.find()) {
                    prepareMs = num(pm.group(1));
                }
            } else if (l.startsWith("time: ")) {
                Matcher tm = TIME_LINE.matcher(l.substring(6));
                if (tm.find()) {
                    execMean = num(tm.group(1));
                    execLong = num(tm.group(2));
                    copyIn = num(tm.group(3));
                    copyOut = num(tm.group(4));
                    whole = num(tm.group(5));
                }
            } else if (l.startsWith("brightness against the 1080p truth: ")) {
                Matcher bm = BRIGHTNESS_LINE.matcher(l.substring(36));
                if (bm.find()) {
                    psnrNpu = num(bm.group(1));
                    psnrRef = num(bm.group(2));
                    psnrBilin = num(bm.group(3));
                    pctOver1 = num(bm.group(4));
                }
            } else if (l.startsWith("repeats: ")) {
                repeatsDiffer = l.contains("DIFFERED");
            } else if (l.startsWith("RESULT ")) {
                String r = l.substring(7);
                String name = network != null ? Nets.title(network) : "Network " + (nets.size() + 1);
                int status;
                if (r.startsWith("ok: ")) {
                    status = Entry.OK;
                } else if (r.startsWith("FAILED: ")) {
                    status = Entry.FAILED;
                    failed++;
                } else if (r.startsWith("refused: ")) {
                    status = Entry.REFUSED;
                    refused++;
                } else {
                    status = Entry.NOT_TESTED;
                    notTested++;
                }
                String ms = null;
                int largestDiff = -1;
                if (status == Entry.OK || status == Entry.FAILED) {
                    // "ok: <id>, <ms> ms, <dB> dB (bilinear <dB>), largest layer difference <n>": the id is the row's name already
                    int colon = r.indexOf(": "), comma = r.indexOf(", ", colon);
                    String word = r.substring(0, colon);
                    String rest = comma > 0 ? r.substring(comma + 2) : r.substring(colon + 2);
                    Matcher mm = EXEC_MS.matcher(rest);
                    if (mm.find()) {
                        ms = mm.group(1);
                        if (Double.isNaN(execMean)) {
                            execMean = num(ms);
                        }
                    }
                    Matcher mp = RESULT_PSNR.matcher(rest);
                    if (mp.find()) {
                        if (Double.isNaN(psnrNpu)) {
                            psnrNpu = num(mp.group(1));
                        }
                        if (Double.isNaN(psnrBilin)) {
                            psnrBilin = num(mp.group(2));
                        }
                    }
                    Matcher md = MAX_DIFF.matcher(rest);
                    if (md.find()) {
                        largestDiff = Integer.parseInt(md.group(1));
                    }
                    rest = rest.replaceFirst("^([0-9.]+) ms, ", "$1 ms a picture (QNN's execute), ");
                    r = word + ": " + rest + (repeatsDiffer ? "; differed between repeats" : "")
                            + (prepared != null ? "; prepared in " + prepared : "");
                }
                if (network != null) {
                    byId.put(network, new Entry(network, name, status, r, ms, largestDiff, repeatsDiffer,
                            prepareMs, execMean, execLong, copyIn, copyOut, whole, psnrNpu, psnrRef, psnrBilin, pctOver1));
                }
                nets.add(new String[] {name, r});
                network = null;
                prepared = null;
                repeatsDiffer = false;
                prepareMs = execMean = execLong = copyIn = copyOut = whole = Double.NaN;
                psnrNpu = psnrRef = psnrBilin = pctOver1 = Double.NaN;
            }
        }
        QnnCheck c = new QnnCheck(t, ok, of, qnnInterface, qnnBuild);
        c.failedCount = failed;
        c.refusedCount = refused;
        c.notTestedCount = notTested;
        c.entries.putAll(byId);
        if (runtime != null) {
            c.rows.add(new String[] {"Runtime", runtime});
        }
        c.rows.addAll(nets);
        return c;
    }

    List<String[]> rows() {
        return rows;
    }

    /** Measured result for one network id, or null if it was not in this check. */
    Entry entry(String id) {
        return id == null ? null : entries.get(id);
    }

    /** All measured entries in check order. */
    List<Entry> entries() {
        return new ArrayList<>(entries.values());
    }

    boolean passed() {
        return of > 0 && ok == of;
    }

    /** Some networks passed on this device while others failed or could not run. */
    boolean partial() {
        return of > 0 && ok > 0 && ok < of;
    }

    String summary() {
        if (of < 0) {
            return "Not finished";
        }
        if (passed()) {
            return of == 2 ? "Both networks ok" : "All " + of + " ok";
        }
        if (partial() && failedCount > 0 && refusedCount == 0 && notTestedCount == 0 && ok + failedCount == of) {
            return ok + " of " + of + " ok (" + failedCount + " wrong)";
        }
        return ok + " of " + of + " ok";
    }
}
