package thornpu.app;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Builds strict, allow-listed, anonymized v1 hardware and benchmark report payloads matching schema/report-v1.schema.json.
 * Plain Java (no Android classes) so build-time PC tests and Python schema validation exercise the exact bytes the app submits.
 */
final class Submission {
    static final int SCHEMA_VERSION = 1;
    static final int BIT_CHECK = 1 << 0;
    static final int BIT_SWITCH_ON = 1 << 1;
    static final int BIT_SELFTEST_VECTOR = 1 << 2;
    static final int BIT_SELFTEST_FRAME = 1 << 3;
    static final int BIT_SELFTEST_TENSOR = 1 << 4;
    static final int BIT_DSP = 1 << 5;
    static final int BIT_QNN = 1 << 6;

    private static final String[] FORBIDDEN = {
        "/data/app/", "/data/user/", "/data/media/", "/data/local/",
        "/sdcard/", "/storage/", "/home/", "/users/", "c:\\",
        "~~", "lossless.dll", "android_id", "serialno", "pserverbinder"
    };

    private static final Pattern HEX_COMMIT = Pattern.compile("^([0-9a-f]{7,40})\\b");
    private static final Pattern VEC_EXACT = Pattern.compile(
            "^at the (highest|high|normal|default)(?: \\([^)]+\\))? speed: exact, all (\\d{1,6}) answers(?: \\(([0-9]+(?:\\.[0-9]+)?) million values\\))?");
    private static final Pattern VEC_WRONG = Pattern.compile(
            "^at the (highest|high|normal|default)(?: \\([^)]+\\))? speed: (\\d{1,6}) of (\\d{1,6}) pictures WRONG(, in the same way every time)?");
    private static final Pattern VEC_FAIL = Pattern.compile(
            "^FAILED:.*at the (highest|high|normal|default)(?: \\([^)]+\\))? speed");

    private Submission() {}

    static final class Meta {
        final String kitVersion, kitCommitRaw, engineRevision, source;
        final boolean qnnBundled;

        Meta(String kitVersion, String kitCommitRaw, boolean qnnBundled, String engineRevision, String source) {
            this.kitVersion = kitVersion;
            this.kitCommitRaw = kitCommitRaw;
            this.qnnBundled = qnnBundled;
            this.engineRevision = engineRevision;
            this.source = source;
        }
    }

    static final class DeviceFacts {
        final String manufacturer, model, socManufacturer, socModel, board, hardware, androidRelease;
        final int sdkInt;
        final String soc0Machine, soc0Id, soc0Revision;
        final String fastrpcCdsp, fastrpcAdsprpc, libcdsprpcListed;

        DeviceFacts(String manufacturer, String model, String socManufacturer, String socModel, String board, String hardware,
                    String androidRelease, int sdkInt, String soc0Machine, String soc0Id, String soc0Revision,
                    String fastrpcCdsp, String fastrpcAdsprpc, String libcdsprpcListed) {
            this.manufacturer = manufacturer;
            this.model = model;
            this.socManufacturer = socManufacturer;
            this.socModel = socModel;
            this.board = board;
            this.hardware = hardware;
            this.androidRelease = androidRelease;
            this.sdkInt = sdkInt;
            this.soc0Machine = soc0Machine;
            this.soc0Id = soc0Id;
            this.soc0Revision = soc0Revision;
            this.fastrpcCdsp = fastrpcCdsp;
            this.fastrpcAdsprpc = fastrpcAdsprpc;
            this.libcdsprpcListed = libcdsprpcListed;
        }
    }

    static final class Bundle {
        final String compactJson, prettyJson, firmwareKey, contentHash, deviceClass;
        final int sectionMask;
        final boolean thor, hasCheck, hasSwitchOn, hasSelftest, hasLsfg, hasTensor, hasDsp, hasQnn;
        final boolean selftestStale, qnnStale;
        final int qnnOk, qnnOf;

        Bundle(String compactJson, String prettyJson, String firmwareKey, String contentHash, String deviceClass, int sectionMask,
               boolean thor, boolean hasCheck, boolean hasSwitchOn, boolean hasSelftest, boolean hasLsfg, boolean hasTensor,
               boolean hasDsp, boolean hasQnn, boolean selftestStale, boolean qnnStale, int qnnOk, int qnnOf) {
            this.compactJson = compactJson;
            this.prettyJson = prettyJson;
            this.firmwareKey = firmwareKey;
            this.contentHash = contentHash;
            this.deviceClass = deviceClass;
            this.sectionMask = sectionMask;
            this.thor = thor;
            this.hasCheck = hasCheck;
            this.hasSwitchOn = hasSwitchOn;
            this.hasSelftest = hasSelftest;
            this.hasLsfg = hasLsfg;
            this.hasTensor = hasTensor;
            this.hasDsp = hasDsp;
            this.hasQnn = hasQnn;
            this.selftestStale = selftestStale;
            this.qnnStale = qnnStale;
            this.qnnOk = qnnOk;
            this.qnnOf = qnnOf;
        }

