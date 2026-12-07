package thornpu.app;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TreeMap;

/**
 * What the compute DSP said to FastRPC's capability query (app/native/dspinfo.c, run by ProbeService), read into words. Pure Java: the JVM
 * tests read the Thor's own answers and made-up ones.
 *
 * The attribute order is that of Qualcomm's open-source FastRPC header. It is trusted only when the architecture answer (index 6) looks like
 * a Hexagon version (low byte 0x60 to 0x99, two decimal digits in hexadecimal, as the Thor's 0x1008c73 for V73): a firmware that numbers them
 * otherwise gets its raw answers shown and nothing read into them. DOMAIN_SUPPORT is the library's own answer, not the DSP's: the Thor's
 * says 0 and its DSP answers everything else, so it is shown and never taken to mean "no DSP".
 */
final class DspInfo {
    static final int DOMAIN_SUPPORT = 0, UNSIGNED_PD = 1, HVX_64 = 2, HVX_128 = 3, VTCM_PAGE = 4, VTCM_COUNT = 5, ARCH = 6, HMX_DEPTH = 7,
            HMX_SPATIAL = 8, ASYNC = 9, STATUS = 10, MCID = 11, IMAGE = 14;

    static final class Answer {
        final String name;
        final int rc;
        final long value, us;

        Answer(String name, int rc, long value, long us) {
            this.name = name;
            this.rc = rc;
            this.value = value;
            this.us = us;
        }
    }

    String library = "libcdsprpc.so";
    boolean loaded;
    String why;                 // why the library did not load
    Boolean symbol;             // null: not reached
    final Map<Integer, Answer> answers = new TreeMap<>();
    final String text;          // the probe's own lines, kept whole for sharing

    private DspInfo(String text) {
        this.text = text == null ? "" : text;
    }

    static DspInfo parse(String text) {
        DspInfo d = new DspInfo(text);
        for (String raw : d.text.split("\n")) {
            String l = raw.trim();
            if (l.startsWith("library ")) {
                int c = l.indexOf(": ");
                if (c < 0) {
                    continue;
                }
                d.library = l.substring(8, c);
                String rest = l.substring(c + 2);
                d.loaded = rest.equals("loaded");
                d.why = rest.startsWith("not loaded: ") ? rest.substring(12) : d.loaded ? null : rest;
            } else if (l.startsWith("symbol remote_handle_control: ")) {
                d.symbol = l.endsWith(": found");
            } else if (l.startsWith("attr ")) {
                // attr <index> <name>: rc <n> value <unsigned> us <microseconds>
                String[] w = l.split("\\s+");
                if (w.length != 9 || !w[2].endsWith(":") || !w[3].equals("rc") || !w[5].equals("value") || !w[7].equals("us")) {
                    continue;
                }
                try {
                    d.answers.put(Integer.parseInt(w[1]), new Answer(w[2].substring(0, w[2].length() - 1), Integer.parseInt(w[4]),
                            Long.parseLong(w[6]), Long.parseLong(w[8])));
                } catch (NumberFormatException e) {
                    // (a line not of this form is left out)
                }
            }
        }
        return d;
    }

    /** The answer for index i, or null if it was refused or not asked. */
    Long value(int i) {
        Answer a = answers.get(i);
        return a == null || a.rc != 0 ? null : a.value;
    }

    /** Whether the DSP answered anything at all (DOMAIN_SUPPORT, the library's own answer, does not count). */
    boolean answered() {
        for (Map.Entry<Integer, Answer> e : answers.entrySet()) {
            if (e.getKey() != DOMAIN_SUPPORT && e.getValue().rc == 0) {
                return true;
            }
        }
        return false;
    }

    /** The Hexagon generation ("V73") if the architecture answer looks like one, else null (and then the order is not trusted). */
    String generation() {
        Long v = value(ARCH);
        if (v == null) {
            return null;
        }
        int b = (int) (v & 0xff);
        String hex = String.format(Locale.ROOT, "%02x", b);
        if (b < 0x60 || b > 0x99 || !Character.isDigit(hex.charAt(0)) || !Character.isDigit(hex.charAt(1))) {
            return null;
        }
        return "V" + hex;
    }

    /** The refused indexes, "11, 14 (rc 14)", or "" if none was. */
    String refused() {
        StringBuilder s = new StringBuilder();
        java.util.Set<Integer> codes = new java.util.TreeSet<>();
        for (Map.Entry<Integer, Answer> e : answers.entrySet()) {
            if (e.getValue().rc != 0) {
                s.append(s.length() > 0 ? ", " : "").append(e.getKey());
                codes.add(e.getValue().rc);
            }
        }
        if (s.length() == 0) {
            return "";
        }
        StringBuilder c = new StringBuilder();
        for (int code : codes) {
            c.append(c.length() > 0 ? ", " : "").append(code);
        }
        return s + " (rc " + c + ")";
    }

