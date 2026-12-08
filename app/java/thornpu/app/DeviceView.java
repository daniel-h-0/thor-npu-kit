package thornpu.app;

import android.content.Context;
import android.os.Build;
import android.system.ErrnoException;
import android.system.Os;
import android.system.OsConstants;
import android.text.format.DateFormat;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.io.BufferedReader;
import java.io.FileReader;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

/**
 * This device: what any app may read about its chip and compute DSP, on any device, without root and without changing anything. The facts
 * below are read when the view is made; the DSP and QNN probes are owned by MainActivity (so layout rebuilds never drop an in-flight probe or
 * lose its results) and run inside ProbeService's isolated ":probe" process. Whether querying a stopped compute DSP is safe is not known on the
 * Thor's kernel family, so on the Thor the DSP is asked only while its NPU is on (and never while a step or demo is at work), and on other AYN
 * devices not at all (MainActivity.probeBlocked). Check QNN runs in-process on the bundled QNN runtime on the Thor only (MainActivity.qnnBlocked),
 * persists its report for this device, and informs the Upscaling tab.
 */
final class DeviceView extends LinearLayout {
    interface Host {
        /** Why the DSP may not be asked now, or null. */
        String probeBlocked();

        /** Why QNN's check may not run now, or null. */
        String qnnBlocked();

        boolean dspAsking();

        boolean qnnChecking();

        DspInfo dspResult();

        String dspFailed();

        QnnCheck qnnResult();

        long qnnStamp();

        String qnnFailed();

        void askDsp();

        void checkQnn();

        void shareDevice(String text);

        void openContribute();
    }

    private final Host host;
    private final List<String[]> facts;
    private final LinearLayout dspRows, qnnRows;
    private final TextView dspChip, dspNote, qnnChip, qnnNote;
    private final Button ask, check;
    private DspInfo shownDsp;
    private QnnCheck shownQnn;
    private long shownQnnStamp = -1;

    DeviceView(Context c, Host h) {
        super(c);
        setOrientation(VERTICAL);
        host = h;

        LinearLayout chip = Ui.card(c, "This device");
        chip.addView(Ui.text(c, "Read without root, as any app may read it. Nothing here changes the device.", 13, Ui.DIM, false));
        facts = facts();
        chip.addView(table(c, facts));
        addView(chip);

        LinearLayout dsp = Ui.card(c, "Compute DSP");
        dspChip = Ui.chipOf(dsp);
        dsp.addView(Ui.text(c, "Asks the compute DSP what it is, through the vendor's FastRPC library: its architecture, vector and matrix units "
                + "and fast memory. It reads only: no code goes to the DSP. It runs in a process of its own.", 13, Ui.DIM, false));
        dsp.addView(Ui.text(c, "Not known: whether asking is safe while the compute DSP is switched off. So on the Thor the kit asks only while "
                + "its NPU is on, and on other AYN devices it does not ask.", 13, Ui.DIM, false));
        LinearLayout row = Ui.row(c);
        row.setPadding(0, Ui.dp(c, 8), 0, Ui.dp(c, 4));
        ask = Ui.primary(c, "Ask the DSP", v -> host.askDsp());
        row.addView(ask, Ui.gapRight(c, 12));
        row.addView(Ui.secondary(c, "Share", v -> host.shareDevice(shareText())), Ui.gapRight(c, 8));
        row.addView(Ui.secondary(c, "Contribute", v -> host.openContribute()));
        Ui.spacer(row);
        dsp.addView(row);
        dspNote = Ui.text(c, "", 13, Ui.DIM, false);
        dsp.addView(dspNote);
        dspRows = Ui.column(c);
        dsp.addView(dspRows);
        addView(dsp);

        LinearLayout q = Ui.card(c, "QNN in this app");
        qnnChip = Ui.chipOf(q);
        q.addView(Ui.text(c, "Runs the upscaling demo's own check inside this app, without root, on Qualcomm's QNN runtime (QAIRT 2.52) as the "
                + "app carries it: each network is prepared on the NPU, every layer is checked against the reference, and QNN's time for a "
                + "960 x 540 picture is measured. Results stay saved for this device and update the Upscaling tab. Up to ten minutes.", 13, Ui.DIM, false));
        LinearLayout qrow = Ui.row(c);
        qrow.setPadding(0, Ui.dp(c, 8), 0, Ui.dp(c, 4));
        check = Ui.primary(c, "Check QNN", v -> host.checkQnn());
        qrow.addView(check, Ui.gapRight(c, 12));
        qrow.addView(Ui.secondary(c, "Share", v -> host.shareDevice(shareText())), Ui.gapRight(c, 8));
        qrow.addView(Ui.secondary(c, "Contribute", v -> host.openContribute()));
        Ui.spacer(qrow);
        q.addView(qrow);
        qnnNote = Ui.text(c, "", 13, Ui.DIM, false);
        q.addView(qnnNote);
        qnnRows = Ui.column(c);
        q.addView(qnnRows);
        addView(q);
        refresh();
    }

