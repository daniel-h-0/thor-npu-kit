package thornpu.app;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Reads what the unlock's scripts write (plain text, exactly as the menu's reports). No Android classes here: the build tests it on the PC.
 * Anything not understood is left out of the pictures; the report itself is always shown as it is.
 */
final class Report {
    private Report() {}

    /** status.sh's lines, key=value. */
    static Map<String, String> keyValues(String text) {
        Map<String, String> m = new LinkedHashMap<>();
        for (String line : lines(text)) {
            int i = line.indexOf('=');
            if (i > 0) {
                m.put(line.substring(0, i).trim(), line.substring(i + 1).trim());
            }
        }
        return m;
    }

    /** A check of this version (4): older ones (up to 3) gave no RESULT line. */
    static boolean currentCheck(String text) {
        List<String> l = lines(text);
        return l.size() > 1 && l.get(0).equals("Thor NPU check 4");
    }

    // A legacy prose-only answer is useful history but never authorizes a new activation, nor does a report with more than one RESULT line
    // (the check prints one; a second could only come from text in a property it quotes).
    static String checkResult(String text) {
        String result = null;
        if (!currentCheck(text) || checkAnswer(text) == null) {
            return "unknown";
        }
        for (String line : lines(text)) {
            if (line.startsWith("RESULT: ")) {
                if (result != null) {
                    return "unknown";
                }
                result = line.substring(8).trim();
            }
        }
        return result == null ? "unknown" : result;
    }

    static boolean canActivate(String report, String checkedBoot, String currentBoot, int exit) {
        if (exit != 0 || currentBoot == null || !currentBoot.matches("[0-9a-f]{8}") || !currentBoot.equals(checkedBoot)) {
            return false;
        }
        String result = checkResult(report);
        return "eligible".equals(result) || "offline".equals(result);
    }

    /** The check's answer (its "ANSWER: " line), or null. */
    static String checkAnswer(String text) {
        String a = null;
        for (String line : lines(text)) {
            if (line.startsWith("ANSWER: ")) {
                a = line.substring(8).trim();
            }
        }
        return a;
    }

    /** The switch-on script's answer: its last "ON: " or "NOT ON: " line, or null. */
    static String onAnswer(String text) {
        String a = null;
        for (String line : lines(text)) {
            if (line.startsWith("ON: ") || line.startsWith("NOT ON: ")) {
                a = line.trim();
            }
        }
        return a;
    }

    /** One line of the frame-generation timings: "60 to 120 fps (2x): 11.5 ms of 16.7 ms a frame, longest 12.7: fast enough". */
    static final class Timing {
        int fromFps, toFps, multiplier;
        double ms, budgetMs, longestMs;
        String verdict;
    }

    /** A place in the tensor unit that gave wrong values: a lane of every 8x8 block of one output channel. Layer from 1, the rest from 0. */
    static final class Place {
        int layer, channel, column, row;
        long times;
    }

    /** The tensor unit at one width. */
    static final class TensorRun {
        static final int REPEAT_UNKNOWN = 0, REPEAT_SAME = 1, REPEAT_VARIED = 2;
        int channels;
        boolean exact;
        long wrong;
        double millions;
        long oneIn;
        int affected = -1, total = -1;
        int repeatStatus;
        String other;   // "not possible ..." or "the test ended by itself ...", when neither exact nor counted
        final List<Place> places = new ArrayList<>();
        final List<String> notes = new ArrayList<>();
    }

    /** The self-test's report. */
    static final class Test {
        static final int VECTOR_NONE = 0, VECTOR_EXACT_ALL = 1, VECTOR_EXACT_DEFAULT = 2, VECTOR_INCOMPLETE = 3, VECTOR_FAULT = 4;

        String frameAnswer, aiAnswer;
        final List<String> vector = new ArrayList<>();
        final List<String> frameNotes = new ArrayList<>();   // "the NPU answers ...", "not tested: ..."
        final List<Timing> timings = new ArrayList<>();
        double db = Double.NaN, againDb = Double.NaN;
        String pictureVerdict, checksum;
        int same = -1, sameOf = -1;
        String qnn;
        final List<TensorRun> tensor = new ArrayList<>();
        boolean picture;

        boolean frameWorks() {
            return frameAnswer != null && frameAnswer.startsWith("WORKS");
        }

