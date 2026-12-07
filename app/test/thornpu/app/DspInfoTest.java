package thornpu.app;

import java.util.List;

/**
 * The DSP's answers read into words (DspInfo). The Thor's case is the probe's own lines from app 0.5.0's Ask the DSP on the Thor
 * (2026-12-07, SELinux permissive; app/test/fixtures/dspinfo-thor.txt), times included: indexes 0 to 10 answered as an ordinary app's
 * process also got them on 2026-12-03 (enforcing and permissive alike), 11 and 14 refused with rc 14. Index 14's refusal took 24 us, as quick
 * as the library's own DOMAIN_SUPPORT answer, so the library may have refused it without asking the DSP. The other cases are made up.
 * java thornpu.app.DspInfoTest
 */
public final class DspInfoTest {
    static int failed;

    static final String THOR = "library libcdsprpc.so: loaded\n"
            + "symbol remote_handle_control: found\n"
            + "attr 0 DOMAIN_SUPPORT: rc 0 value 0 us 32\n"
            + "attr 1 UNSIGNED_PD_SUPPORT: rc 0 value 1 us 1703\n"
            + "attr 2 HVX_SUPPORT_64B: rc 0 value 0 us 751\n"
            + "attr 3 HVX_SUPPORT_128B: rc 0 value 4 us 666\n"
            + "attr 4 VTCM_PAGE: rc 0 value 8388608 us 480\n"
            + "attr 5 VTCM_COUNT: rc 0 value 1 us 752\n"
            + "attr 6 ARCH_VER: rc 0 value 16813171 us 321\n"
            + "attr 7 HMX_SUPPORT_DEPTH: rc 0 value 0 us 833\n"
            + "attr 8 HMX_SUPPORT_SPATIAL: rc 0 value 0 us 1512\n"
            + "attr 9 ASYNC_FASTRPC_SUPPORT: rc 0 value 1 us 444\n"
            + "attr 10 STATUS_NOTIFICATION_SUPPORT: rc 0 value 1 us 394\n"
            + "attr 11 MCID_MULTICAST: rc 14 value 0 us 525\n"
            + "attr 14 DSP_IMAGE_CONFIG: rc 14 value 0 us 24\n";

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
        // the Thor: 0x1008c73 is 16813171
        DspInfo t = DspInfo.parse(THOR);
        check(t.loaded && Boolean.TRUE.equals(t.symbol), "Thor: library and symbol");
        check("V73".equals(t.generation()), "Thor: generation V73, got " + t.generation());
        check(t.answered(), "Thor: answered");
        check("Hexagon V73".equals(t.summary()), "Thor: summary, got " + t.summary());
        List<String[]> r = t.rows();
        check("Hexagon V73 (0x1008c73)".equals(row(r, "Architecture")), "Thor: architecture row, got " + row(r, "Architecture"));
        check("4 × 128-byte contexts".equals(row(r, "Vector units (HVX)")), "Thor: HVX row, got " + row(r, "Vector units (HVX)"));
        check("8 MiB × 1".equals(row(r, "Tightly coupled memory (VTCM)")), "Thor: VTCM row, got " + row(r, "Tightly coupled memory (VTCM)"));
        check("yes".equals(row(r, "Code from apps (unsigned PD)")), "Thor: unsigned PD row");
        check("0 depth, 0 spatial".equals(row(r, "Matrix unit (HMX), as reported")), "Thor: HMX row, got " + row(r, "Matrix unit (HMX), as reported"));
        check("0, though the DSP answered the rest".equals(row(r, "Domain support (the library's own answer)")), "Thor: DOMAIN_SUPPORT 0 is not 'no DSP'");
        check("11, 14 (rc 14)".equals(row(r, "Not answered")), "Thor: refused, got " + row(r, "Not answered"));
        check(row(r, "DSP image") == null, "Thor: no image row when refused");
        check("0.65 ms on average".equals(row(r, "Time an answer took")), "Thor: time row, as the tab showed it");
        check(t.text.equals(THOR), "Thor: the probe's lines kept whole");

