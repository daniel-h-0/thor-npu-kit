package thornpu.app;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;

/**
 * Tests for Submission.java: allow-listed anonymization, full Thor & non-Thor reports, privacy-leak rejection,
 * stale pre-OTA filtering, dedup key derivation, and SHA-256 Proof-of-Work.
 *
 *   java thornpu.app.SubmissionTest <fixtures folder> [--emit <dir>]
 */
public final class SubmissionTest {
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

    private static String sampleQnn() {
        String rt = "Qualcomm's QNN: interface 2.29, v2.52.0.261104, from /data/app/~~SECRET_INSTALL_TOK==/io.github.daniel_h_0.thornpukit-XYZ==/lib/arm64; performance vote in place\n";
        return "skel folder: /data/user/0/io.github.daniel_h_0.thornpukit/files/run\n"
                + "network artcnn-c4f16: 7 operations, input 960x540x4, answer 960x540x4 (1920x1080 brightness), encoding 0\n"
                + rt
                + "prepared with every result read back in 812 ms\n"
                + "prepared as the demo runs it in 433 ms\n"
                + "answer written to /data/user/0/io.github.daniel_h_0.thornpukit/cache/qnncheck/artcnn-c4f16.answer\n"
                + "time: QNN's execute 1.72 ms a picture (mean of 29 after the first), longest 1.85; copying in 0.10 and out 0.08; the whole run 2.10\n"
                + "repeats: every answer the same\n"
                + "brightness against the 1080p truth: NPU 36.60 dB, reference 36.60 dB, bilinear 33.12 dB (0.00 % of the answer more than one level from the reference)\n"
                + "RESULT ok: artcnn-c4f16, 1.72 ms, 36.60 dB (bilinear 33.12), largest layer difference 1\n"
                + "network quicksrnet-small: 5 operations, input 960x540x4, answer 960x540x4 (1920x1080 brightness), encoding 0\n"
                + rt
                + "prepared as the demo runs it in 380 ms\n"
                + "time: QNN's execute 1.04 ms a picture (mean of 29 after the first), longest 1.18; copying in 0.09 and out 0.07; the whole run 1.35\n"
                + "repeats: SOME ANSWERS DIFFERED\n"
                + "brightness against the 1080p truth: NPU 35.10 dB, reference 36.20 dB, bilinear 33.12 dB (0.12 % of the answer more than one level from the reference)\n"
                + "RESULT FAILED: quicksrnet-small, 1.04 ms, 35.10 dB (bilinear 33.12), largest layer difference 18\n"
                + "network unshipped-custom-net: 2 operations\n"
                + rt
                + "RESULT ok: unshipped-custom-net, 0.50 ms, 35.00 dB (bilinear 33.12), largest layer difference 0\n"
                + "QNN-CHECK 2 of 3 ok\n";
    }