        boolean canSubmit() {
            return thor ? (hasCheck || hasSelftest || hasDsp || hasQnn) : true;
        }
    }

    /**
     * Builds the anonymized report bundle from whatever completed measurements are currently on hand.
     * On non-Thor devices, Thor-only root sections are always omitted even if text is supplied.
     * Pre-OTA selftest/QNN reports whose firmware disagrees with Check 4 are excluded and flagged stale.
     */
    static Bundle build(Meta meta, DeviceFacts dev, String checkText, String onText, Boolean moduleLoaded,
                        String testText, DspInfo dsp, QnnCheck qnn, String qnnFirmware) {
        boolean thor = Device.isThor(dev.manufacturer, dev.model);
        String deviceClass = Device.deviceClass(dev.manufacturer, dev.model);

        String commit = "0000000";
        boolean modified = false;
        if (meta.kitCommitRaw != null) {
            Matcher m = HEX_COMMIT.matcher(meta.kitCommitRaw.trim().toLowerCase(Locale.ROOT));
            if (m.find()) {
                commit = m.group(1);
                modified = meta.kitCommitRaw.trim().length() > commit.length();
            }
        }
        String engRev = cleanHex(meta.engineRevision, 7, 40, "0000000");
        String kitVer = cleanPattern(meta.kitVersion, "^[0-9]+\\.[0-9]+\\.[0-9]+(?:-[A-Za-z0-9._-]+)?$", 32);
        if (kitVer == null) {
            kitVer = "0.0.0";
        }

        Map<String, Object> root = new LinkedHashMap<>();
        root.put("schema_version", SCHEMA_VERSION);

        Map<String, Object> metaMap = new LinkedHashMap<>();
        metaMap.put("kit_version", kitVer);
        metaMap.put("kit_commit", commit);
        metaMap.put("modified_build", modified);
        metaMap.put("qnn_bundled", meta.qnnBundled);
        metaMap.put("engine_revision", engRev);
        metaMap.put("device_class", deviceClass);
        metaMap.put("source", "script".equals(meta.source) ? "script" : "app");
        root.put("meta", metaMap);

        Map<String, Object> devMap = new LinkedHashMap<>();
        String mfg = nonEmpty(cleanText(dev.manufacturer, 64, false), "unknown");
        String mdl = nonEmpty(cleanText(dev.model, 64, false), "unknown");
        devMap.put("manufacturer", mfg);
        devMap.put("model", mdl);
        devMap.put("soc_manufacturer", cleanText(dev.socManufacturer, 64, false));
        devMap.put("soc_model", cleanText(dev.socModel, 64, false));
        devMap.put("board", cleanText(dev.board, 64, false));
        devMap.put("hardware", cleanText(dev.hardware, 64, false));
        devMap.put("android_release", nonEmpty(cleanPattern(dev.androidRelease, "^[A-Za-z0-9 ._+-]+$", 32), "unknown"));
        int sdk = Math.max(31, Math.min(99, dev.sdkInt));
        devMap.put("sdk_int", sdk);
        String sm = cleanPattern(dev.soc0Machine, "^[A-Za-z0-9 ._+-]+$", 64);
        String si = cleanPattern(dev.soc0Id, "^[A-Za-z0-9 ._+-]+$", 32);
        String sr = cleanPattern(dev.soc0Revision, "^[A-Za-z0-9 ._+-]+$", 32);
        if (sm == null && si == null && sr == null) {
            devMap.put("soc0", null);
        } else {
            Map<String, Object> soc0 = new LinkedHashMap<>();
            soc0.put("machine", sm);
            soc0.put("soc_id", si);
            soc0.put("revision", sr);
            devMap.put("soc0", soc0);
        }
        devMap.put("fastrpc_cdsp_node", nodeEnum(dev.fastrpcCdsp));
        devMap.put("fastrpc_adsprpc_node", nodeEnum(dev.fastrpcAdsprpc));
        devMap.put("libcdsprpc_listed", libEnum(dev.libcdsprpcListed));
        root.put("device", devMap);

        int mask = 0;
        boolean hasCheck = false, hasSwitchOn = false, hasSelftest = false, hasLsfg = false, hasTensor = false, hasDsp = false, hasQnn = false;
        boolean selftestStale = false, qnnStale = false;
        int qnnOk = 0, qnnOf = 0;
        String checkFirmware = null;

        if (thor) {
            Report.Check chk = Report.check(checkText);
            if (chk != null) {
                Map<String, Object> cm = buildCheck(chk);
                if (cm != null) {
                    root.put("check", cm);
                    checkFirmware = (String) cm.get("firmware");
                    hasCheck = true;
                    mask |= BIT_CHECK;
                }
            }

            Map<String, Object> sw = buildSwitchOn(onText, moduleLoaded);
            if (sw != null) {
                root.put("switch_on", sw);
                hasSwitchOn = true;
                mask |= BIT_SWITCH_ON;
            }

            if (testText != null && !testText.trim().isEmpty()) {
                Report.Test t = Report.test(testText);
                boolean hasAnyTest = !t.vector.isEmpty() || t.frameAnswer != null || !t.timings.isEmpty() || !t.tensor.isEmpty();
                if (hasAnyTest) {
                    String tfw = cleanPattern(t.firmware, "^[A-Za-z0-9 ._:/+-]+$", 128);
                    boolean stale = checkFirmware != null && tfw != null && !checkFirmware.equals(tfw);
                    if (stale) {
                        selftestStale = true;
                    } else {
                        Boolean fwMatch = (checkFirmware != null && tfw != null) ? Boolean.valueOf(checkFirmware.equals(tfw)) : null;
                        Map<String, Object> st = buildSelftest(t, fwMatch);
                        root.put("selftest", st);
                        hasSelftest = true;
                        @SuppressWarnings("unchecked")
                        Map<String, Object> vec = (Map<String, Object>) st.get("vector");
                        if (!"not_run".equals(vec.get("status"))) {
                            mask |= BIT_SELFTEST_VECTOR;
                        }
                        @SuppressWarnings("unchecked")
                        Map<String, Object> fr = (Map<String, Object>) st.get("frame");
                        String fs = (String) fr.get("status");
                        if ("works".equals(fs) || "fault".equals(fs) || "incomplete".equals(fs)) {
                            hasLsfg = true;
                            mask |= BIT_SELFTEST_FRAME;
                        }
                        @SuppressWarnings("unchecked")
                        Map<String, Object> ten = (Map<String, Object>) st.get("tensor");
                        if (!"not_run".equals(ten.get("status"))) {
                            hasTensor = true;
                            mask |= BIT_SELFTEST_TENSOR;
                        }
                    }
                }
            }

            if (qnn != null && qnn.of > 0) {
                String qfw = cleanPattern(qnnFirmware, "^[A-Za-z0-9 ._:/+-]+$", 128);
                boolean stale = checkFirmware != null && qfw != null && !checkFirmware.equals(qfw);
                if (stale) {
                    qnnStale = true;
                } else {
                    Boolean fwMatch = (checkFirmware != null && qfw != null) ? Boolean.valueOf(checkFirmware.equals(qfw)) : null;
                    Map<String, Object> qm = buildQnn(qnn, fwMatch);
                    if (qm != null) {
                        root.put("qnn_upscalers", qm);
                        hasQnn = true;
                        qnnOk = ((Integer) qm.get("ok")).intValue();
                        qnnOf = ((Integer) qm.get("of")).intValue();
                        mask |= BIT_QNN;
                    }
                }
            }
        }

        if (dsp != null) {
            root.put("dsp", buildDsp(dsp));
            hasDsp = true;
            mask |= BIT_DSP;
        }

        String fwKey = checkFirmware != null ? deviceClass + ":" + checkFirmware : deviceClass + ":" + mfg + ":" + mdl + ":api" + sdk;
        String compact = Json.stringify(root, false);
        String pretty = Json.stringify(root, true);
        String hash = sha256Hex(compact);
        return new Bundle(compact, pretty, fwKey, hash, deviceClass, mask, thor, hasCheck, hasSwitchOn, hasSelftest, hasLsfg, hasTensor,
                hasDsp, hasQnn, selftestStale, qnnStale, qnnOk, qnnOf);
    }