        int vectorStatus() {
            if (vector.isEmpty()) {
                return VECTOR_NONE;
            }
            boolean anyExact = false, anyDefault = false, allExact = vector.size() == 3;
            for (String l : vector) {
                if (l.contains("WRONG") || l.startsWith("FAILED:")) {
                    return VECTOR_FAULT;
                }
                if (l.contains("speed: exact")) {
                    anyExact = true;
                    if (l.contains("default")) {
                        anyDefault = true;
                        allExact = false;
                    }
                } else {
                    allExact = false;
                }
            }
            if (allExact) {
                return VECTOR_EXACT_ALL;
            }
            return anyExact && anyDefault ? VECTOR_EXACT_DEFAULT : VECTOR_INCOMPLETE;
        }

        /** The widest run with wrong values, or null. */
        TensorRun worstTensor() {
            TensorRun w = null;
            for (TensorRun r : tensor) {
                if (r.wrong > 0 && (w == null || r.channels > w.channels)) {
                    w = r;
                }
            }
            return w;
        }

        boolean allExact() {
            return tensor.size() == 4 && exactUpTo() == 32;
        }

        int exactUpTo() {
            int n = 0;
            for (TensorRun r : tensor) {
                if (!r.exact || r.channels != n + 8) break;
                n = r.channels;
            }
            return n;
        }

        /** Unit-agnostic summary of all tested tensor widths, including non-monotonic fault patterns and measured repeatability. */
        String tensorSummary() {
            TensorRun worst = worstTensor();
            if (worst == null) {
                return allExact() ? "All 4 tested widths (8 to 32 channels) were exact."
                        : "Not every width could be tested (see the report).";
            }
            List<Integer> exactWidths = new ArrayList<>(), faultWidths = new ArrayList<>();
            for (TensorRun r : tensor) {
                if (r.exact) {
                    exactWidths.add(r.channels);
                } else if (r.wrong > 0) {
                    faultWidths.add(r.channels);
                }
            }
            StringBuilder s = new StringBuilder();
            if (exactWidths.isEmpty()) {
                s.append("Faults at ").append(joinWidths(faultWidths)).append(" channels. ");
            } else {
                s.append("Exact at ").append(joinWidths(exactWidths)).append(" ch; faults at ").append(joinWidths(faultWidths)).append(" ch. ");
            }
            int places = worst.affected >= 0 ? worst.affected : worst.places.size();
            s.append(String.format(Locale.ROOT, "At %d ch: 1 in %,d wrong", worst.channels, worst.oneIn));
            if (worst.total > 0) {
                s.append(String.format(Locale.ROOT, " across %,d of %,d positions", places, worst.total));
            } else if (places > 0) {
                s.append(String.format(Locale.ROOT, " across %,d positions", places));
            }
            if (worst.repeatStatus == TensorRun.REPEAT_SAME) {
                s.append(" (same across repeats)");
            } else if (worst.repeatStatus == TensorRun.REPEAT_VARIED) {
                s.append(" (varied between repeats)");
            }
            return s.append('.').toString();
        }

        private static String joinWidths(List<Integer> w) {
            StringBuilder s = new StringBuilder();
            for (int i = 0; i < w.size(); i++) {
                if (i > 0) {
                    s.append(i + 1 == w.size() ? " and " : ", ");
                }
                s.append(w.get(i));
            }
            return s.toString();
        }
    }

    // Every number group is bounded and well formed (I: fits an int, L: fits a long, D: a decimal), so a match always parses: a report line that is
    // odd is left out, never a crash (the report stays on disk, so a crash would come back at every start)
    private static final String I = "(\\d{1,9})", L = "(\\d{1,18})", D = "(\\d{1,12}(?:\\.\\d{1,9})?)";
    private static final Pattern TIMING = Pattern.compile(
            "^\\s*" + I + " to " + I + " fps \\(" + I + "x\\): " + D + " ms of " + D + " ms a frame, longest " + D + ": (.+)$");
    private static final Pattern DB = Pattern.compile(
            "the generated picture: " + D + " dB from the truth \\(the old frame shown again: " + D + " dB; more is better\\): (\\S+)");
    private static final Pattern SAME = Pattern.compile("the same answer " + I + " times out of " + I + ", checksum (\\w+)");
    private static final Pattern EXACT = Pattern.compile("^\\s*" + I + " channels: exact, all " + D + " million values");
    private static final Pattern WRONG = Pattern.compile("^\\s*" + I + " channels: " + L + " of " + D + " million values WRONG \\(1 in " + L + "\\)");
    private static final Pattern OTHER = Pattern.compile("^\\s*" + I + " channels: (.+)$");
    private static final Pattern PLACE = Pattern.compile(
            "layer " + I + ": channel " + I + ", column " + I + " and row " + I + " of every 8x8 block: " + L + " times");
    private static final Pattern AFFECTED = Pattern.compile(I + " of " + I + " places are affected");

