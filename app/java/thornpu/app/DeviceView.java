package thornpu.app;

import android.content.Context;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.system.ErrnoException;
import android.system.Os;
import android.system.OsConstants;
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
 * below are read when the view is made; the DSP is asked only on a tap, through ProbeService's process of its own. Whether the query is safe
 * against a stopped compute DSP is not known on the Thor's kernel family, so on the Thor the DSP is asked only while its NPU is on (and never
 * while a step or demo is at work), and on other AYN devices not at all (MainActivity.probeBlocked).
 */
final class DeviceView extends LinearLayout {
    interface Host {
        /** Why the DSP may not be asked now, or null. */
        String probeBlocked();

        void shareDevice(String text);
    }

    private final Host host;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final List<String[]> facts;
    private final LinearLayout dspRows;
    private final TextView dspChip, dspNote;
    private final Button ask, share;
    private DspInfo info;
    private String failed;
    private boolean asking;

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
        ask = Ui.primary(c, "Ask the DSP", v -> ask(c));
        row.addView(ask, Ui.gapRight(c, 12));
        share = Ui.secondary(c, "Share", v -> host.shareDevice(shareText()));
        row.addView(share);
        Ui.spacer(row);
        dsp.addView(row);
        dspNote = Ui.text(c, "", 13, Ui.DIM, false);
        dsp.addView(dspNote);
        dspRows = Ui.column(c);
        dsp.addView(dspRows);
        addView(dsp);
        refresh();
    }

    /** The button and note for the state now (MainActivity calls this from its render). */
    void refresh() {
        String blocked = host.probeBlocked();
        ask.setEnabled(!asking && blocked == null);
        String note = asking ? "Asking..." : failed != null ? failed : blocked;
        dspNote.setText(note == null ? "" : note);
        dspNote.setVisibility(note == null ? GONE : VISIBLE);
        if (info == null) {
            dspChip.setVisibility(GONE);
        } else {
            Ui.recolor(dspChip, info.summary(), info.generation() != null ? Ui.GOOD : info.answered() ? Ui.WARN : Ui.DIM);
            dspChip.setVisibility(VISIBLE);
        }
    }

    private void ask(Context c) {
        if (asking || host.probeBlocked() != null) {
            return;
        }
        asking = true;
        failed = null;
        refresh();
        ProbeService.ask(c, main, text -> {
            asking = false;
            info = DspInfo.parse(text);
            showDsp(c);
            refresh();
        }, why -> {
            asking = false;
            failed = why;
            refresh();
        });
    }

    private void showDsp(Context c) {
        dspRows.removeAllViews();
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
            String qnn = qnnLine(info.generation());
            if (qnn != null) {
                s.append("QNN in this app: ").append(qnn).append('\n');
            }
            s.append("\nThe probe's own lines:\n").append(info.text.trim()).append('\n');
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