    private static Map<String, Object> buildCheck(Report.Check c) {
        String fw = cleanPattern(c.firmware, "^[A-Za-z0-9 ._:/+-]+$", 128);
        String kernelRaw = c.kernel == null ? null : c.kernel.replaceFirst("-g[0-9a-f]{6,40}$", "");
        String kernel = cleanPattern(kernelRaw, "^[A-Za-z0-9 ._+-]+$", 96);
        if (fw == null || kernel == null) {
            return null;
        }
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("version", Math.max(4, Math.min(99, c.version)));
        m.put("result", c.result);
        m.put("firmware", fw);
        m.put("vendor_build", cleanPattern(c.vendorBuild, "^[A-Za-z0-9 ._:/+-]+$", 160));
        m.put("kernel", kernel);
        m.put("selinux", c.selinux);
        m.put("root_context", c.rootContext);
        m.put("bootloader_state", c.bootloaderState);
        m.put("verified_boot", c.verifiedBoot);
        m.put("chip_machine", cleanPattern(c.chipMachine, "^[A-Za-z0-9 ._+-]+$", 64));
        m.put("chip_soc_id", cleanPattern(c.chipSocId, "^[A-Za-z0-9 ._+-]+$", 32));
        m.put("chip_revision", cleanPattern(c.chipRevision, "^[A-Za-z0-9 ._+-]+$", 32));
        m.put("chip_sku", cleanPattern(c.chipSku, "^[A-Za-z0-9 ._+-]+$", 64));
        m.put("nsp", cleanPattern(c.nsp, "^[A-Za-z0-9xX._-]+$", 32));
        m.put("subset_parts", cleanPattern(c.subsetParts, "^[A-Za-z0-9xX._-]+$", 32));
        List<Object> dt = new ArrayList<>();
        for (Report.DtNode n : c.npuDtNodes) {
            if (dt.size() >= 4) {
                break;
            }
            String node = cleanPatternAllowAt(n.node, "^[A-Za-z0-9._@+-]+$", 64);
            String st = cleanPattern(n.status, "^[A-Za-z0-9._-]+$", 32);
            if (node != null && st != null) {
                Map<String, Object> dm = new LinkedHashMap<>();
                dm.put("node", node);
                dm.put("compatible", cleanPattern(n.compatible, "^[A-Za-z0-9,._+-]+$", 64));
                dm.put("status", st);
                dt.add(dm);
            }
        }
        m.put("npu_dt_nodes", dt);
        m.put("cdsp_state", c.cdspState);
        m.put("cdsp_firmware_present", c.cdspFirmwarePresent);
        m.put("npu_thermal_sensors", c.npuThermalSensors >= 0 && c.npuThermalSensors <= 64 ? Integer.valueOf(c.npuThermalSensors) : null);
        m.put("kernel_symbols_ok", c.kernelSymbolsOk);
        List<Object> miss = new ArrayList<>();
        for (String sym : c.missingKernelSymbols) {
            if (miss.size() < 8 && sym.matches("^[A-Za-z0-9_]{1,64}$")) {
                miss.add(sym);
            }
        }
        m.put("missing_kernel_symbols", miss);
        m.put("module_crc_fit", c.moduleCrcFit);
        List<Object> mism = new ArrayList<>();
        for (String sym : c.mismatchedCrcSymbols) {
            if (mism.size() < 8 && sym.matches("^[A-Za-z0-9_]{1,64}$")) {
                mism.add(sym);
            }
        }
        m.put("mismatched_crc_symbols", mism);
        m.put("loader_attached", c.loaderAttached);
        m.put("loader_start_switch", c.loaderStartSwitch);
        m.put("modules_enabled", c.modulesEnabled);
        List<Object> rps = new ArrayList<>();
        for (Report.Remoteproc rp : c.otherRemoteprocs) {
            if (rps.size() >= 12) {
                break;
            }
            Map<String, Object> rm = new LinkedHashMap<>();
            rm.put("name", rp.name);
            rm.put("state", rp.state);
            rps.add(rm);
        }
        m.put("other_remoteprocs", rps);
        return m;
    }