    /** The buttons, notes and results for the state now (MainActivity calls this from its render). */
    void refresh() {
        Context c = getContext();
        boolean asking = host.dspAsking(), checking = host.qnnChecking(), busy = asking || checking;
        String blocked = host.probeBlocked(), failed = host.dspFailed();
        DspInfo info = host.dspResult();
        ask.setEnabled(!busy && blocked == null);
        String note = asking ? "Asking..." : failed != null ? failed : blocked;
        dspNote.setText(note == null ? "" : note);
        dspNote.setVisibility(note == null ? GONE : VISIBLE);
        if (info == null) {
            dspChip.setVisibility(GONE);
        } else {
            Ui.recolor(dspChip, info.summary(), info.generation() != null ? Ui.GOOD : info.answered() ? Ui.WARN : Ui.DIM);
            dspChip.setVisibility(VISIBLE);
        }
        if (info != shownDsp) {
            shownDsp = info;
            showDsp(c, info);
        }

        String qBlocked = host.qnnBlocked(), qnnFailed = host.qnnFailed();
        QnnCheck qnn = host.qnnResult();
        long stamp = host.qnnStamp();
        check.setEnabled(!busy && qBlocked == null);
        String qNote = checking ? "Checking... (up to ten minutes)" : qnnFailed != null ? qnnFailed : qBlocked;
        qnnNote.setText(qNote == null ? "" : qNote);
        qnnNote.setVisibility(qNote == null ? GONE : VISIBLE);
        if (qnn == null) {
            qnnChip.setVisibility(GONE);
        } else {
            Ui.recolor(qnnChip, qnn.summary(), qnn.passed() ? Ui.GOOD : qnn.partial() ? Ui.WARN : Ui.BAD);
            qnnChip.setVisibility(VISIBLE);
        }
        if (qnn != shownQnn || stamp != shownQnnStamp) {
            shownQnn = qnn;
            shownQnnStamp = stamp;
            showQnn(c, qnn, stamp);
        }
    }

    private void showQnn(Context c, QnnCheck qnn, long stamp) {
        qnnRows.removeAllViews();
        if (qnn == null) {
            return;
        }
        if (stamp > 0) {
            qnnRows.addView(Ui.text(c, "Measured on this device (" + DateFormat.format("d MMM, HH:mm", stamp) + ").", 12, Ui.DIM, false),
                    Ui.wide(c, 4));
        }
        qnnRows.addView(table(c, qnn.rows()));
        qnnRows.addView(Ui.text(c, "The check's own lines", 13, Ui.DIM, true), Ui.wide(c, 10));
        TextView raw = Ui.mono(c, qnn.text.trim());
        raw.setTextColor(Ui.TEXT);
        raw.setTextIsSelectable(true);
        int p = Ui.dp(c, 8);
        raw.setPadding(p, p, p, p);
        raw.setBackgroundColor(Ui.LOG);
        qnnRows.addView(raw, Ui.wide(c, 4));
    }

    private void showDsp(Context c, DspInfo info) {
        dspRows.removeAllViews();
        if (info == null) {
            return;
        }
        List<String[]> rows = new ArrayList<>(info.rows());
        String qnn = qnnLine(info.generation());
        if (qnn != null) {
            rows.add(new String[] {"QNN in this app", qnn});
        }
        dspRows.addView(table(c, rows));
        // the probe's own lines, whole: every index's rc and value as the DSP gave them
        dspRows.addView(Ui.text(c, "The probe's own lines", 13, Ui.DIM, true), Ui.wide(c, 10));
        TextView raw = Ui.mono(c, info.text.trim());
        raw.setTextColor(Ui.TEXT);
        raw.setTextIsSelectable(true);
        int p = Ui.dp(c, 8);
        raw.setPadding(p, p, p, p);
        raw.setBackgroundColor(Ui.LOG);
        dspRows.addView(raw, Ui.wide(c, 4));
    }

    /** What this build of the app carries for the DSP's generation (its Upscaling demo runs on it on the Thor). */
    static String qnnLine(String generation) {
        if (generation == null) {
            return null;
        }
        if (!BuildInfo.QNN) {
            return "none (this build was made without app\\build.ps1 -Qairt)";
        }
        return "V73".equals(generation) ? "V73, this DSP's generation" : "V73 only, not this DSP's " + generation;
    }