        // the QNN line for each generation (BuildInfo.QNN is not read here: DeviceView.qnnLine is Android-side)
        // no library for this app
        DspInfo none = DspInfo.parse("library libcdsprpc.so: not loaded: dlopen failed: library \"libcdsprpc.so\" not found\n");
        check(!none.loaded && none.why.startsWith("dlopen failed"), "no library: why kept");
        check("No FastRPC library for this app".equals(none.summary()), "no library: summary");
        check(none.rows().size() == 1 && none.generation() == null, "no library: one row, no generation");

        // a library without the entry point
        DspInfo nosym = DspInfo.parse("library libcdsprpc.so: loaded\nsymbol remote_handle_control: missing\n");
        check(Boolean.FALSE.equals(nosym.symbol) && nosym.summary().contains("no capability query"), "no symbol");
        check("missing (no remote_handle_control)".equals(row(nosym.rows(), "Capability query")), "no symbol: row");

        // every question refused (a DSP that is not there, or a library that refuses apps)
        StringBuilder all = new StringBuilder("library libcdsprpc.so: loaded\nsymbol remote_handle_control: found\n");
        for (int i : new int[] {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 14}) {
            all.append("attr ").append(i).append(" X").append(i).append(": rc -1 value 0 us 5\n");
        }
        DspInfo refused = DspInfo.parse(all.toString());
        check(!refused.answered() && refused.generation() == null, "all refused: no answer");
        check("The compute DSP gave no answer".equals(refused.summary()), "all refused: summary, got " + refused.summary());

        // only DOMAIN_SUPPORT answered (the library's own): still no answer from the DSP
        DspInfo dom = DspInfo.parse("library libcdsprpc.so: loaded\nsymbol remote_handle_control: found\nattr 0 DOMAIN_SUPPORT: rc 0 value 1 us 3\n"
                + "attr 6 ARCH_VER: rc 39 value 0 us 4\n");
        check(!dom.answered(), "DOMAIN_SUPPORT alone is not the DSP's answer");

        // another order: index 6 is not a Hexagon version, so nothing is read into the answers
        DspInfo odd = DspInfo.parse(THOR.replace("attr 6 ARCH_VER: rc 0 value 16813171", "attr 6 ARCH_VER: rc 0 value 4"));
        check(odd.generation() == null && odd.answered(), "odd order: answered, no generation");
        check("Answers in an unknown order".equals(odd.summary()), "odd order: summary");
        List<String[]> o = odd.rows();
        check(row(o, "Vector units (HVX)") == null && "0x4".equals(row(o, "Index 6")) && "refused (rc 14)".equals(row(o, "Index 11")), "odd order: raw only");
        // a value whose low byte is not two decimal digits in hexadecimal (0x7a) is not a version either
        check(DspInfo.parse(THOR.replace("value 16813171", "value 122")).generation() == null, "0x7a is not a version");
        // other generations
        check("V79".equals(DspInfo.parse(THOR.replace("value 16813171", "value " + 0x1008c79)).generation()), "V79");
        check("V68".equals(DspInfo.parse(THOR.replace("value 16813171", "value " + 0x68)).generation()), "V68");
        // the image answer, where a firmware gives it
        DspInfo img = DspInfo.parse(THOR.replace("attr 14 DSP_IMAGE_CONFIG: rc 14 value 0", "attr 14 DSP_IMAGE_CONFIG: rc 0 value 1"));
        check("compute".equals(row(img.rows(), "DSP image")) && "11 (rc 14)".equals(row(img.rows(), "Not answered")), "image answered");
        // lines that are not of the form are left out
        DspInfo junk = DspInfo.parse("library libcdsprpc.so: loaded\nsymbol remote_handle_control: found\nattr six ARCH_VER: rc 0 value 1 us 1\n"
                + "attr 6 ARCH_VER rc 0 value 1 us 1\n\n");
        check(junk.answers.isEmpty(), "malformed attribute lines are left out");
        check(DspInfo.parse(null).summary().equals("No FastRPC library for this app"), "null text");
        check("8 MiB".equals(DspInfo.bytes(8 << 20)) && "256 KiB".equals(DspInfo.bytes(256 << 10)) && "1000 bytes".equals(DspInfo.bytes(1000)), "bytes");

        if (failed > 0) {
            System.exit(1);
        }
        System.out.println("DSP answer tests passed");
    }
}