    private static Map<String, Object> buildSwitchOn(String onText, Boolean moduleLoaded) {
        String ans = Report.onAnswer(onText);
        if (ans == null) {
            return null;
        }
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("status", ans.startsWith("ON:") ? "on" : ans.startsWith("NOT ON:") ? "not_on" : "not_run");
        m.put("loaded_module", moduleLoaded);
        return m;
    }

    private static Map<String, Object> buildSelftest(Report.Test t, Boolean fwMatch) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("version", Math.max(4, Math.min(99, t.version == 0 ? 4 : t.version)));
        m.put("firmware_matches_check", fwMatch);

        // 1. Vector
        Map<String, Object> vec = new LinkedHashMap<>();
        int vs = t.vectorStatus();
        vec.put("status", vs == Report.Test.VECTOR_EXACT_ALL ? "exact_all"
                : vs == Report.Test.VECTOR_EXACT_DEFAULT ? "exact_default"
                : vs == Report.Test.VECTOR_FAULT ? "fault"
                : vs == Report.Test.VECTOR_INCOMPLETE ? "incomplete" : "not_run");
        List<Object> corners = new ArrayList<>();
        for (String line : t.vector) {
            if (corners.size() >= 4) {
                break;
            }
            Matcher mm;
            if ((mm = VEC_EXACT.matcher(line)).find()) {
                Map<String, Object> c = new LinkedHashMap<>();
                c.put("speed", mm.group(1));
                c.put("status", "exact");
                c.put("answers", Integer.parseInt(mm.group(2)));
                c.put("millions", mm.group(3) != null ? finite(Double.parseDouble(mm.group(3)), 0, 100000) : null);
                corners.add(c);
            } else if ((mm = VEC_WRONG.matcher(line)).find()) {
                Map<String, Object> c = new LinkedHashMap<>();
                c.put("speed", mm.group(1));
                c.put("status", "wrong");
                c.put("wrong_pictures", Integer.parseInt(mm.group(2)));
                c.put("same_every_time", mm.group(4) != null);
                corners.add(c);
            } else if ((mm = VEC_FAIL.matcher(line)).find()) {
                Map<String, Object> c = new LinkedHashMap<>();
                c.put("speed", mm.group(1));
                c.put("status", "failed");
                corners.add(c);
            }
        }
        vec.put("corners", corners);
        m.put("vector", vec);

