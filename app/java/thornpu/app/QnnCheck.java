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
    private static final Pattern MAX_DIFF = Pattern.compile("largest layer difference (\\d{1,9})\\b");

    /** One network's measured result on this device. */
    static final class Entry {
        static final int OK = 0, FAILED = 1, REFUSED = 2, NOT_TESTED = 3;
        final String id, name, detail, ms;
        final int status, largestDiff;
        final boolean repeatsDiffer;

        Entry(String id, String name, int status, String detail, String ms, int largestDiff, boolean repeatsDiffer) {
            this.id = id;
            this.name = name;
            this.status = status;
            this.detail = detail;
            this.ms = ms;
            this.largestDiff = largestDiff;
            this.repeatsDiffer = repeatsDiffer;
        }
    }

    final String text;
    /** Networks that passed, and networks checked; -1 if the check did not get to its last line. */
    final int ok, of;
    private final List<String[]> rows = new ArrayList<>();
    private final Map<String, Entry> entries = new LinkedHashMap<>();
    private int failedCount, refusedCount, notTestedCount;

    private QnnCheck(String text, int ok, int of) {
        this.text = text;
        this.ok = ok;
        this.of = of;
    }

    static QnnCheck parse(String text) {
        String t = text == null ? "" : text;
        int ok = -1, of = -1;
        String runtime = null, network = null, prepared = null;
        boolean repeatsDiffer = false;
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
            } else if (l.startsWith("network ") && l.indexOf(':') > 8) {
                network = l.substring(8, l.indexOf(':'));
                prepared = null;
                repeatsDiffer = false;
            } else if (l.startsWith("prepared as the demo runs it in ")) {
                prepared = l.substring(32);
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
                    byId.put(network, new Entry(network, name, status, r, ms, largestDiff, repeatsDiffer));
                }
                nets.add(new String[] {name, r});
                network = null;
                prepared = null;
                repeatsDiffer = false;
            }
        }
        QnnCheck c = new QnnCheck(t, ok, of);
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