    static Test test(String text) {
        Test t = new Test();
        int section = 0;
        TensorRun run = null;
        for (String line : lines(text)) {
            String s = line.trim();
            if (line.startsWith("1. ")) { section = 1; continue; }
            if (line.startsWith("2. ")) { section = 2; continue; }
            if (line.startsWith("3. ")) { section = 3; continue; }
            if (line.equals("ANSWER")) { section = 4; continue; }
            if (s.contains("thor-npu-test.png")) { t.picture = true; }
            Matcher m;
            switch (section) {
                case 1:
                    if (!s.isEmpty()) { t.vector.add(s); }
                    break;
                case 2:
                    if ((m = TIMING.matcher(line)).find()) {
                        Timing g = new Timing();
                        g.fromFps = Integer.parseInt(m.group(1));
                        g.toFps = Integer.parseInt(m.group(2));
                        g.multiplier = Integer.parseInt(m.group(3));
                        g.ms = Double.parseDouble(m.group(4));
                        g.budgetMs = Double.parseDouble(m.group(5));
                        g.longestMs = Double.parseDouble(m.group(6));
                        g.verdict = m.group(7).trim();
                        t.timings.add(g);
                    } else if ((m = DB.matcher(s)).find()) {
                        t.db = Double.parseDouble(m.group(1));
                        t.againDb = Double.parseDouble(m.group(2));
                        t.pictureVerdict = m.group(3);
                    } else if ((m = SAME.matcher(s)).find()) {
                        t.same = Integer.parseInt(m.group(1));
                        t.sameOf = Integer.parseInt(m.group(2));
                        t.checksum = m.group(3);
                    } else if (!s.isEmpty()) {
                        t.frameNotes.add(s);
                    }
                    break;
                case 3:
                    if (s.startsWith("with the system's own QNN")) {
                        t.qnn = s;
                    } else if ((m = OTHER.matcher(line)).find() && !m.group(1).matches("8|16|24|32")) {
                        run = null; // Unsupported dimensions must never reach a drawing loop.
                    } else if ((m = EXACT.matcher(line)).find()) {
                        run = new TensorRun();
                        run.channels = Integer.parseInt(m.group(1));
                        run.exact = true;
                        run.millions = Double.parseDouble(m.group(2));
                        t.tensor.add(run);
                    } else if ((m = WRONG.matcher(line)).find()) {
                        run = new TensorRun();
                        run.channels = Integer.parseInt(m.group(1));
                        run.wrong = Long.parseLong(m.group(2));
                        run.millions = Double.parseDouble(m.group(3));
                        run.oneIn = Long.parseLong(m.group(4));
                        t.tensor.add(run);
                    } else if ((m = PLACE.matcher(s)).find() && run != null) {
                        Place p = new Place();
                        p.layer = Integer.parseInt(m.group(1));
                        p.channel = Integer.parseInt(m.group(2));
                        p.column = Integer.parseInt(m.group(3));
                        p.row = Integer.parseInt(m.group(4));
                        p.times = Long.parseLong(m.group(5));
                        if (p.layer >= 1 && p.layer <= 3 && p.channel < run.channels && p.column < 8 && p.row < 8) {
                            run.places.add(p);
                        }
                    } else if ((m = AFFECTED.matcher(s)).find() && run != null) {
                        run.affected = Integer.parseInt(m.group(1));
                        run.total = Integer.parseInt(m.group(2));
                    } else if (s.startsWith("repeats: ") && run != null) {
                        run.repeatStatus = s.contains("differed") || s.contains("DIFFERED") ? TensorRun.REPEAT_VARIED
                                : s.contains("same") ? TensorRun.REPEAT_SAME : TensorRun.REPEAT_UNKNOWN;
                    } else if ((m = OTHER.matcher(line)).find() && !line.startsWith("      ")) {
                        run = new TensorRun();
                        run.channels = Integer.parseInt(m.group(1));
                        run.other = m.group(2).trim();
                        t.tensor.add(run);
                    } else if (run != null && !s.isEmpty()) {
                        run.notes.add(s);
                    } else if (!s.isEmpty()) {
                        t.qnn = t.qnn == null ? s : t.qnn + "\n" + s;
                    }
                    break;
                case 4:
                    if (s.startsWith("Frame generation:")) {
                        t.frameAnswer = s.substring(17).trim();
                    } else if (s.startsWith("AI models:")) {
                        t.aiAnswer = s.substring(10).trim();
                    }
                    break;
                default:
                    break;
            }
        }
        return t;
    }

    static List<String> lines(String text) {
        List<String> out = new ArrayList<>();
        if (text == null) {
            return out;
        }
        for (String l : text.replace("\r", "").split("\n", -1)) {
            out.add(l);
        }
        return out;
    }
}
