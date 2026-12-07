package thornpu.app;

import java.util.ArrayList;
import java.util.List;

/**
 * The QNN check's answer in words (app/native/qnncheck.c: demo/check.c's lines for each network, then "QNN-CHECK k of n ok"). Plain Java, so the
 * tests run on a PC (app/test/thornpu/app/QnnCheckTest.java).
 */
final class QnnCheck {
    final String text;
    /** Networks that passed, and networks checked; -1 if the check did not get to its last line. */
    final int ok, of;
    private final List<String[]> rows = new ArrayList<>();

    private QnnCheck(String text, int ok, int of) {
        this.text = text;
        this.ok = ok;
        this.of = of;
    }

    static QnnCheck parse(String text) {
        String t = text == null ? "" : text;
        int ok = -1, of = -1;
        String runtime = null, network = null, prepared = null;
        List<String[]> nets = new ArrayList<>();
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
            } else if (l.startsWith("prepared as the demo runs it in ")) {
                prepared = l.substring(32);
            } else if (l.startsWith("RESULT ")) {
                String r = l.substring(7);
                String name = network != null ? network : "Network " + (nets.size() + 1);
                if (r.startsWith("ok: ") || r.startsWith("FAILED: ")) {
                    // "ok: <id>, <ms> ms, <dB> dB (bilinear <dB>), largest layer difference <n>": the id is the row's name already
                    int colon = r.indexOf(": "), comma = r.indexOf(", ", colon);
                    String word = r.substring(0, colon);
                    String rest = comma > 0 ? r.substring(comma + 2) : r.substring(colon + 2);
                    rest = rest.replaceFirst("^([0-9.]+) ms, ", "$1 ms a picture (QNN's execute), ");
                    r = word + ": " + rest + (prepared != null ? "; prepared in " + prepared : "");
                }
                nets.add(new String[] {name, r});
                network = null;
                prepared = null;
            }
        }
        QnnCheck c = new QnnCheck(t, ok, of);
        if (runtime != null) {
            c.rows.add(new String[] {"Runtime", runtime});
        }
        c.rows.addAll(nets);
        return c;
    }

    List<String[]> rows() {
        return rows;
    }

    boolean passed() {
        return of > 0 && ok == of;
    }

    String summary() {
        return of < 0 ? "Not finished" : passed() ? (of == 2 ? "Both networks ok" : "All " + of + " ok") : ok + " of " + of + " ok";
    }
}