    public static void main(String[] a) throws Exception {
        String dir = a[0];
        String emitDir = a.length >= 3 && "--emit".equals(a[1]) ? a[2] : null;

        String checkEligible = read(dir, "check-report-4-eligible.txt");
        String onReport = read(dir, "on-report.txt");
        String testReport = read(dir, "test-report-4.txt");
        String dspThorText = read(dir, "dspinfo-thor.txt");

        Submission.Meta meta = new Submission.Meta("0.8.2", "3b75e55 (with changes not yet committed)", true, "d6e28e43ddacc2d0", "app");
        Submission.DeviceFacts thorFacts = new Submission.DeviceFacts(
                "AYN", "AYN Thor", "QTI", "QCS8550", "kalama", "qcom",
                "13", 33, "QCS_KALAMAP", "603", "2.0",
                "fastrpc-cdsp there", "adsprpc-smd not there", "listed by the vendor (public.libraries.txt)");

        DspInfo dsp = DspInfo.parse(dspThorText);
        QnnCheck qnn = QnnCheck.parse(sampleQnn());

        // 1. Full Thor report
        Submission.Bundle full = Submission.build(meta, thorFacts, checkEligible, onReport, Boolean.TRUE,
                testReport, dsp, qnn, "Thor_V1.0.0.377_20260206_165408_user");
        check(full.thor && full.canSubmit(), "full: thor canSubmit");
        check(full.hasCheck && full.hasSwitchOn && full.hasSelftest && full.hasLsfg && full.hasTensor && full.hasDsp && full.hasQnn,
                "full: all sections present");
        check(!full.selftestStale && !full.qnnStale, "full: not stale");
        check(full.qnnOk == 1 && full.qnnOf == 2, "full: unshipped network filtered out (" + full.qnnOk + "/" + full.qnnOf + ")");
        check(full.sectionMask == (Submission.BIT_CHECK | Submission.BIT_SWITCH_ON | Submission.BIT_SELFTEST_VECTOR
                | Submission.BIT_SELFTEST_FRAME | Submission.BIT_SELFTEST_TENSOR | Submission.BIT_DSP | Submission.BIT_QNN),
                "full: sectionMask=" + full.sectionMask);
        check("thor:Thor_V1.0.0.377_20260206_165408_user".equals(full.firmwareKey), "full: fwKey=" + full.firmwareKey);
        check(full.compactJson.contains("\"modified_build\":true"), "full: dirty commit split into modified_build");
        check(full.compactJson.contains("\"kit_commit\":\"3b75e55\""), "full: commit hash clean");
        check(full.compactJson.contains("\"fastrpc_cdsp_node\":\"there\"") && full.compactJson.contains("\"fastrpc_adsprpc_node\":\"not_there\""),
                "full: nodeEnum handles 'not there' vs 'there'");
        check(full.compactJson.contains("\"motion_checksum\":\"d4dfc9c6\""), "full: keeps LSFG motion checksum");
        check(full.compactJson.contains("\"channel_mod8_mask\":20"), "full: coarse channel_mod8_mask");
        check(full.compactJson.contains("\"bit_pattern\":\"and:5,6\""), "full: tensor bit pattern");
        check(full.compactJson.contains("\"prepare_ms\":433") && full.compactJson.contains("\"exec_mean_ms\":1.72")
                && full.compactJson.contains("\"whole_run_ms\":2.1") && full.compactJson.contains("\"psnr_ref_db\":36.6"),
                "full: QNN per-network timing and PSNR metrics");
        // Privacy assertions: ZERO paths, ZERO install tokens, ZERO exact tensor coordinates, ZERO unshipped networks
        check(!full.compactJson.contains("/data/"), "privacy: no /data/ path");
        check(!full.compactJson.contains("SECRET_INSTALL_TOK"), "privacy: no install token");
        check(!full.compactJson.contains("~~"), "privacy: no ~~ token");
        check(!full.compactJson.contains("\"column\""), "privacy: no tensor column coord");
        check(!full.compactJson.contains("\"row\""), "privacy: no tensor row coord");
        check(!full.compactJson.contains("\"places\""), "privacy: no places array");
        check(!full.compactJson.contains("unshipped-custom-net"), "privacy: allow-listed nets only");
        check(!full.compactJson.contains("gafd857749d1f"), "privacy: kernel commit hash stripped");

        // 2. Check-only Thor report (before Switch on / Self-test / QNN)
        Submission.Bundle checkOnly = Submission.build(meta, thorFacts, checkEligible, null, null, null, null, null, null);
        check(checkOnly.canSubmit() && checkOnly.hasCheck && !checkOnly.hasSelftest && !checkOnly.hasQnn && !checkOnly.hasDsp,
                "checkOnly: flags");
        check(checkOnly.sectionMask == Submission.BIT_CHECK, "checkOnly: mask");

        // 3. Stale pre-OTA selftest and QNN are excluded cleanly
        Submission.Bundle stale = Submission.build(meta, thorFacts, checkEligible, null, null,
                testReport.replace("Thor_V1.0.0.377_20260206_165408_user", "Thor_V1.0.0.350_20260101_000000_user"),
                dsp, qnn, "Thor_V1.0.0.350_20260101_000000_user");
        check(stale.selftestStale && stale.qnnStale && !stale.hasSelftest && !stale.hasQnn, "stale: pre-OTA excluded");

        // 4. Self-test without Lossless.dll sets skipped_no_dll and clears BIT_SELFTEST_FRAME
        String noDllTest = "Thor NPU test 4 (it takes about a minute)\n"
                + "AYN Thor, Thor_V1.0.0.377_20260206_165408_user, chip QCS_KALAMAP (id 603)\n"
                + "1. Vector unit\n  at the highest speed: exact, all 120 answers (187 million values)\n"
                + "2. Frame generation\n  the NPU answers: 4 vector units, 8 MB of fast memory\n"
                + "  not tested: put your own Lossless.dll (of Lossless Scaling) beside this script\n"
                + "3. Tensor unit\n   8 channels: exact, all 28.3 million values\n"
                + "ANSWER\n  Frame generation: not tested (no Lossless.dll)\n";
        Submission.Bundle noDll = Submission.build(meta, thorFacts, checkEligible, null, null, noDllTest, null, null, null);
        check(noDll.hasSelftest && !noDll.hasLsfg && (noDll.sectionMask & Submission.BIT_SELFTEST_FRAME) == 0,
                "noDll: BIT_SELFTEST_FRAME unset");
        check(noDll.compactJson.contains("\"status\":\"skipped_no_dll\""), "noDll: skipped_no_dll status");
        check(full.compactJson.contains("\"repeats_same\":25,\"repeats_total\":25"), "full: every repeat the same");

        // 4b. Motion that varied between repeats keeps its counts and the first run's checksum (both sent as null up to 0.10.0)
        Submission.Bundle varied = Submission.build(meta, thorFacts, checkEligible, onReport, Boolean.TRUE,
                testReport.replace("the same answer 25 times out of 25, checksum d4dfc9c6",
                        "5 of 24 repeats gave ANOTHER answer (d4dfc9c6, then 0badf00d): motion output varied between runs"),
                dsp, qnn, "Thor_V1.0.0.377_20260206_165408_user");
        check(varied.hasLsfg && varied.compactJson.contains("\"repeats_same\":20,\"repeats_total\":25,\"motion_checksum\":\"d4dfc9c6\""),
                "varied: repeat counts and first checksum sent");
        check(!varied.compactJson.contains("0badf00d"), "varied: only the first run's checksum is sent");

        // 5. Non-Thor device: root/Thor sections stripped even if accidentally passed
        Submission.DeviceFacts otherFacts = new Submission.DeviceFacts(
                "samsung", "SM-S911B", "QTI", "SM8550", "kalama", "qcom",
                "14", 34, null, null, null,
                "fastrpc-cdsp hidden from apps", "adsprpc-smd not there", "listed by the vendor (public.libraries.txt)");
        Submission.Bundle other = Submission.build(meta, otherFacts, checkEligible, onReport, Boolean.TRUE, testReport, dsp, qnn, null);
        check(!other.thor && other.canSubmit() && !other.hasCheck && !other.hasSelftest && !other.hasQnn && other.hasDsp,
                "other: Thor-only sections excluded");
        check(other.compactJson.contains("\"device_class\":\"other\""), "other: device_class");
        check(!other.compactJson.contains("\"check\":"), "other: no check block");
        check(!other.compactJson.contains("\"selftest\":"), "other: no selftest block");

        // 5b. Odin2 Portal full report: first-class odin2_portal device_class, scoped firmwareKey, and full sections
        Submission.DeviceFacts portalFacts = new Submission.DeviceFacts(
                "AYN", "Odin2 Portal", "QTI", "QCS8550", "kalama", "qcom",
                "13", 33, "QCS_KALAMAP", "603", "2.0",
                "fastrpc-cdsp there", "adsprpc-smd not there", "listed by the vendor (public.libraries.txt)");
        String portalCheck = checkEligible
                .replace("model: AYN Thor (AYN)", "model: Odin2 Portal (AYN)")
                .replace("Thor_V1.0.0.377_20260206_165408_user", "Odin2Portal_V1.0.0.338_20260319")
                .replace("5.15.123-android13-8-gafd857749d1f", "5.15.123-android13-8-g94ea6c79c823");
        String portalTest = testReport
                .replace("AYN Thor, Thor_V1.0.0.377_20260206_165408_user", "Odin2 Portal, Odin2Portal_V1.0.0.338_20260319");
        Submission.Bundle portal = Submission.build(meta, portalFacts, portalCheck, onReport, Boolean.TRUE,
                portalTest, dsp, qnn, "Odin2Portal_V1.0.0.338_20260319");
        check(portal.thor && "odin2_portal".equals(portal.deviceClass) && portal.canSubmit(), "portal: supported odin2_portal");
        check(portal.hasCheck && portal.hasSwitchOn && portal.hasSelftest && portal.hasLsfg && portal.hasTensor && portal.hasDsp && portal.hasQnn,
                "portal: all sections present");
        check(!portal.selftestStale && !portal.qnnStale, "portal: firmware matches without staleness");
        check("odin2_portal:Odin2Portal_V1.0.0.338_20260319".equals(portal.firmwareKey), "portal: fwKey=" + portal.firmwareKey);
        check(portal.compactJson.contains("\"device_class\":\"odin2_portal\""), "portal: device_class json");
        check(!portal.compactJson.contains("g94ea6c79c823"), "portal: kernel commit hash stripped");

        // 6. Privacy poisoning in custom kernel / build strings is sanitized or dropped
        String poisonedCheck = checkEligible
                .replace("5.15.123-android13-8-gafd857749d1f", "5.15.123-user@myhost")
                .replace("qti/kalama/kalama:13/TKQ1.231222.001/Thor02061722:user/release-keys", "bad/data/app/~~leak==/x");
        Submission.Bundle poisoned = Submission.build(meta, thorFacts, poisonedCheck, null, null, null, null, null, null);
        check(!poisoned.hasCheck && !poisoned.compactJson.contains("user@myhost") && !poisoned.compactJson.contains("~~leak"),
                "poisoned: '@' kernel rejected and /data/app/ leak never emitted");

        // 7. Dedup key and Proof-of-Work
        String k1 = Submission.clientDedupKey("0123456789abcdef");
        String k2 = Submission.clientDedupKey("0123456789abcdef");
        String k3 = Submission.clientDedupKey("fedcba9876543210");
        check(k1.matches("^[0-9a-f]{64}$") && k1.equals(k2) && !k1.equals(k3) && !k1.contains("0123456789abcdef"),
                "dedup key: deterministic 64-hex SHA-256");

        String challenge = "v1.1796750000.abcdef123456.sig";
        String nonce = Submission.solvePow(challenge, 12);
        check(Submission.verifyPow(challenge, nonce, 12), "PoW: 12-bit solution verifies");
        check(!Submission.verifyPow(challenge + "x", nonce, 12), "PoW: wrong challenge rejected");

        String env = Submission.envelopeJson(challenge, nonce, k1, full);
        check(env.contains("\"challenge_token\":") && env.contains("\"pow_nonce\":") && env.contains("\"client_dedup_key\":")
                && env.contains("\"report\":"), "envelope wraps report");

        if (emitDir != null) {
            Files.createDirectories(Paths.get(emitDir));
            Files.write(Paths.get(emitDir, "thor-full.json"), full.prettyJson.getBytes(StandardCharsets.UTF_8));
            Files.write(Paths.get(emitDir, "thor-check-only.json"), checkOnly.prettyJson.getBytes(StandardCharsets.UTF_8));
            Files.write(Paths.get(emitDir, "thor-no-dll.json"), noDll.prettyJson.getBytes(StandardCharsets.UTF_8));
            Files.write(Paths.get(emitDir, "odin2-portal-full.json"), portal.prettyJson.getBytes(StandardCharsets.UTF_8));
            Files.write(Paths.get(emitDir, "other-dsp.json"), other.prettyJson.getBytes(StandardCharsets.UTF_8));
        }

        if (failed > 0) {
            System.out.println("SubmissionTest: " + failed + " failed");
            System.exit(1);
        }
        System.out.println("SubmissionTest: all checks passed");
    }
}