        // 2. Frame generation (LSFG)
        Map<String, Object> fr = new LinkedHashMap<>();
        String fStatus;
        if (t.frameSkippedNoDll && t.timings.isEmpty() && Double.isNaN(t.db)) {
            fStatus = "skipped_no_dll";
        } else if (t.frameWorks()) {
            fStatus = "works";
        } else if (t.frameAnswer != null && t.frameAnswer.startsWith("does NOT")) {
            fStatus = "fault";
        } else if (t.frameAnswer != null || !t.timings.isEmpty()) {
            fStatus = "incomplete";
        } else {
            fStatus = "not_run";
        }
        fr.put("status", fStatus);
        fr.put("hvx_units", t.hvxUnits >= 0 && t.hvxUnits <= 64 ? Integer.valueOf(t.hvxUnits) : null);
        fr.put("vtcm_mb", t.vtcmMb >= 0 && t.vtcmMb <= 1024 ? Integer.valueOf(t.vtcmMb) : null);
        List<Object> timings = new ArrayList<>();
        java.util.Set<Integer> seenMult = new java.util.HashSet<>();
        for (Report.Timing g : t.timings) {
            if ((g.multiplier != 2 && g.multiplier != 3 && g.multiplier != 4) || !seenMult.add(g.multiplier)) {
                continue;
            }
            Double ms = finite(g.ms, 0, 5000), bud = finite(g.budgetMs, 0, 5000), lng = finite(g.longestMs, 0, 5000);
            if (ms == null || bud == null || lng == null || g.fromFps < 1 || g.fromFps > 240 || g.toFps < 1 || g.toFps > 480) {
                continue;
            }
            Map<String, Object> tm = new LinkedHashMap<>();
            tm.put("multiplier", g.multiplier);
            tm.put("from_fps", g.fromFps);
            tm.put("to_fps", g.toFps);
            tm.put("mean_ms", ms);
            tm.put("budget_ms", bud);
            tm.put("longest_ms", lng);
            tm.put("verdict", g.verdict != null && g.verdict.startsWith("fast enough") ? "fast_enough"
                    : g.verdict != null && g.verdict.startsWith("too slow") ? "too_slow" : "other");
            timings.add(tm);
        }
        fr.put("timings", timings);
        fr.put("psnr_db", finite(t.db, 0, 120));
        fr.put("repeat_baseline_db", finite(t.againDb, 0, 120));
        fr.put("picture_verdict", "good".equalsIgnoreCase(t.pictureVerdict) ? "good"
                : "bad".equalsIgnoreCase(t.pictureVerdict) ? "bad" : null);
        if (t.same >= 0 && t.sameOf >= t.same && t.sameOf <= 1000) {
            fr.put("repeats_same", t.same);
            fr.put("repeats_total", t.sameOf);
        } else {
            fr.put("repeats_same", null);
            fr.put("repeats_total", null);
        }
        fr.put("motion_checksum", t.checksum != null && t.checksum.toLowerCase(Locale.ROOT).matches("^[0-9a-f]{8}$")
                ? t.checksum.toLowerCase(Locale.ROOT) : null);
        m.put("frame", fr);

