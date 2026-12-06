package thornpu.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Dialog;
import android.content.ContentValues;
import android.content.Intent;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.text.format.DateFormat;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.io.File;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.Collections;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Thor NPU: the unlock's three files (check, switch on, self-test) from buttons, with the Thor's state at a glance, a confirmation before each step,
 * its lines while it runs, and its answer; then the self-test's pictures and the tensor unit's faults drawn. It runs the very files the unlock hands
 * out, through the same root service as Thor settings' Run script as Root.
 */
public final class MainActivity extends Activity {
    private static final int PICK_DLL = 1;
    private static final Map<String, Long> TIMEOUT = new HashMap<>();
    static {
        TIMEOUT.put("check", 2 * 60_000L);
        TIMEOUT.put("on", 6 * 60_000L);
        TIMEOUT.put("test", 15 * 60_000L);
    }

    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private Work work;

    private Map<String, String> status = Collections.emptyMap();
    private String statusError;
    private boolean statusRead;
    private String running;
    private boolean resumed, starting;

    private TextView summary;
    private LinearLayout statusRows, fallback, frameCard, siliconCard, reportsRow;
    private final Map<String, StepView> steps = new HashMap<>();
    private TextView dllLine;
    private Button dllRemove;
    private long shownTest = -1;
    private Bitmap[] pictures;
    private String pictureProblem;

    private final Runnable poll = new Runnable() {
        @Override
        public void run() {
            if (!resumed || running == null) {
                return;
            }
            if (starting) {   // (the previous run's log is still there until the start has cleared it)
                ui.postDelayed(this, 300);
                return;
            }
            String step = running;
            if (!stillRunning(step)) {   // (past its time, or the Thor restarted: the step shows as stopped)
                running = null;
                readStatus();
                return;
            }
            String log = work.log(step);
            StepView v = steps.get(step);
            v.setLog(Work.shown(log));
            String[] s = work.started(step);
            if (s != null) {
                long t = (System.currentTimeMillis() - Long.parseLong(s[1])) / 1000;
                v.setNote(String.format(Locale.ROOT, "running %d:%02d", t / 60, t % 60) + (step.equals("on") ? " (up to two minutes after a restart)" : ""));
            }
            if (Work.finished(log)) {
                running = null;
                readStatus();
                return;
            }
            ui.postDelayed(this, 500);
        }
    };

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        work = new Work(this);
        getWindow().getDecorView().setBackgroundColor(Ui.BACKGROUND);

        LinearLayout page = Ui.column(this);
        int p = Ui.dp(this, 20);
        page.setPadding(p, p, p, p * 2);
        page.addView(Ui.text(this, "Thor NPU", 26, Ui.TEXT, true));
        page.addView(Ui.text(this, "Switch on the AYN Thor's NPU and test it. Nothing is written to any boot partition: a switch-on lasts until the next restart.",
                14, Ui.DIM, false));

        LinearLayout statusCard = Ui.card(this, "This Thor");
        summary = Ui.text(this, "Reading the Thor's state...", 16, Ui.TEXT, true);
        summary.setPadding(0, 0, 0, Ui.dp(this, 10));
        statusCard.addView(summary);
        statusRows = Ui.column(this);
        statusCard.addView(statusRows);
        LinearLayout statusButtons = Ui.row(this);
        statusButtons.addView(Ui.button(this, "Read again", v -> readStatus()));
        statusCard.addView(statusButtons);
        page.addView(statusCard);

        fallback = Ui.card(this, "Without this app's buttons");
        fallback.addView(Ui.text(this, "The same three files also run from Thor settings > Run script as Root. Save them to the Download folder, pick "
                + "thor-npu-check.sh there, and read the answer in thor-npu-check.txt in Download (the menu's window does not show it).", 14, Ui.DIM, false));
        fallback.addView(Ui.button(this, "Save the three files to Download", v -> saveToDownload()));
        fallback.setVisibility(View.GONE);
        page.addView(fallback);

        LinearLayout stepsCard = Ui.card(this, "Steps");
        stepsCard.addView(Ui.text(this, "Each step says what it changes before it runs. The app asks first.", 14, Ui.DIM, false));
        addStep(stepsCard, 1, "check", "Check", "Reads what this Thor has: the NPU's entry, its firmware, and whether the unlock's module fits this "
                + "firmware. It changes nothing.", "Run the check");
        addStep(stepsCard, 2, "on", "Switch on", "Loads the unlock's small module into the running kernel and starts the NPU's processor, until the "
                + "next restart.", "Switch on...");
        StepView test = addStep(stepsCard, 3, "test", "Self-test", "About a minute. Checks the parts frame generation uses, runs frame generation "
                + "itself with your own Lossless.dll, and tests the tensor unit, which AI models use. It changes nothing.", "Run the self-test");
        LinearLayout dll = Ui.row(this);
        dllLine = Ui.text(this, "", 14, Ui.TEXT, false);
        dll.addView(dllLine, Ui.weight(1));
        dll.addView(Ui.button(this, "Choose...", v -> pickDll()));
        dllRemove = Ui.button(this, "Remove", v -> {
            work.dll().delete();
            render();
        });
        dll.addView(dllRemove);
        test.extra.addView(dll);
        page.addView(stepsCard);