    /** The mean time an answer took, in milliseconds, or -1. */
    double meanMs() {
        long sum = 0;
        int n = 0;
        for (Answer a : answers.values()) {
            sum += a.us;
            n++;
        }
        return n == 0 ? -1 : sum / 1000.0 / n;
    }

    /** One line: what the DSP is, or why there is no answer. */
    String summary() {
        if (!loaded) {
            return "No FastRPC library for this app";
        }
        if (!Boolean.TRUE.equals(symbol)) {
            return "The FastRPC library has no capability query";
        }
        if (!answered()) {
            return "The compute DSP gave no answer";
        }
        String g = generation();
        return g != null ? "Hexagon " + g : "Answers in an unknown order";
    }

    /** The answers as rows of {label, value}, read into words only where the order is trusted. */
    List<String[]> rows() {
        List<String[]> r = new ArrayList<>();
        r.add(new String[] {"FastRPC library", library + (loaded ? ": loaded" : ": not loaded" + (why == null ? "" : " (" + why + ")"))});
        if (!loaded) {
            return r;
        }
        if (!Boolean.TRUE.equals(symbol)) {
            r.add(new String[] {"Capability query", "missing (no remote_handle_control)"});
            return r;
        }
        String g = generation();
        if (g == null) {
            Long v = value(ARCH);
            r.add(new String[] {"Architecture", v == null ? "not answered" : hex(v) + ": not a known Hexagon version, so the answers below are "
                    + "shown as they came"});
            for (Map.Entry<Integer, Answer> e : answers.entrySet()) {
                Answer a = e.getValue();
                r.add(new String[] {"Index " + e.getKey(), a.rc == 0 ? hex(a.value) : "refused (rc " + a.rc + ")"});
            }
            return r;
        }
        r.add(new String[] {"Architecture", "Hexagon " + g + " (" + hex(value(ARCH)) + ")"});
        r.add(new String[] {"Code from apps (unsigned PD)", yesNo(value(UNSIGNED_PD))});
        Long h128 = value(HVX_128), h64 = value(HVX_64);
        String hvx = h128 == null ? "not answered" : h128 + " × 128-byte contexts";
        if (h64 != null && h64 > 0) {
            hvx += ", " + h64 + " × 64-byte";
        }
        r.add(new String[] {"Vector units (HVX)", hvx});
        Long page = value(VTCM_PAGE), count = value(VTCM_COUNT);
        r.add(new String[] {"Tightly coupled memory (VTCM)", page == null ? "not answered" : bytes(page) + (count == null ? "" : " × " + count)});
        Long depth = value(HMX_DEPTH), spatial = value(HMX_SPATIAL);
        r.add(new String[] {"Matrix unit (HMX), as reported", (depth == null ? "-" : depth.toString()) + " depth, " + (spatial == null ? "-"
                : spatial.toString()) + " spatial"});
        r.add(new String[] {"Asynchronous FastRPC", yesNo(value(ASYNC))});
        r.add(new String[] {"Status notification", yesNo(value(STATUS))});
        Long image = value(IMAGE);
        if (image != null) {
            r.add(new String[] {"DSP image", image == 1 ? "compute" : image == 2 ? "compute-lite" : image == 3 ? "audio" : hex(image)});
        }
        Long dom = value(DOMAIN_SUPPORT);
        if (dom != null) {
            r.add(new String[] {"Domain support (the library's own answer)", dom + (dom == 0 ? ", though the DSP answered the rest" : "")});
        }
        String no = refused();
        if (!no.isEmpty()) {
            r.add(new String[] {"Not answered", no});
        }
        double ms = meanMs();
        if (ms >= 0) {
            r.add(new String[] {"Time an answer took", String.format(Locale.ROOT, "%.2f ms on average", ms)});
        }
        return r;
    }

    private static String yesNo(Long v) {
        return v == null ? "not answered" : v == 0 ? "no" : v == 1 ? "yes" : v.toString();
    }

    static String hex(long v) {
        return "0x" + Long.toHexString(v);
    }

    static String bytes(long v) {
        if (v >= (1 << 20) && v % (1 << 20) == 0) {
            return (v >> 20) + " MiB";
        }
        if (v >= 1024 && v % 1024 == 0) {
            return (v >> 10) + " KiB";
        }
        return v + " bytes";
    }
}