    private String shareText() {
        DspInfo info = host.dspResult();
        String failed = host.dspFailed();
        QnnCheck qnn = host.qnnResult();
        String qnnFailed = host.qnnFailed();
        StringBuilder s = new StringBuilder("Thor NPU Kit " + BuildInfo.VERSION + " (" + BuildInfo.COMMIT + "): this device\n\n");
        for (String[] f : facts) {
            s.append(f[0]).append(": ").append(f[1]).append('\n');
        }
        s.append("\nCompute DSP: ");
        if (info == null) {
            String blocked = host.probeBlocked();
            s.append(failed != null ? failed : blocked != null ? "not asked. " + blocked : "not asked").append('\n');
        } else {
            s.append(info.summary()).append('\n');
            for (String[] r : info.rows()) {
                s.append(r[0]).append(": ").append(r[1]).append('\n');
            }
            String q = qnnLine(info.generation());
            if (q != null) {
                s.append("QNN in this app: ").append(q).append('\n');
            }
            s.append("\nThe probe's own lines:\n").append(info.text.trim()).append('\n');
        }
        if (qnn != null || qnnFailed != null) {
            s.append("\nQNN in this app: ").append(qnn != null ? qnn.summary() : qnnFailed).append('\n');
            if (qnn != null) {
                for (String[] r : qnn.rows()) {
                    s.append(r[0]).append(": ").append(r[1]).append('\n');
                }
                s.append("\nThe check's own lines:\n").append(qnn.text.trim()).append('\n');
            }
        }
        return s.toString();
    }

    private static LinearLayout table(Context c, List<String[]> rows) {
        LinearLayout t = Ui.column(c);
        for (String[] r : rows) {
            LinearLayout line = Ui.row(c);
            line.setPadding(0, Ui.dp(c, 4), 0, Ui.dp(c, 4));
            line.addView(Ui.text(c, r[0], 13, Ui.DIM, false), Ui.weight(2));
            line.addView(Ui.text(c, r[1], 13, Ui.TEXT, false), Ui.weight(3));
            t.addView(line);
        }
        return t;
    }

    // ---- the facts, read once

    /** Structured static device facts shared between This device and Contribute. */
    static Submission.DeviceFacts collectFacts() {
        return new Submission.DeviceFacts(
                Build.MANUFACTURER,
                Build.MODEL,
                known(Build.SOC_MANUFACTURER),
                known(Build.SOC_MODEL),
                Build.BOARD,
                Build.HARDWARE,
                Build.VERSION.RELEASE,
                Build.VERSION.SDK_INT,
                line("/sys/devices/soc0/machine"),
                line("/sys/devices/soc0/soc_id"),
                line("/sys/devices/soc0/revision"),
                node("/dev/fastrpc-cdsp"),
                node("/dev/adsprpc-smd"),
                listed("/vendor/etc/public.libraries.txt", "libcdsprpc.so"));
    }

    private static List<String[]> facts() {
        List<String[]> f = new ArrayList<>();
        f.add(new String[] {"Device", Build.MANUFACTURER + " " + Build.MODEL});
        f.add(new String[] {"Chip", known(Build.SOC_MANUFACTURER) + " " + known(Build.SOC_MODEL)});
        f.add(new String[] {"Board, hardware", Build.BOARD + ", " + Build.HARDWARE});
        f.add(new String[] {"Android", Build.VERSION.RELEASE + " (API " + Build.VERSION.SDK_INT + ")"});
        String machine = line("/sys/devices/soc0/machine"), id = line("/sys/devices/soc0/soc_id"), rev = line("/sys/devices/soc0/revision");
        f.add(new String[] {"Chip id (soc0)", machine == null && id == null ? "not readable by apps here"
                : (machine == null ? "?" : machine) + ", id " + (id == null ? "?" : id) + (rev == null ? "" : ", revision " + rev)});
        f.add(new String[] {"FastRPC device nodes", node("/dev/fastrpc-cdsp") + "; " + node("/dev/adsprpc-smd")});
        f.add(new String[] {"libcdsprpc.so for apps", listed("/vendor/etc/public.libraries.txt", "libcdsprpc.so")});
        return f;
    }

    private static String known(String s) {
        return s == null || s.isEmpty() || Build.UNKNOWN.equals(s) ? "(not given)" : s;
    }

    /** The first line of a file, or null if this app may not read it. */
    private static String line(String path) {
        try (BufferedReader r = new BufferedReader(new FileReader(path))) {
            String l = r.readLine();
            return l == null || l.trim().isEmpty() ? null : l.trim();
        } catch (IOException | RuntimeException e) {
            return null;
        }
    }

    /** Whether a device node is there for this app: there, hidden (refused) or not there. */
    private static String node(String path) {
        String name = path.substring(path.lastIndexOf('/') + 1);
        try {
            Os.stat(path);
            return name + " there";
        } catch (ErrnoException e) {
            return name + (e.errno == OsConstants.ENOENT ? " not there" : e.errno == OsConstants.EACCES ? " hidden from apps" : " errno " + e.errno);
        }
    }

    /** Whether a vendor public-library list names the library. */
    private static String listed(String path, String lib) {
        try (BufferedReader r = new BufferedReader(new FileReader(path))) {
            for (String l; (l = r.readLine()) != null; ) {
                if (l.trim().split("\\s+")[0].equals(lib)) {
                    return "listed by the vendor (public.libraries.txt)";
                }
            }
            return "not in the vendor's list";
        } catch (IOException | RuntimeException e) {
            return "the vendor's list is not readable";
        }
    }
}