        frameCard = Ui.card(this, "Frame generation");
        frameCard.setVisibility(View.GONE);
        page.addView(frameCard);
        siliconCard = Ui.card(this, "The silicon");
        siliconCard.setVisibility(View.GONE);
        page.addView(siliconCard);

        LinearLayout reports = Ui.card(this, "Reports");
        reports.addView(Ui.text(this, "Each step's report, exactly as the scripts write it. Share sends the text only.", 14, Ui.DIM, false));
        reportsRow = Ui.row(this);
        reports.addView(reportsRow);
        page.addView(reports);

        page.addView(about());

        ScrollView scroll = new ScrollView(this);
        scroll.addView(page);
        setContentView(scroll);
    }

    private StepView addStep(LinearLayout card, int n, String step, String title, String about, String label) {
        StepView v = new StepView(this, n, step, title, about, label, b -> confirm(step));
        steps.put(step, v);
        card.addView(v);
        return v;
    }

    @Override
    protected void onResume() {
        super.onResume();
        resumed = true;
        readStatus();
    }

    @Override
    protected void onPause() {
        resumed = false;
        ui.removeCallbacks(poll);
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        worker.shutdown();
        super.onDestroy();
    }

    // ---- the Thor's state

    private void readStatus() {
        worker.execute(() -> {
            Map<String, String> s = null;
            String error = null;
            try {
                s = work.status();
            } catch (Exception e) {
                error = message(e);
            }
            final Map<String, String> got = s;
            final String why = error;
            ui.post(() -> {
                statusRead = true;
                status = got == null ? Collections.<String, String>emptyMap() : got;
                statusError = why;
                render();
            });
        });
    }

    private boolean rootOk() {
        return statusError == null && !status.isEmpty();
    }

    private boolean npuOn() {
        return "running".equals(status.get("npu_processor"));
    }

    private void render() {
        renderStatus();
        renderSteps();
        renderResults();
        renderReports();
    }

    private void addRow(String label, String value, int color) {
        LinearLayout r = Ui.row(this);
        r.setPadding(0, Ui.dp(this, 3), 0, Ui.dp(this, 3));
        r.addView(Ui.dot(this, color));
        TextView l = Ui.text(this, label, 14, Ui.DIM, false);
        l.setMinWidth(Ui.dp(this, 120));
        r.addView(l);
        r.addView(Ui.text(this, value, 14, Ui.TEXT, false), Ui.weight(1));
        statusRows.addView(r);
    }

    private void renderStatus() {
        statusRows.removeAllViews();
        fallback.setVisibility(statusRead && !rootOk() ? View.VISIBLE : View.GONE);
        if (!statusRead) {
            return;
        }
        if (!rootOk()) {
            summary.setText("This app cannot reach the Thor's root service.");
            summary.setTextColor(Ui.BAD);
            addRow("Root service", (statusError == null ? "no answer" : statusError)
                    + " If \"Force SELinux\" is on in Thor settings, switch it off: the unlock needs it off. Otherwise the three files still run from the "
                    + "settings menu (below).", Ui.BAD);
            return;
        }
        String entry = status.getOrDefault("npu_entry", "");
        String processor = status.getOrDefault("npu_processor", "");
        boolean module = "loaded".equals(status.get("module"));
        boolean enforcing = "Enforcing".equals(status.get("selinux"));
        String kernel = status.getOrDefault("kernel", "");
        boolean kernelFits = kernel.startsWith("5.15.") && kernel.contains("android13-8");

        addRow("Root service", "reachable (" + status.getOrDefault("context", "") + ")", Ui.GOOD);
        addRow("This Thor", status.getOrDefault("model", "") + ", " + status.getOrDefault("firmware", ""), Ui.INFO);
        addRow("Kernel", kernel + (kernelFits ? "" : ": not the one the unlock is made for (5.15, android13-8)"), kernelFits ? Ui.GOOD : Ui.WARN);
        addRow("SELinux", enforcing ? "Enforcing: \"Force SELinux\" is on in Thor settings. The unlock needs it off." : status.getOrDefault("selinux", "?"),
                enforcing ? Ui.BAD : Ui.GOOD);
        String npu;
        int npuColor;
        if ("running".equals(processor)) {
            npu = module ? "ON, switched on by the unlock until the next restart" : "ON (this Thor's boot switches it on)";
            npuColor = Ui.GOOD;
        } else if (!processor.isEmpty()) {
            npu = "there, but stopped (" + processor + ")";
            npuColor = Ui.WARN;
        } else if (entry.endsWith(" no")) {
            npu = "OFF: switched off by the boot chain, as on every Thor. The unlock is made for exactly this.";
            npuColor = Ui.WARN;
        } else if (entry.isEmpty()) {
            npu = "no NPU entry found: the unlock cannot work here";
            npuColor = Ui.BAD;
        } else {
            npu = "entry " + entry + ", processor not there";
            npuColor = Ui.WARN;
        }
        addRow("NPU", npu, npuColor);
        long up = parseLong(status.get("uptime"));
        if (up >= 0) {
            addRow("Last restart", up < 3600 ? (up / 60) + " min ago" : (up / 3600) + " h " + (up % 3600 / 60) + " min ago", Ui.INFO);
        }
        for (String[] b : new String[][] {{"on", "the switch-on"}, {"test", "the self-test"}}) {
            if (status.containsKey("busy_" + b[0])) {
                addRow("At work", b[1] + " (its lock is held: by a run at work, or until the next restart if one was stopped hard)", Ui.INFO);
            }
        }

        if (enforcing) {
            summary.setText("Switch \"Force SELinux\" off in Thor settings first.");
            summary.setTextColor(Ui.BAD);
        } else if (npuOn()) {
            summary.setText("The NPU is on. The self-test (step 3) shows frame generation on it.");
            summary.setTextColor(Ui.GOOD);
        } else if (entry.endsWith(" no")) {
            summary.setText("The NPU is off. Step 1 checks this Thor; step 2 switches the NPU on.");
            summary.setTextColor(Ui.WARN);
        } else {
            summary.setText("See below.");
            summary.setTextColor(Ui.TEXT);
        }
    }

    // ---- the steps

    private void renderSteps() {
        if (running != null && !starting && !stillRunning(running)) {
            running = null;
        }
        if (running == null && rootOk()) {   // (only with the Thor's state read: its boot tells a step of this boot from one a restart cut off)
            for (String step : Work.STEPS) {
                if (stillRunning(step)) {
                    running = step;
                }
            }
        }
        if (running != null && resumed) {   // (also after the app was left and came back while a step ran)
            ui.removeCallbacks(poll);
            ui.post(poll);
        }
        boolean ok = rootOk() && running == null;
        for (String step : Work.STEPS) {
            StepView v = steps.get(step);
            renderStep(step, v);
        }
        StepView check = steps.get("check"), on = steps.get("on"), test = steps.get("test");
        check.button.setEnabled(ok);
        on.button.setEnabled(ok && !npuOn());
        test.button.setEnabled(ok && npuOn());
        if (running == null) {
            check.setNote(rootOk() ? "" : "needs the root service");
            on.setNote(npuOn() ? "The NPU is on." : "");
            test.setNote(!npuOn() ? "Switch the NPU on first." : work.dll().isFile() ? "" : "Without Lossless.dll, frame generation itself is skipped.");
        }
        boolean dll = work.dll().isFile();
        dllLine.setText(dll ? "Lossless.dll: chosen (" + (work.dll().length() / 1024) + " KB, kept in this app's own folder)"
                : "Lossless.dll: not chosen. It comes from your own copy of Lossless Scaling, and stays on this Thor.");
        dllRemove.setVisibility(dll ? View.VISIBLE : View.GONE);
    }

    /**
     * A step that was started, has not ended, not too long ago, and (while the Thor's state is known) in this boot. With the state unknown only the
     * time counts, so a step cannot hold the screen for longer than its time.
     */
    private boolean stillRunning(String step) {
        String[] s = work.started(step);
        if (s == null || Work.finished(work.log(step))) {
            return false;
        }
        if (rootOk() && !s[0].equals(status.get("boot"))) {
            return false;
        }
        long t = parseLong(s[1]);
        return t > 0 && System.currentTimeMillis() - t < TIMEOUT.get(step);
    }

    private static String message(Throwable e) {
        return e.getMessage() != null ? e.getMessage() : e.toString();
    }

    private void renderStep(String step, StepView v) {
        String[] s = work.started(step);
        String log = work.log(step);
        if (step.equals(running)) {
            v.setState("running", Ui.INFO);
            v.setAnswer(null, 0);
            v.setLog(starting ? "" : Work.shown(log));
            return;
        }
        if (s == null) {
            v.setState("not run", Ui.DIM);
            v.setAnswer(null, 0);
            v.setLog("");
            return;
        }
        v.setLog(Work.shown(log));
        if (!Work.finished(log)) {
            boolean restarted = rootOk() && !s[0].equals(status.get("boot"));
            v.setState("stopped", Ui.WARN);
            v.setAnswer(restarted ? "The Thor restarted while this step ran." + (step.equals("on") ? " If it restarted by itself, the switch-on "
                    + "script says so when it runs again." : "") : "No end was seen. Run it again if you like.", Ui.WARN);
            return;
        }
        String report = work.report(step);
        String text = report.trim().isEmpty() ? Work.shown(log) : report;
        switch (step) {
            case "check": {
                String a = Report.checkAnswer(text);
                int c = a == null ? Ui.TEXT : a.contains("made for exactly this") || a.contains("switched on already") ? Ui.GOOD
                        : a.contains("cannot work") || a.contains("would refuse") ? Ui.BAD : Ui.TEXT;
                v.setState(c == Ui.BAD ? "refused" : "done", c == Ui.TEXT ? Ui.INFO : c);
                v.setAnswer(a == null ? "No answer in the report." : a, c);
                break;
            }
            case "on": {
                String a = Report.onAnswer(text);
                boolean on = a != null && a.startsWith("ON:");
                v.setState(on ? "on" : "not on", on ? Ui.GOOD : Ui.BAD);
                v.setAnswer(a == null ? "No answer in the report." : a, on ? Ui.GOOD : Ui.BAD);
                break;
            }
            default: {
                Report.Test t = Report.test(text);
                String early = Report.checkAnswer(text);
                if (t.frameAnswer == null) {
                    v.setState("not tested", Ui.WARN);
                    v.setAnswer(early == null ? "No answer in the report." : early, Ui.WARN);
                } else {
                    int c = t.frameWorks() ? Ui.GOOD : t.frameAnswer.startsWith("does NOT") ? Ui.BAD : Ui.WARN;
                    v.setState(t.frameWorks() ? "works" : c == Ui.BAD ? "fault" : "done", c);
                    v.setAnswer("Frame generation: " + t.frameAnswer + (t.aiAnswer == null ? "" : "\nAI models: " + t.aiAnswer), c);
                }
            }
        }
    }

    private void confirm(String step) {
        String title, message, yes;
        switch (step) {
            case "check":
                title = "Run the check?";
                message = "It only reads (the NPU's entry, firmware, kernel, and whether the unlock's module fits), and takes a few seconds.";
                yes = "Run the check";
                break;
            case "on":
                title = "Switch the NPU on?";
                message = "What it does: loads a small kernel module (thor_npu) and starts the NPU's processor.\n\n"
                        + "What it changes: only the running system, until the next restart. Nothing is written to any boot partition or system file.\n\n"
                        + "If something goes wrong: the worst case is that the Thor restarts by itself, and after a restart it is as it was.\n\n"
                        + "Right after a restart it first waits, up to two minutes, for Android to finish starting.\n\n"
                        + "Tried on one Thor so far.";
                yes = "Switch on";
                break;
            default:
                title = "Run the self-test?";
                message = "It needs the NPU on and takes about a minute (longer on a unit with faults). It changes nothing: its program runs from a folder "
                        + "of its own, which it removes at the end.\n\n" + (work.dll().isFile() ? "It uses the Lossless.dll you chose, to run frame generation itself."
                        : "No Lossless.dll is chosen: frame generation itself is skipped, the rest is tested.")
                        + "\n\nClose other apps that use the NPU first.";
                yes = "Run the self-test";
        }
        new AlertDialog.Builder(this).setTitle(title).setMessage(message).setNegativeButton("Cancel", null)
                .setPositiveButton(yes, (d, w) -> start(step)).show();
    }

    private void start(String step) {
        if (running != null) {
            return;
        }
        running = step;
        starting = true;
        renderSteps();
        worker.execute(() -> {
            String error = null;
            try {
                work.start(step);
            } catch (Exception e) {
                error = message(e);
            }
            final String why = error;
            ui.post(() -> {
                starting = false;
                if (why != null) {
                    running = null;
                    if (!isFinishing() && !isDestroyed()) {
                        new AlertDialog.Builder(this).setTitle("The step did not start").setMessage(why).setPositiveButton("OK", null).show();
                    }
                    readStatus();
                } else {
                    shownTest = -1;
                    render();
                }
            });
        });
    }

    // ---- Lossless.dll

    private void pickDll() {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        startActivityForResult(i, PICK_DLL);
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != PICK_DLL || result != RESULT_OK || data == null || data.getData() == null) {
            return;
        }
        final Uri uri = data.getData();
        String name = "";
        try (Cursor c = getContentResolver().query(uri, new String[] {OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst() && c.getString(0) != null) {
                name = c.getString(0);
            }
        } catch (Exception ignored) {
            // the name is only for the warning below
        }
        if (!name.toLowerCase(Locale.ROOT).endsWith(".dll")) {
            Toast.makeText(this, "That is not a .dll file: pick Lossless.dll", Toast.LENGTH_LONG).show();
            return;
        }
        worker.execute(() -> {
            String error = null;
            try (InputStream in = getContentResolver().openInputStream(uri)) {
                work.putDll(in);
            } catch (Exception e) {
                error = message(e);
            }
            final String why = error;
            ui.post(() -> {
                if (why != null) {
                    Toast.makeText(this, why, Toast.LENGTH_LONG).show();
                }
                render();
            });
        });
    }

    // ---- the self-test's results

    private void renderResults() {
        String[] s = work.started("test");
        String report = work.report("test");
        // (only a run that ended: a report cut off by a restart or a kill is shown as text, not drawn)
        if (s == null || report.trim().isEmpty() || "test".equals(running) || !Work.finished(work.log("test"))) {
            frameCard.setVisibility(View.GONE);
            siliconCard.setVisibility(View.GONE);
            return;
        }
        long stamp = new File(work.dir, "thor-npu-test.txt").lastModified();
        if (stamp == shownTest) {
            return;
        }
        shownTest = stamp;
        Report.Test t = Report.test(report);
        buildFrameCard(t, stamp);
        buildSiliconCard(t);
    }

    private void buildFrameCard(Report.Test t, long stamp) {
        frameCard.removeAllViews();
        frameCard.addView(Ui.text(this, "Frame generation", 19, Ui.TEXT, true));
        if (t.frameAnswer == null && t.timings.isEmpty()) {
            frameCard.setVisibility(View.GONE);
            return;
        }
        frameCard.setVisibility(View.VISIBLE);
        int c = t.frameWorks() ? Ui.GOOD : t.frameAnswer != null && t.frameAnswer.startsWith("does NOT") ? Ui.BAD : Ui.WARN;
        TextView head = Ui.text(this, t.frameAnswer == null ? "" : t.frameAnswer, 17, c, true);
        head.setPadding(0, Ui.dp(this, 4), 0, Ui.dp(this, 8));
        frameCard.addView(head);

        pictures = loadPictures(work.picture());
        if (pictures != null) {
            frameCard.addView(Ui.text(this, "A playback, not live: the pictures this Thor's NPU made in the self-test of "
                    + DateFormat.format("yyyy-MM-dd HH:mm", stamp) + ". The NPU worked out the motion between two real frames; the frame in between was "
                    + "then drawn by the CPU here, which is slower than a game needs, so it is played back. The scene moves back and forth.",
                    13, Ui.DIM, false));
            FlipView flip = new FlipView(this);
            flip.set(pictures);
            flip.setOnClickListener(v -> zoom(flip.current()));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            lp.topMargin = Ui.dp(this, 10);
            frameCard.addView(flip, lp);

            LinearLayout controls = Ui.row(this);
            Button play = Ui.button(this, "Pause", null);
            Button step = Ui.button(this, "Step", v -> flip.step());
            Button with = Ui.button(this, "Leave out the NPU's frame", null);
            Button speed = Ui.button(this, "4 a second", null);
            play.setOnClickListener(v -> {
                flip.setPlaying(!flip.playing());
                play.setText(flip.playing() ? "Pause" : "Play");
            });
            with.setOnClickListener(v -> {
                flip.setWithNpu(!flip.withNpu());
                with.setText(flip.withNpu() ? "Leave out the NPU's frame" : "Put the NPU's frame back");
            });
            speed.setOnClickListener(v -> {
                int n = flip.perSecond() == 2 ? 4 : flip.perSecond() == 4 ? 8 : 2;
                flip.setPerSecond(n);
                speed.setText(n + " a second");
            });
            controls.addView(play);
            controls.addView(step);
            controls.addView(with);
            controls.addView(speed);
            frameCard.addView(controls);

            LinearLayout thumbs = Ui.row(this);
            thumbs.setPadding(0, Ui.dp(this, 8), 0, 0);
            for (int k = 0; k < 3; k++) {
                final int which = k;
                LinearLayout col = Ui.column(this);
                ImageView img = new ImageView(this);
                img.setImageBitmap(pictures[k]);
                img.setAdjustViewBounds(true);
                img.setOnClickListener(v -> zoom(which));
                col.addView(img);
                col.addView(Ui.text(this, FlipView.NAME[k], 12, k == 1 ? Ui.INFO : Ui.DIM, false));
                LinearLayout.LayoutParams tp = Ui.weight(1);
                tp.rightMargin = k < 2 ? Ui.dp(this, 8) : 0;
                thumbs.addView(col, tp);
            }
            frameCard.addView(thumbs);
            frameCard.addView(Ui.text(this, "Tap a picture to look closely. Switching pictures there keeps the zoom.", 12, Ui.DIM, false));
        } else {
            if (pictureProblem != null) {
                frameCard.addView(Ui.text(this, "The self-test's picture (thor-npu-test.png) cannot be shown: " + pictureProblem + ".", 14, Ui.WARN, false));
            }
            for (String n : t.frameNotes) {
                frameCard.addView(Ui.text(this, n, 14, Ui.DIM, false));
            }
        }

        if (!Double.isNaN(t.db)) {
            TextView q = Ui.text(this, String.format(Locale.ROOT, "How close the NPU's frame is to the true picture: %.1f dB. Showing the old frame again "
                    + "would be %.1f dB (more is closer): %s.", t.db, t.againDb, t.pictureVerdict), 14, Ui.TEXT, false);
            q.setPadding(0, Ui.dp(this, 12), 0, 0);
            frameCard.addView(q);
        }
        if (t.same >= 0) {
            frameCard.addView(Ui.text(this, String.format(Locale.ROOT, "The same answer %d times out of %d (checksum %s): a sound NPU answers alike "
                    + "every time.", t.same, t.sameOf, t.checksum), 14, Ui.TEXT, false));
        }
        if (!t.timings.isEmpty()) {
            TextView h = Ui.text(this, "Fast enough for a 120 Hz screen?", 15, Ui.TEXT, true);
            h.setPadding(0, Ui.dp(this, 14), 0, Ui.dp(this, 4));
            frameCard.addView(h);
            for (Report.Timing g : t.timings) {
                boolean fast = g.verdict.startsWith("fast enough");
                frameCard.addView(Ui.text(this, String.format(Locale.ROOT, "%dx, %d to %d fps: %.1f ms of the %.1f ms a frame has (longest %.1f): %s",
                        g.multiplier, g.fromFps, g.toFps, g.ms, g.budgetMs, g.longestMs, g.verdict), 13, Ui.DIM, false));
                BarView bar = new BarView(this);
                bar.set(g.ms, g.longestMs, g.budgetMs, fast ? Ui.GOOD : Ui.WARN);
                LinearLayout.LayoutParams bp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
                bp.topMargin = Ui.dp(this, 3);
                bp.bottomMargin = Ui.dp(this, 8);
                frameCard.addView(bar, bp);
            }
        }
        if (!t.vector.isEmpty()) {
            boolean exact = true;
            for (String l : t.vector) {
                exact &= l.contains("exact");
            }
            TextView h = Ui.text(this, "The parts frame generation uses (vector unit, fast memory): " + (exact ? "exact at every speed" : "see the report"),
                    14, exact ? Ui.GOOD : Ui.WARN, false);
            h.setPadding(0, Ui.dp(this, 6), 0, 0);
            frameCard.addView(h);
        }
    }

    /**
     * The self-test's picture holds three half-size pictures side by side under a line of text (selftest/frame.c, save()). Read whole, its end's
     * checksum put right (Png), then decoded. Null, with the reason in pictureProblem, if it cannot be shown.
     */
    private Bitmap[] loadPictures(File f) {
        pictureProblem = null;
        if (!f.isFile()) {
            return null;
        }
        byte[] b;
        try {
            b = java.nio.file.Files.readAllBytes(f.toPath());
        } catch (Exception | OutOfMemoryError e) {
            pictureProblem = "it could not be read (" + message(e) + ")";
            return null;
        }
        Png.fixEnd(b);
        Bitmap all = BitmapFactory.decodeByteArray(b, 0, b.length);
        final int pw = 960, ph = 540, gap = 12, top = 48;
        if (all == null) {
            pictureProblem = "Android could not decode it (" + b.length + " bytes)";
            return null;
        }
        if (all.getWidth() != 3 * pw + 2 * gap || all.getHeight() != ph + top) {
            pictureProblem = "it is " + all.getWidth() + " x " + all.getHeight() + ", not the self-test's " + (3 * pw + 2 * gap) + " x " + (ph + top);
            return null;
        }
        Bitmap[] p = new Bitmap[3];
        for (int k = 0; k < 3; k++) {
            p[k] = Bitmap.createBitmap(all, k * (pw + gap), top, pw, ph);
        }
        return p;
    }

    private void zoom(int first) {
        if (pictures == null) {
            return;
        }
        Dialog d = new Dialog(this, android.R.style.Theme_Black_NoTitleBar_Fullscreen);
        FrameLayout frame = new FrameLayout(this);
        ZoomView z = new ZoomView(this);
        z.setBitmap(pictures[first]);
        frame.addView(z);
        LinearLayout bar = Ui.row(this);
        bar.setBackgroundColor(0xC0000000);
        bar.setPadding(Ui.dp(this, 8), Ui.dp(this, 4), Ui.dp(this, 8), Ui.dp(this, 4));
        TextView which = Ui.text(this, FlipView.NAME[first], 15, first == 1 ? Ui.INFO : Ui.TEXT, true);
        bar.addView(which, Ui.weight(1));
        for (int k = 0; k < 3; k++) {
            final int n = k;
            bar.addView(Ui.button(this, k == 1 ? "NPU's frame" : k == 0 ? "Real frame" : "Next real frame", v -> {
                z.setBitmap(pictures[n]);
                which.setText(FlipView.NAME[n]);
                which.setTextColor(n == 1 ? Ui.INFO : Ui.TEXT);
            }));
        }
        bar.addView(Ui.button(this, "Close", v -> d.dismiss()));
        frame.addView(bar, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM));
        TextView hint = Ui.text(this, "Pinch to zoom, drag to move, double-tap to zoom in or out", 12, Ui.DIM, false);
        hint.setPadding(Ui.dp(this, 12), Ui.dp(this, 8), 0, 0);
        frame.addView(hint, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.TOP));
        d.setContentView(frame);
        d.show();
    }

    private void buildSiliconCard(Report.Test t) {
        siliconCard.removeAllViews();
        if (t.tensor.isEmpty()) {
            siliconCard.setVisibility(View.GONE);
            return;
        }
        siliconCard.setVisibility(View.VISIBLE);
        siliconCard.addView(Ui.text(this, "The silicon", 19, Ui.TEXT, true));
        Report.TensorRun worst = t.worstTensor();
        boolean allExact = t.allExact();
        int c = worst != null ? Ui.WARN : allExact ? Ui.GOOD : Ui.DIM;
        TextView head = Ui.text(this, "Tensor unit: " + (t.aiAnswer == null ? "see the report" : t.aiAnswer), 16, c, true);
        head.setPadding(0, Ui.dp(this, 4), 0, Ui.dp(this, 6));
        siliconCard.addView(head);
        int upTo = t.exactUpTo();
        String what = worst != null ? (upTo > 0 ? " Up to " + upTo + " channels it gave exact values." : "")
                + " Wider, a few values came out wrong, always at the same few places:"
                : allExact ? " Every width tested gave exact values." : " Not every width could be tested (below).";
        siliconCard.addView(Ui.text(this, "The tensor unit is the part AI models use; frame generation does not use it. These chips are sold with a partly "
                + "good NPU." + what, 14, Ui.DIM, false));
        if (worst != null) {
            SiliconView grid = new SiliconView(this);
            grid.set(worst);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            lp.topMargin = Ui.dp(this, 12);
            lp.bottomMargin = Ui.dp(this, 6);
            siliconCard.addView(grid, lp);
            siliconCard.addView(Ui.text(this, "Each block is one output channel of the test's " + worst.channels + "-channel layers: the 8x8 lanes the unit "
                    + "computes in. Red: a lane that gave wrong values. Green: channels 1 to 16. Grey: the channels beyond."
                    + (worst.affected > worst.places.size() ? " (The report lists the first " + worst.places.size() + " of " + worst.affected + " places.)" : ""),
                    12, Ui.DIM, false));
        }
        TextView h = Ui.text(this, "By width", 15, Ui.TEXT, true);
        h.setPadding(0, Ui.dp(this, 12), 0, Ui.dp(this, 4));
        siliconCard.addView(h);
        for (Report.TensorRun r : t.tensor) {
            String line;
            if (r.exact) {
                line = String.format(Locale.ROOT, "%d channels: exact, all %.1f million values", r.channels, r.millions);
            } else if (r.wrong > 0) {
                line = String.format(Locale.ROOT, "%d channels: %,d of %.1f million values wrong (1 in %,d)%s", r.channels, r.wrong, r.millions, r.oneIn,
                        r.affected >= 0 ? String.format(Locale.ROOT, ", at %d of %,d places", r.affected, r.total) : "");
            } else {
                line = r.channels + " channels: " + r.other;
            }
            siliconCard.addView(Ui.text(this, line, 14, r.exact ? Ui.GOOD : r.wrong > 0 ? Ui.WARN : Ui.DIM, false));
            for (String n : r.notes) {
                siliconCard.addView(Ui.text(this, "    " + n, 12, Ui.DIM, false));
            }
        }
        if (t.qnn != null) {
            siliconCard.addView(Ui.text(this, t.qnn, 12, Ui.DIM, false));
        }
    }

    // ---- reports

    private void renderReports() {
        reportsRow.removeAllViews();
        String[][] names = {{"check", "Check"}, {"on", "Switch-on"}, {"test", "Self-test"}};
        for (String[] n : names) {
            String text = work.report(n[0]);
            if (text.trim().isEmpty()) {
                text = Work.shown(work.log(n[0]));
            }
            final String shown = text;
            Button b = Ui.button(this, n[1], v -> showReport(n[1], shown));
            b.setEnabled(!shown.trim().isEmpty() && !n[0].equals(running));
            reportsRow.addView(b);
        }
    }

    private void showReport(String title, String text) {
        ScrollView s = new ScrollView(this);
        TextView t = Ui.mono(this, text);
        t.setTextColor(Ui.TEXT);
        int p = Ui.dp(this, 16);
        t.setPadding(p, p, p, p);
        s.addView(t);
        new AlertDialog.Builder(this).setTitle(title + " report").setView(s).setNegativeButton("Close", null).setPositiveButton("Share", (d, w) -> {
            Intent i = new Intent(Intent.ACTION_SEND);
            i.setType("text/plain");
            i.putExtra(Intent.EXTRA_SUBJECT, "Thor NPU " + title.toLowerCase(Locale.ROOT) + " report");
            i.putExtra(Intent.EXTRA_TEXT, text);
            startActivity(Intent.createChooser(i, "Share the report"));
        }).show();
    }

    // ---- without the app's buttons

    /** The three files into Download, for the settings menu. This app's own earlier copies go first, so that no old one is left to be picked. */
    private void saveToDownload() {
        worker.execute(() -> {
            StringBuilder done = new StringBuilder();
            String error = null;
            for (String name : new String[] {"thor-npu-check.sh", "thor-npu-on.sh", "thor-npu-test.sh"}) {
                try {
                    // (without a storage permission, Android shows an app only the files it put there itself)
                    getContentResolver().delete(MediaStore.Downloads.EXTERNAL_CONTENT_URI, MediaStore.Downloads.DISPLAY_NAME + "=?", new String[] {name});
                    ContentValues v = new ContentValues();
                    v.put(MediaStore.Downloads.DISPLAY_NAME, name);
                    v.put(MediaStore.Downloads.MIME_TYPE, "application/octet-stream");
                    Uri u = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
                    if (u == null) {
                        throw new java.io.IOException("Android gave no place for " + name);
                    }
                    try (InputStream in = getAssets().open(name); OutputStream out = getContentResolver().openOutputStream(u)) {
                        byte[] b = new byte[65536];
                        int n;
                        while ((n = in.read(b)) > 0) {
                            out.write(b, 0, n);
                        }
                    }
                    done.append(done.length() > 0 ? ", " : "").append(name);
                } catch (Exception e) {
                    error = message(e);
                }
            }
            final String msg = error == null ? "Saved to Download: " + done : "Not all saved (" + error + ")";
            ui.post(() -> Toast.makeText(this, msg, Toast.LENGTH_LONG).show());
        });
    }

    private LinearLayout about() {
        LinearLayout a = Ui.card(this, "About");
        StringBuilder s = new StringBuilder();
        s.append("Thor NPU ").append(BuildInfo.VERSION).append(", built from ").append(BuildInfo.COMMIT).append(".\n\n");
        s.append("It runs the unlock's own files, the same bytes as its download, through the Thor's own root service (the one behind Thor settings > "
                + "Run script as Root). Their sha256:\n");
        for (String[] f : BuildInfo.ASSETS) {
            if (f[0].startsWith("thor-npu-")) {
                s.append("  ").append(f[0]).append("  ").append(f[1], 0, 16).append("...\n");
            }
        }
        s.append("\nThis app has no internet permission and asks for no storage permission. Lossless.dll stays in the app's own folder; Remove deletes "
                + "it. Nothing starts at boot.\n\nGPL-3.0-or-later. The frame generation engine in the self-test is github.com/daniel-h-0/lsfg-hexagon.");
        a.addView(Ui.text(this, s, 13, Ui.DIM, false));
        a.addView(Ui.button(this, "Save the three files to Download", v -> saveToDownload()));
        return a;
    }

    private static long parseLong(String s) {
        try {
            return Long.parseLong(s == null ? "" : s.trim());
        } catch (NumberFormatException e) {
            return -1;
        }
    }
}