        // 3. Tensor unit (coarser summary: NO exact die coordinates)
        Map<String, Object> ten = new LinkedHashMap<>();
        String tStatus = t.tensor.isEmpty() ? "not_run"
                : t.worstTensor() != null ? "fault"
                : t.allExact() ? "exact" : "partial";
        ten.put("status", tStatus);
        ten.put("system_qnn_interface", cleanPattern(t.systemQnnInterface, "^[0-9]+\\.[0-9]+\\.[0-9]+$", 32));
        ten.put("system_qnn_build", cleanPattern(t.systemQnnBuild, "^[A-Za-z0-9._-]+$", 64));
        List<Object> widths = new ArrayList<>();
        java.util.Set<Integer> seenCh = new java.util.HashSet<>();
        for (Report.TensorRun r : t.tensor) {
            if ((r.channels != 8 && r.channels != 16 && r.channels != 24 && r.channels != 32) || !seenCh.add(r.channels)) {
                continue;
            }
            Map<String, Object> wm = new LinkedHashMap<>();
            wm.put("channels", r.channels);
            if (r.exact) {
                wm.put("status", "exact");
                wm.put("checked_millions", finite(r.millions, 0, 10000));
            } else if (r.wrong > 0) {
                wm.put("status", "wrong");
                wm.put("checked_millions", finite(r.millions, 0, 10000));
                wm.put("wrong_count", r.wrong);
                wm.put("one_in", r.oneIn >= 1 ? Long.valueOf(r.oneIn) : null);
                wm.put("affected_places", r.affected >= 0 && r.affected <= 100000 ? Integer.valueOf(r.affected) : null);
                wm.put("total_places", r.total >= 0 && r.total <= 100000 ? Integer.valueOf(r.total) : null);
                wm.put("repeat_status", r.repeatStatus == Report.TensorRun.REPEAT_SAME ? "same"
                        : r.repeatStatus == Report.TensorRun.REPEAT_VARIED ? "varied" : "unknown");
                int modMask = r.channelMod8Mask();
                wm.put("channel_mod8_mask", modMask >= 0 ? Integer.valueOf(modMask) : null);
                wm.put("bit_pattern", cleanPattern(r.bitPattern, "^(and|or):[0-7],[0-7]$", 16));
            } else {
                wm.put("status", r.other != null && r.other.contains("ended by itself") ? "crashed" : "failed");
            }
            widths.add(wm);
        }
        ten.put("widths", widths);
        m.put("tensor", ten);
        return m;
    }

    private static Map<String, Object> buildDsp(DspInfo d) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("library_loaded", d.loaded);
        m.put("symbol_found", d.symbol);
        m.put("answered", d.answered());
        String gen = d.generation();
        m.put("generation", gen != null && gen.matches("^V[6-9][0-9]$") ? gen : null);
        m.put("arch_ver", u32(d.value(DspInfo.ARCH)));
        m.put("unsigned_pd", u32(d.value(DspInfo.UNSIGNED_PD)));
        m.put("hvx_64b", u32(d.value(DspInfo.HVX_64)));
        m.put("hvx_128b", u32(d.value(DspInfo.HVX_128)));
        m.put("vtcm_page_bytes", u32(d.value(DspInfo.VTCM_PAGE)));
        m.put("vtcm_count", u32(d.value(DspInfo.VTCM_COUNT)));
        m.put("hmx_depth", u32(d.value(DspInfo.HMX_DEPTH)));
        m.put("hmx_spatial", u32(d.value(DspInfo.HMX_SPATIAL)));
        m.put("async_fastrpc", u32(d.value(DspInfo.ASYNC)));
        m.put("status_notification", u32(d.value(DspInfo.STATUS)));
        m.put("dsp_image", u32(d.value(DspInfo.IMAGE)));
        m.put("domain_support", u32(d.value(DspInfo.DOMAIN_SUPPORT)));
        List<Object> refused = new ArrayList<>();
        for (Map.Entry<Integer, DspInfo.Answer> e : d.answers.entrySet()) {
            if (e.getValue().rc != 0 && e.getKey() >= 0 && e.getKey() <= 64 && refused.size() < 16) {
                refused.add(e.getKey());
            }
        }
        m.put("refused_attrs", refused);
        double mean = d.meanMs();
        m.put("mean_query_ms", mean >= 0 ? finite(Math.round(mean * 100.0) / 100.0, 0, 60000) : null);
        return m;
    }

    private static Map<String, Object> buildQnn(QnnCheck q, Boolean fwMatch) {
        List<Object> nets = new ArrayList<>();
        int ok = 0;
        for (QnnCheck.Entry e : q.entries()) {
            if (Nets.of(e.id) == null) {
                continue;   // strict allow-list: only shipped benchmark networks
            }
            Map<String, Object> nm = new LinkedHashMap<>();
            nm.put("id", e.id);
            String st = e.status == QnnCheck.Entry.OK ? "ok"
                    : e.status == QnnCheck.Entry.FAILED ? "failed"
                    : e.status == QnnCheck.Entry.REFUSED ? "refused" : "not_tested";
            if ("ok".equals(st)) {
                ok++;
            }
            nm.put("status", st);
            nm.put("prepare_ms", finite(e.prepareMs, 0, 600000));
            nm.put("exec_mean_ms", finite(e.execMeanMs, 0, 10000));
            nm.put("exec_longest_ms", finite(e.execLongestMs, 0, 10000));
            nm.put("copy_in_ms", finite(e.copyInMs, 0, 10000));
            nm.put("copy_out_ms", finite(e.copyOutMs, 0, 10000));
            nm.put("whole_run_ms", finite(e.wholeRunMs, 0, 10000));
            nm.put("psnr_npu_db", finite(e.psnrNpuDb, 0, 120));
            nm.put("psnr_ref_db", finite(e.psnrRefDb, 0, 120));
            nm.put("psnr_bilinear_db", finite(e.psnrBilinearDb, 0, 120));
            nm.put("pct_over_1_from_ref", finite(e.pctOver1FromRef, 0, 100));
            nm.put("largest_layer_diff", e.largestDiff >= 0 && e.largestDiff <= 255 ? Integer.valueOf(e.largestDiff) : null);
            nm.put("repeats_differ", (e.status == QnnCheck.Entry.OK || e.status == QnnCheck.Entry.FAILED)
                    ? Boolean.valueOf(e.repeatsDiffer) : null);
            nets.add(nm);
        }
        if (nets.isEmpty()) {
            return null;
        }
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("qnn_interface", cleanPattern(q.qnnInterface, "^2\\.[0-9]+$", 32));
        m.put("qnn_build", cleanPattern(q.qnnBuild, "^[A-Za-z0-9._-]+$", 64));
        m.put("firmware_matches_check", fwMatch);
        m.put("ok", ok);
        m.put("of", nets.size());
        m.put("networks", nets);
        return m;
    }

    // ---- Wire envelope, one-way dedup key, and SHA-256 Proof-of-Work

    /** One-way client dedup key derived from Android's app-signing-key-scoped ANDROID_ID (raw ID is never transmitted). */
    static String clientDedupKey(String androidId) {
        if (androidId == null || androidId.trim().isEmpty()) {
            throw new IllegalArgumentException("empty androidId");
        }
        return sha256Hex("thor-npu-kit:dedup:v1:" + androidId.trim());
    }

    /** Solves SHA-256(challengeToken + ":" + hexNonce) having at least {@code bits} leading zero bits. */
    static String solvePow(String challengeToken, int bits) {
        if (challengeToken == null || challengeToken.isEmpty() || bits < 0 || bits > 28) {
            throw new IllegalArgumentException("invalid challenge parameters");
        }
        MessageDigest md = sha256();
        byte[] prefix = (challengeToken + ":").getBytes(StandardCharsets.UTF_8);
        for (long n = 0; n < (1L << 32); n++) {
            String nonce = Long.toHexString(n);
            md.reset();
            md.update(prefix);
            md.update(nonce.getBytes(StandardCharsets.US_ASCII));
            if (hasLeadingZeroBits(md.digest(), bits)) {
                return nonce;
            }
        }
        throw new IllegalStateException("PoW search exhausted");
    }

    static boolean verifyPow(String challengeToken, String nonce, int bits) {
        if (challengeToken == null || nonce == null || !nonce.matches("^[0-9a-f]{1,16}$") || bits < 0 || bits > 28) {
            return false;
        }
        MessageDigest md = sha256();
        md.update((challengeToken + ":" + nonce).getBytes(StandardCharsets.UTF_8));
        return hasLeadingZeroBits(md.digest(), bits);
    }

    static boolean hasLeadingZeroBits(byte[] digest, int bits) {
        int full = bits / 8;
        int rem = bits % 8;
        for (int i = 0; i < full; i++) {
            if (digest[i] != 0) {
                return false;
            }
        }
        if (rem > 0) {
            int mask = 0xff & (0xff << (8 - rem));
            if ((digest[full] & mask) != 0) {
                return false;
            }
        }
        return true;
    }

    /** Wraps the verified report JSON in the intake wire envelope. */
    static String envelopeJson(String challengeToken, String powNonce, String clientDedupKey, Bundle bundle) {
        return "{\"challenge_token\":" + Json.quote(challengeToken)
                + ",\"pow_nonce\":" + Json.quote(powNonce)
                + ",\"client_dedup_key\":" + Json.quote(clientDedupKey)
                + ",\"report\":" + bundle.compactJson + "}";
    }

    // ---- sanitization helpers

    private static boolean hasPrivacyLeak(String s, boolean allowAt) {
        for (int i = 0; i < s.length(); i++) {
            char ch = s.charAt(i);
            if (ch < 32 || ch == 127) {
                return true;
            }
            if (!allowAt && ch == '@') {
                return true;
            }
        }
        String low = s.toLowerCase(Locale.ROOT);
        for (String bad : FORBIDDEN) {
            if (low.contains(bad)) {
                return true;
            }
        }
        return false;
    }

    private static String cleanText(String s, int maxLen, boolean allowAt) {
        if (s == null) {
            return null;
        }
        String t = s.trim();
        if (t.isEmpty() || "unknown".equalsIgnoreCase(t) || "(not given)".equals(t)) {
            return null;
        }
        if (hasPrivacyLeak(t, allowAt)) {
            return null;
        }
        StringBuilder b = new StringBuilder();
        for (int i = 0; i < t.length() && b.length() < maxLen; i++) {
            char ch = t.charAt(i);
            if ((ch >= 'A' && ch <= 'Z') || (ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9')
                    || ch == ' ' || ch == '.' || ch == '_' || ch == '+' || ch == '(' || ch == ')' || ch == '/' || ch == '-') {
                b.append(ch);
            }
        }
        String out = b.toString().trim();
        return out.isEmpty() || hasPrivacyLeak(out, allowAt) ? null : out;
    }

    private static String cleanPattern(String s, String pattern, int maxLen) {
        return cleanPatternInternal(s, pattern, maxLen, false);
    }

    private static String cleanPatternAllowAt(String s, String pattern, int maxLen) {
        return cleanPatternInternal(s, pattern, maxLen, true);
    }

    private static String cleanPatternInternal(String s, String pattern, int maxLen, boolean allowAt) {
        if (s == null) {
            return null;
        }
        String t = s.trim();
        if (t.isEmpty() || t.length() > maxLen || hasPrivacyLeak(t, allowAt)) {
            return null;
        }
        return t.matches(pattern) ? t : null;
    }

    private static String cleanHex(String s, int minLen, int maxLen, String fallback) {
        if (s == null) {
            return fallback;
        }
        String t = s.trim().toLowerCase(Locale.ROOT);
        if (t.length() > maxLen) {
            t = t.substring(0, maxLen);
        }
        return t.length() >= minLen && t.matches("^[0-9a-f]+$") ? t : fallback;
    }

    private static String nonEmpty(String s, String fallback) {
        return s == null || s.isEmpty() ? fallback : s;
    }

    private static String nodeEnum(String s) {
        if (s == null) {
            return "other";
        }
        if (s.equals("not_there") || s.contains("not there")) {
            return "not_there";
        }
        if (s.equals("hidden") || s.contains("hidden")) {
            return "hidden";
        }
        if (s.equals("there") || s.endsWith(" there")) {
            return "there";
        }
        return "other";
    }

    private static String libEnum(String s) {
        if (s == null) {
            return "unreadable";
        }
        if (s.equals("listed") || s.startsWith("listed")) {
            return "listed";
        }
        if (s.equals("not_listed") || s.startsWith("not in")) {
            return "not_listed";
        }
        return "unreadable";
    }

    private static Double finite(double v, double min, double max) {
        if (!Double.isFinite(v) || v < min || v > max) {
            return null;
        }
        return Double.valueOf(v);
    }

    private static Long u32(Long v) {
        return v != null && v >= 0L && v <= 4294967295L ? v : null;
    }

    private static MessageDigest sha256() {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    static String sha256Hex(String s) {
        byte[] d = sha256().digest(s.getBytes(StandardCharsets.UTF_8));
        StringBuilder b = new StringBuilder(64);
        for (byte x : d) {
            b.append(String.format(Locale.ROOT, "%02x", x & 0xff));
        }
        return b.toString();
    }

    // ---- zero-dependency JSON serializer

    static final class Json {
        private Json() {}

        static String stringify(Object v, boolean pretty) {
            StringBuilder sb = new StringBuilder();
            write(sb, v, pretty, 0);
            return sb.toString();
        }

        static String quote(String s) {
            StringBuilder sb = new StringBuilder(s.length() + 2);
            sb.append('"');
            for (int i = 0; i < s.length(); i++) {
                char ch = s.charAt(i);
                switch (ch) {
                    case '"': sb.append("\\\""); break;
                    case '\\': sb.append("\\\\"); break;
                    case '\b': sb.append("\\b"); break;
                    case '\f': sb.append("\\f"); break;
                    case '\n': sb.append("\\n"); break;
                    case '\r': sb.append("\\r"); break;
                    case '\t': sb.append("\\t"); break;
                    default:
                        if (ch < 0x20) {
                            sb.append(String.format(Locale.ROOT, "\\u%04x", (int) ch));
                        } else {
                            sb.append(ch);
                        }
                }
            }
            sb.append('"');
            return sb.toString();
        }

        private static void indent(StringBuilder sb, int depth) {
            for (int i = 0; i < depth; i++) {
                sb.append("  ");
            }
        }

        @SuppressWarnings("unchecked")
        private static void write(StringBuilder sb, Object v, boolean pretty, int depth) {
            if (v == null) {
                sb.append("null");
            } else if (v instanceof Boolean) {
                sb.append(((Boolean) v).booleanValue() ? "true" : "false");
            } else if (v instanceof Integer || v instanceof Long) {
                sb.append(v);
            } else if (v instanceof Double) {
                double d = ((Double) v).doubleValue();
                if (!Double.isFinite(d)) {
                    sb.append("null");
                } else {
                    String s = Double.toString(d);
                    sb.append(s.endsWith(".0") ? s.substring(0, s.length() - 2) : s);
                }
            } else if (v instanceof String) {
                sb.append(quote((String) v));
            } else if (v instanceof List) {
                List<Object> list = (List<Object>) v;
                if (list.isEmpty()) {
                    sb.append("[]");
                    return;
                }
                boolean simple = true;
                for (Object item : list) {
                    if (item instanceof Map || item instanceof List) {
                        simple = false;
                        break;
                    }
                }
                sb.append('[');
                for (int i = 0; i < list.size(); i++) {
                    if (i > 0) {
                        sb.append(pretty && simple ? ", " : ",");
                    }
                    if (pretty && !simple) {
                        sb.append('\n');
                        indent(sb, depth + 1);
                    }
                    write(sb, list.get(i), pretty, depth + 1);
                }
                if (pretty && !simple) {
                    sb.append('\n');
                    indent(sb, depth);
                }
                sb.append(']');
            } else if (v instanceof Map) {
                Map<String, Object> map = (Map<String, Object>) v;
                if (map.isEmpty()) {
                    sb.append("{}");
                    return;
                }
                sb.append('{');
                int i = 0;
                for (Map.Entry<String, Object> e : map.entrySet()) {
                    if (i++ > 0) {
                        sb.append(',');
                    }
                    if (pretty) {
                        sb.append('\n');
                        indent(sb, depth + 1);
                    }
                    sb.append(quote(e.getKey())).append(pretty ? ": " : ":");
                    write(sb, e.getValue(), pretty, depth + 1);
                }
                if (pretty) {
                    sb.append('\n');
                    indent(sb, depth);
                }
                sb.append('}');
            } else {
                throw new IllegalArgumentException("unsupported JSON value: " + v.getClass());
            }
        }
    }
}
