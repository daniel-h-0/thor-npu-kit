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

    /** A device-tree NPU entry from Check 4: "remoteproc-cdsp@32300000, qcom,kalama-cdsp-pas, status no". */
    static final class DtNode {
        String node, compatible, status;
    }

    /** One remote processor line from Check 4: "3000000.remoteproc-adsp is running, firmware adsp.mdt". */
    static final class Remoteproc {
        String name, state;
    }

    /** Structured fields of a Check 4 report (thor-npu-check.txt); null from {@link #check(String)} if not a valid Check 4 report. */
    static final class Check {
        int version;
        String result, firmware, vendorBuild, kernel, selinux, rootContext;
        String bootloaderState, verifiedBoot;
        String chipMachine, chipSocId, chipRevision, chipSku, nsp, subsetParts;
        final List<DtNode> npuDtNodes = new ArrayList<>();
        String cdspState;
        boolean cdspFirmwarePresent;
        int npuThermalSensors = -1;
        boolean kernelSymbolsOk;
        final List<String> missingKernelSymbols = new ArrayList<>();
        String moduleCrcFit;
        final List<String> mismatchedCrcSymbols = new ArrayList<>();
        Boolean loaderAttached, loaderStartSwitch;
        String modulesEnabled;
        final List<Remoteproc> otherRemoteprocs = new ArrayList<>();
    }

    private static final Pattern CHECK_HEADER = Pattern.compile("^Thor NPU check (\\d{1,3})$");
    private static final Pattern STARTED_AS = Pattern.compile("^\\d+,\\s*([^;]+);\\s*SELinux\\s+(\\S+)");
    private static final Pattern BOOTLOADER = Pattern.compile("^([^,]+),\\s*([^;]+)(?:;.*)?$");
    private static final Pattern CHIP_LINE = Pattern.compile("^([^,]+),\\s*id\\s+([^,]+),\\s*revision\\s+([^,]+),\\s*(.+)$");
    private static final Pattern NSP_SUBSET = Pattern.compile("^nsp\\s+(\\S+),\\s*subset_parts\\s+(\\S+)$");
    private static final Pattern DT_ENTRY = Pattern.compile("^([^,]+),\\s*([^,]+),\\s*status\\s+(\\S+)$");
    private static final Pattern REMOTEPROC = Pattern.compile("^(\\S+)\\s+is\\s+(\\S+)(?:,.*)?$");
    private static final Pattern CRC_SYM = Pattern.compile("\\b([A-Za-z0-9_]+)\\s+\\(");

    /** Parses a Check 4+ report into structured fields, or returns null if incomplete or from an older check. */
    static Check check(String text) {
        if (!currentCheck(text) || checkAnswer(text) == null) {
            return null;
        }
        String res = checkResult(text);
        if (!("eligible".equals(res) || "offline".equals(res) || "running".equals(res)
                || "blocked".equals(res) || "unknown".equals(res))) {
            return null;
        }
        List<String> all = lines(text);
        Matcher hm = CHECK_HEADER.matcher(all.get(0).trim());
        if (!hm.matches()) {
            return null;
        }
        Check c = new Check();
        c.version = Integer.parseInt(hm.group(1));
        c.result = res;
        c.selinux = "unknown";
        c.rootContext = "unknown";
        c.bootloaderState = "unknown";
        c.verifiedBoot = "unknown";
        c.cdspState = "unknown";
        c.moduleCrcFit = "unknown";
        c.modulesEnabled = "unknown";
        for (int idx = 1; idx < all.size(); idx++) {
            String line = all.get(idx).trim();
            int sep = line.indexOf(": ");
            if (sep <= 0) {
                continue;
            }
            String key = line.substring(0, sep);
            String val = line.substring(sep + 2).trim();
            switch (key) {
                case "firmware":
                    c.firmware = val;
                    break;
                case "vendor":
                    c.vendorBuild = val;
                    break;
                case "kernel":
                    c.kernel = val;
                    break;
                case "started as": {
                    Matcher m = STARTED_AS.matcher(val);
                    if (m.find()) {
                        String ctx = m.group(1).trim();
                        if (ctx.contains(":pservice:")) {
                            c.rootContext = "pservice";
                        } else if (ctx.contains(":magisk:")) {
                            c.rootContext = "magisk";
                        } else if (ctx.contains(":su:")) {
                            c.rootContext = "su";
                        } else if (ctx.contains(":init:")) {
                            c.rootContext = "init";
                        } else if (ctx.contains(":shell:")) {
                            c.rootContext = "shell";
                        } else if (!ctx.isEmpty()) {
                            c.rootContext = "other";
                        }
                        String se = m.group(2).trim();
                        c.selinux = "Permissive".equals(se) || "Enforcing".equals(se) ? se : "unknown";
                    }
                    break;
                }
                case "bootloader": {
                    Matcher m = BOOTLOADER.matcher(val);
                    if (m.matches()) {
                        String st = m.group(1).trim().toLowerCase(Locale.ROOT);
                        c.bootloaderState = "locked".equals(st) || "unlocked".equals(st) ? st : "unknown";
                        String vb = m.group(2).trim().toLowerCase(Locale.ROOT);
                        c.verifiedBoot = "green".equals(vb) || "yellow".equals(vb) || "orange".equals(vb) || "red".equals(vb) ? vb : "unknown";
                    }
                    break;
                }
                case "chip": {
                    Matcher m = CHIP_LINE.matcher(val);
                    if (m.matches()) {
                        c.chipMachine = m.group(1).trim();
                        c.chipSocId = m.group(2).trim();
                        c.chipRevision = m.group(3).trim();
                        c.chipSku = m.group(4).trim();
                    }
                    break;
                }
                case "chip's partly good blocks": {
                    Matcher m = NSP_SUBSET.matcher(val);
                    if (m.matches()) {
                        c.nsp = m.group(1).trim();
                        c.subsetParts = m.group(2).trim();
                    }
                    break;
                }
                case "NPU entry": {
                    Matcher m = DT_ENTRY.matcher(val);
                    if (m.matches()) {
                        DtNode n = new DtNode();
                        n.node = m.group(1).trim();
                        n.compatible = m.group(2).trim();
                        n.status = m.group(3).trim();
                        c.npuDtNodes.add(n);
                    }
                    break;
                }
                case "processor": {
                    Matcher m = REMOTEPROC.matcher(val);
                    if (m.matches()) {
                        String rawName = m.group(1).toLowerCase(Locale.ROOT);
                        if (rawName.startsWith("32300000.")) {
                            break;   // cDSP is captured in cdspState
                        }
                        Remoteproc rp = new Remoteproc();
                        if (rawName.contains("spss")) {
                            rp.name = "spss";
                        } else if (rawName.contains("adsp")) {
                            rp.name = "adsp";
                        } else if (rawName.contains("mss") || rawName.contains("modem")) {
                            rp.name = "mss";
                        } else if (rawName.contains("slpi")) {
                            rp.name = "slpi";
                        } else if (rawName.contains("wpss")) {
                            rp.name = "wpss";
                        } else if (rawName.contains("cdsp")) {
                            rp.name = "cdsp";
                        } else {
                            rp.name = "other";
                        }
                        String st = m.group(2).trim().toLowerCase(Locale.ROOT);
                        rp.state = ("running".equals(st) || "offline".equals(st) || "attached".equals(st)
                                || "suspended".equals(st) || "crashed".equals(st)) ? st : "unknown";
                        c.otherRemoteprocs.add(rp);
                    }
                    break;
                }
                case "cDSP state": {
                    String st = val.toLowerCase(Locale.ROOT);
                    c.cdspState = ("absent".equals(st) || "offline".equals(st) || "running".equals(st)
                            || "attached".equals(st) || "suspended".equals(st) || "crashed".equals(st)) ? st : "unknown";
                    break;
                }
                case "NPU firmware":
                    c.cdspFirmwarePresent = !val.isEmpty() && !"missing".equalsIgnoreCase(val);
                    break;
                case "NPU temperature sensors":
                    try {
                        c.npuThermalSensors = Integer.parseInt(val);
                    } catch (NumberFormatException ignored) {
                        c.npuThermalSensors = -1;
                    }
                    break;
                case "kernel functions the unlock calls":
                    if ("all there".equals(val)) {
                        c.kernelSymbolsOk = true;
                    } else if (val.startsWith("missing:")) {
                        c.kernelSymbolsOk = false;
                        for (String sym : val.substring(8).trim().split("\\s+")) {
                            if (sym.matches("[A-Za-z0-9_]+")) {
                                c.missingKernelSymbols.add(sym);
                            }
                        }
                    }
                    break;
                case "the unlock's module fits this kernel":
                    if (val.equals("yes")) {
                        c.moduleCrcFit = "yes";
                    } else if (val.startsWith("no")) {
                        c.moduleCrcFit = "no";
                    } else if (val.startsWith("unknown")) {
                        c.moduleCrcFit = "unknown";
                    }
                    Matcher cm = CRC_SYM.matcher(val);
                    while (cm.find()) {
                        String sym = cm.group(1);
                        if (!c.mismatchedCrcSymbols.contains(sym)) {
                            c.mismatchedCrcSymbols.add(sym);
                        }
                    }
                    break;
                case "NPU loader":
                    if (val.startsWith("attached")) {
                        c.loaderAttached = Boolean.TRUE;
                    } else if (val.startsWith("not attached")) {
                        c.loaderAttached = Boolean.FALSE;
                    }
                    if (val.contains("start switch present")) {
                        c.loaderStartSwitch = Boolean.TRUE;
                    } else if (val.contains("start switch absent")) {
                        c.loaderStartSwitch = Boolean.FALSE;
                    }
                    break;
                case "modules may be loaded":
                    c.modulesEnabled = "yes".equals(val) || "no".equals(val) ? val : "unknown";
                    break;
                default:
                    break;
            }
        }
        return (c.firmware != null && !c.firmware.isEmpty() && c.kernel != null && !c.kernel.isEmpty()) ? c : null;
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
        String bitPattern;   // "and:5,6" or "or:a,b", or null
        String other;   // "not possible ..." or "the test ended by itself ...", when neither exact nor counted
        final List<Place> places = new ArrayList<>();
        final List<String> notes = new ArrayList<>();

        /** Coarse 8-bit residue mask of faulty channel indices (channel % 8), or -1 if no faulty places were reported. */
        int channelMod8Mask() {
            if (places.isEmpty()) {
                return -1;
            }
            int mask = 0;
            for (Place p : places) {
                mask |= (1 << (p.channel & 7));
            }
            return mask;
        }
    }

    /** The self-test's report. */
    static final class Test {
        static final int VECTOR_NONE = 0, VECTOR_EXACT_ALL = 1, VECTOR_EXACT_DEFAULT = 2, VECTOR_INCOMPLETE = 3, VECTOR_FAULT = 4;

        int version;
        String firmware;
        String frameAnswer, aiAnswer;
        final List<String> vector = new ArrayList<>();
        final List<String> frameNotes = new ArrayList<>();   // "the NPU answers ...", "not tested: ..."
        int hvxUnits = -1, vtcmMb = -1;
        boolean frameSkippedNoDll;
        final List<Timing> timings = new ArrayList<>();
        double db = Double.NaN, againDb = Double.NaN;
        String pictureVerdict, checksum;
        int same = -1, sameOf = -1;
        String qnn, systemQnnInterface, systemQnnBuild;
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
    // frame.c when a repeat differs: "D of N repeats gave ANOTHER answer (first, then other)", N repeats after the first run
    private static final Pattern VARIED = Pattern.compile("^\\s*" + I + " of " + I + " repeats gave ANOTHER answer \\((\\w+), then (\\w+)\\)");
    private static final Pattern EXACT = Pattern.compile("^\\s*" + I + " channels: exact, all " + D + " million values");
    private static final Pattern WRONG = Pattern.compile("^\\s*" + I + " channels: " + L + " of " + D + " million values WRONG \\(1 in " + L + "\\)");
    private static final Pattern OTHER = Pattern.compile("^\\s*" + I + " channels: (.+)$");
    private static final Pattern PLACE = Pattern.compile(
            "layer " + I + ": channel " + I + ", column " + I + " and row " + I + " of every 8x8 block: " + L + " times");
    private static final Pattern AFFECTED = Pattern.compile(I + " of " + I + " places are affected");
    private static final Pattern TEST_HEADER = Pattern.compile("^Thor NPU test (\\d{1,3})\\b");
    private static final Pattern TEST_DEVICE_LINE = Pattern.compile("^(?:AYN Thor|Odin2 Portal),\\s*([^,]+),\\s*chip\\b");
    private static final Pattern NPU_ANSWERS = Pattern.compile("the NPU answers: " + I + " vector units, " + I + " MB of fast memory");
    private static final Pattern SYS_QNN = Pattern.compile("with the system's own QNN, interface (\\d+\\.\\d+\\.\\d+),\\s*([A-Za-z0-9._-]+)");
    private static final Pattern BIT_PATTERN = Pattern.compile("every wrong value: bits ([0-7]) and ([0-7]) are both switched (off|on)");

    static Test test(String text) {
        Test t = new Test();
        int section = 0;
        TensorRun run = null;
        for (String line : lines(text)) {
            String s = line.trim();
            if (section == 0) {
                Matcher hm;
                if (t.version == 0 && (hm = TEST_HEADER.matcher(s)).find()) {
                    t.version = Integer.parseInt(hm.group(1));
                } else if (t.firmware == null && (hm = TEST_DEVICE_LINE.matcher(s)).find()) {
                    t.firmware = hm.group(1).trim();
                }
            }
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
                    } else if ((m = VARIED.matcher(s)).find()) {
                        // runs the same as the first, out of every run: the first run's checksum (its picture is the one measured)
                        int differ = Integer.parseInt(m.group(1)), repeats = Integer.parseInt(m.group(2));
                        if (differ >= 1 && differ <= repeats && repeats < 1000) {
                            t.same = repeats + 1 - differ;
                            t.sameOf = repeats + 1;
                            t.checksum = m.group(3);
                        }
                        t.frameNotes.add(s);
                    } else if (!s.isEmpty()) {
                        if ((m = NPU_ANSWERS.matcher(s)).find()) {
                            t.hvxUnits = Integer.parseInt(m.group(1));
                            t.vtcmMb = Integer.parseInt(m.group(2));
                        } else if (s.contains("put your own Lossless.dll")) {
                            t.frameSkippedNoDll = true;
                        }
                        t.frameNotes.add(s);
                    }
                    break;
                case 3:
                    if (s.startsWith("with the system's own QNN")) {
                        t.qnn = s;
                        if ((m = SYS_QNN.matcher(s)).find()) {
                            t.systemQnnInterface = m.group(1);
                            t.systemQnnBuild = m.group(2);
                        }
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
                        if ((m = BIT_PATTERN.matcher(s)).find() && run.bitPattern == null) {
                            run.bitPattern = ("off".equals(m.group(3)) ? "and:" : "or:") + m.group(1) + "," + m.group(2);
                        }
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
