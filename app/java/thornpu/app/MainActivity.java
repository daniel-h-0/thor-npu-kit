package thornpu.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Dialog;
import android.app.Presentation;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentUris;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.hardware.display.DisplayManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.provider.Settings;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.util.Log;
import android.view.Display;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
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
 * Thor NPU Kit: the kit's three scripts (check, switch on, self-test) from buttons, with the Thor's state at a glance, a confirmation in place
 * before each step, its lines while it runs, and its answer; then the self-test's pictures and the tensor unit's faults drawn. It runs the very
 * files the kit hands out, through the same root service as Thor settings' Run script as Root.
 *
 * With both screens (the default, when the app is open on the upper screen and a second screen exists), the upper screen shows the state and the
 * results, and the lower one the steps and the settings, in a Presentation window owned by this activity. Nothing started from the lower screen
 * opens a dialog: a dialog would land on the upper screen. Otherwise everything is on one screen, in two tabs.
 */
public final class MainActivity extends Activity implements SettingsView.Actions, DisplayManager.DisplayListener, DemoPage.Host, DeviceView.Host, ContributeView.Host {
    private static final String TAG = "ThorNpuKit";
    private static final String BOTH = "both_screens";
    private static final int PICK_DLL = 1;
    private static final Map<String, Long> TIMEOUT = new HashMap<>();
    private static final Map<String, String> NAME = new HashMap<>();
    static {
        TIMEOUT.put("check", 2 * 60_000L);
        TIMEOUT.put("on", 6 * 60_000L);
        TIMEOUT.put("test", 15 * 60_000L);
        NAME.put("check", "Check");
        NAME.put("on", "Switch-on");
        NAME.put("test", "Self-test");
    }

    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private boolean destroyed;   // (the UI thread's: after onDestroy no job starts and no job's result is used, the worker being shut down)
    // AYN's maker and model, read without root: off the Thor the app asks the root service for nothing and only reads (Device, Root)
    private final boolean thor = Root.onThor();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private Work work;
    private SharedPreferences prefs;
    private DisplayManager displays;

    // the Thor's state, and the steps
    private Map<String, String> status = Collections.emptyMap();
    private String statusError;
    private boolean statusRead;
    private String running;
    private boolean resumed, started, starting;
    private final Map<String, String> startError = new HashMap<>();
    private String dllError, saveNote;

    // the self-test's results as drawn
    private long shownTest = -1;
    private Bitmap[] pictures;
    private String pictureProblem;

    // the layout: one screen, or both (the steps and settings on the second screen)
    private Presentation lower;
    private boolean dual;
    private String dualNote = "";
    private int losses;
    private boolean refused;   // (the second screen refused the window: no retry until the app is opened again)
    private String linkNote;
    private boolean onSettings;
    private int page;   // the upper screen's page: 0 results (steps+results on one screen), 1 frame gen, 2 upscaling, 3 this device, 4 contribute
    private boolean pageChosen;   // (until a tab is chosen, the app opens on This device off the Thor)
    private String reportStep;

    // the views of the current layout
    private HeaderView header;
    private ResultsView results;
    private SettingsView settings;
    private LinearLayout fallback;
    private TextView fallbackNote, dllLine, contributeStepLink;
    private Button dllChoose, dllRemove;
    private final Map<String, StepView> steps = new HashMap<>();
    private View[] upperViews, lowerViews;
    private Ui.Tabs upperTabs;
    private DemoPage fgPage, upPage;
    private DeviceView device;
    private ContributeView contribute;
    private Submission.DeviceFacts staticFacts;
    private boolean submitting;
    private SubmitClient.Outcome submitOutcome;
    private boolean demoOn;
    private boolean deviceBusy;   // (This device has a question out: the DSP's, or QNN's check)
    private DspInfo dspInfo;
    private QnnCheck qnnCheck;
    private long qnnStamp;
    private String dspFailed, qnnFailed;
    private boolean dspAsking, qnnChecking;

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
            String[] s = work.started(step);
            if (s != null) {
                long t = Math.max(0, (System.currentTimeMillis() - parseLong(s[1])) / 1000);
                v.setState(String.format(Locale.ROOT, "Running %d:%02d", t / 60, t % 60), Ui.INFO);
            }
            v.setLog(Work.shown(log), dual ? 3 : 10);
            if (dual && results != null) {
                results.setLive(NAME.get(step) + ", running", Work.shown(log));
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
        staticFacts = DeviceView.collectFacts();
        String savedDsp = work.dspReport();
        if (!savedDsp.trim().isEmpty()) {
            DspInfo parsedDsp = DspInfo.parse(savedDsp);
            if (parsedDsp.loaded || parsedDsp.why != null) {
                dspInfo = parsedDsp;
            }
        }
        if (thor) {
            String savedQnn = work.qnnReport();
            if (!savedQnn.trim().isEmpty()) {
                QnnCheck parsed = QnnCheck.parse(savedQnn);
                if (parsed.of > 0) {
                    qnnCheck = parsed;
                    qnnStamp = work.qnnReportFile().lastModified();
                }
            }
        }
        prefs = getSharedPreferences("settings", MODE_PRIVATE);
        displays = getSystemService(DisplayManager.class);
        getWindow().getDecorView().setBackgroundColor(Ui.BACKGROUND);
        upperPage();
        render();   // (the steps stay switched off until the Thor's state is read)
    }

    @Override
    protected void onStart() {
        super.onStart();
        BootJob.visible++;
        started = true;
        losses = 0;
        refused = false;
        displays.registerDisplayListener(this, ui);
        applyLayout();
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
        stopDemos();   // (a demo runs only while it is seen)
        super.onPause();
    }

    @Override
    protected void onStop() {
        BootJob.visible--;
        started = false;
        displays.unregisterDisplayListener(this);
        dropLower();   // (a Presentation is not hidden with its activity: it would stay over the lower screen)
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        destroyed = true;
        dropLower();
        worker.shutdown();
        super.onDestroy();
    }

    /** Work for the worker thread (from the UI thread); none once the activity is destroyed. */
    private void inBackground(Runnable r) {
        if (!destroyed) {
            worker.execute(r);
        }
    }

    /** A worker job's result, back on the UI thread; dropped once the activity is destroyed (it would start more work on a shut-down worker). */
    private void onUi(Runnable r) {
        ui.post(() -> {
            if (!destroyed) {
                r.run();
            }
        });
    }

    // ---- one screen or both

    @Override
    public void onDisplayAdded(int id) {
        if (started) {
            applyLayout();
        }
    }

    @Override
    public void onDisplayRemoved(int id) {
        if (started) {
            applyLayout();
        }
    }

    @Override
    public void onDisplayChanged(int id) {
        if (started) {
            applyLayout();
        }
    }

    /** The second screen to use, or null with the reason in dualNote. */
    private Display otherScreen() {
        if (!prefs.getBoolean(BOTH, true)) {
            dualNote = "Off: everything on this screen.";
            return null;
        }
        Display mine = getDisplay();
        if (mine != null && mine.getDisplayId() != Display.DEFAULT_DISPLAY) {
            dualNote = "On, but the app is open on the lower screen. Open it on the upper one to use both.";
            return null;
        }
        if (refused) {
            return null;   // (dualNote still says why)
        }
        if (losses >= 2) {
            dualNote = "On, but the lower screen closed the app's window twice. Reopen the app to try again.";
            return null;
        }
        // The Thor's lower panel by its size (1240 x 1080), so that a monitor on the dock is never taken for it
        Display lower = null;
        int found = 0;
        for (Display d : displays.getDisplays(DisplayManager.DISPLAY_CATEGORY_PRESENTATION)) {
            Display.Mode mode = d.getMode();
            int w = mode.getPhysicalWidth(), h = mode.getPhysicalHeight();
            if (d.getDisplayId() != Display.DEFAULT_DISPLAY && Math.min(w, h) == 1080 && Math.max(w, h) == 1240) {
                lower = d;
                found++;
            }
        }
        if (found == 1) {
            return lower;
        }
        dualNote = found == 0 ? "On, but the lower screen wasn't found." : "On, but more than one screen looks like the lower one.";
        return null;
    }

    /** Puts the layout in order: both screens when wanted and possible, else one. Builds views only when the layout changes. */
    private void applyLayout() {
        if (!started) {
            return;   // (a post that arrived after onStop: onStart puts the layout in order)
        }
        Display other = otherScreen();
        if (other != null && lower != null && lower.getDisplay().getDisplayId() == other.getDisplayId() && dual) {
            return;
        }
        if (other == null && lower == null && !dual && header != null) {
            renderSettings();
            return;
        }
        dropLower();
        if (other != null) {
            Presentation p = new Presentation(this, other, android.R.style.Theme_Material_NoActionBar_Fullscreen);
            p.setCancelable(false);
            p.setOnKeyListener((d, code, e) -> {   // (Back on the lower screen leaves the app, as it would on the upper one)
                if (code == KeyEvent.KEYCODE_BACK && e.getAction() == KeyEvent.ACTION_UP) {
                    finish();
                    return true;
                }
                return false;
            });
            p.setOnDismissListener(d -> {
                if (d == lower) {   // (it went by itself: the screen went away or refused it)
                    lower = null;
                    losses++;
                    Log.w(TAG, "the lower screen's window went away (" + losses + ")");
                    if (started) {
                        ui.post(this::applyLayout);
                    }
                }
            });
            p.setContentView(lowerPage(p.getContext()));
            try {
                p.show();
                lower = p;
                dualNote = "Results on the upper screen; steps and settings on the lower one.";
            } catch (WindowManager.InvalidDisplayException | WindowManager.BadTokenException e) {
                Log.w(TAG, "no window on the lower screen", e);
                dualNote = "On, but the lower screen refused the app's window (" + message(e) + ").";
                refused = true;
            }
        }
        if (lower == null && prefs.getBoolean(BOTH, true)) {
            Log.w(TAG, "both screens wanted, one in use: " + dualNote);
        }
        dual = lower != null;
        upperPage();
        render();
    }

    private void dropLower() {
        Presentation p = lower;
        lower = null;
        if (p != null) {
            try {
                p.dismiss();
            } catch (RuntimeException e) {
                Log.w(TAG, "the lower screen's window did not close", e);
            }
        }
    }

    private static ScrollView scroll(Context c, View content) {
        ScrollView s = new ScrollView(c);
        s.setFillViewport(true);
        content.setPadding(content.getPaddingLeft(), content.getPaddingTop(), content.getPaddingRight(), Ui.dp(c, 24));
        s.addView(content);
        return s;
    }

    private static LinearLayout.LayoutParams fill() {
        return new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1);
    }

    /**
     * This activity's window: the state, then tabs. With both screens: the results and the two live demos (the steps and settings are on the
     * lower screen). On one screen all of it in one row of tabs: the steps with the results, the two demos, the settings.
     */
    private void upperPage() {
        header = new HeaderView(this, v -> readStatus());
        results = new ResultsView(this);
        // (what the pages being replaced have to say about a demo the app stopped: with both screens they are rebuilt at every return to the app)
        String fgLeft = fgPage == null ? null : fgPage.handOver(), upLeft = upPage == null ? null : upPage.handOver();
        fgPage = new DemoPage(this, DemoLink.FG, this);
        upPage = new DemoPage(this, DemoLink.UP, this);
        fgPage.told(fgLeft);
        upPage.told(upLeft);
        device = new DeviceView(this, this);
        contribute = new ContributeView(this, this);
        shownTest = -1;
        if (!thor && !pageChosen) {
            page = 3;
        }
        LinearLayout root = Ui.column(this);
        int p = Ui.dp(this, 16);
        root.setPadding(p, p, p, 0);
        root.addView(header);
        if (dual) {
            upperViews = new View[] {scroll(this, results), fgPage, upPage, scroll(this, device), scroll(this, contribute)};
            Ui.Tabs[] holder = new Ui.Tabs[1];
            root.addView(tabbed(this, new String[] {"Results", "Frame generation", "Upscaling", "This device", "Contribute"}, upperViews, page, k -> {
                page = k;
                pageChosen = true;
                showTabs();
            }, holder), fill());
            upperTabs = holder[0];
        } else {
            LinearLayout first = Ui.column(this);
            first.addView(stepsCard(this));
            first.addView(results);
            settings = new SettingsView(this, this, thor);
            upperViews = new View[] {scroll(this, first), fgPage, upPage, scroll(this, device), scroll(this, contribute), scroll(this, settings)};
            Ui.Tabs[] holder = new Ui.Tabs[1];
            root.addView(tabbed(this, new String[] {"NPU", "Frame generation", "Upscaling", "This device", "Contribute", "Settings"}, upperViews,
                    onSettings ? 5 : page, k -> {
                onSettings = k == 5;
                page = onSettings ? 0 : k;
                pageChosen = true;
                showTabs();
            }, holder), fill());
            upperTabs = holder[0];
            lowerViews = null;
        }
        setContentView(root);
        showTabs();
    }

    /** The lower screen's window: the steps and settings in tabs, built with that window's own context (its density and theme). */
    private View lowerPage(Context c) {
        LinearLayout root = Ui.column(c);
        root.setBackgroundColor(Ui.BACKGROUND);
        int p = Ui.dp(c, 12);
        root.setPadding(p, p, p, 0);
        settings = new SettingsView(c, this, thor);
        lowerViews = new View[] {scroll(c, stepsCard(c)), scroll(c, settings)};
        root.addView(tabbed(c, new String[] {"Steps", "Settings"}, lowerViews, onSettings ? 1 : 0, k -> {
            onSettings = k == 1;
            showTabs();
        }, null), fill());
        return root;
    }

    /** A row of tabs over its pages, one shown at a time; the row scrolls sideways if the window is too narrow for it. */
    private static View tabbed(Context c, String[] names, View[] views, int selected, java.util.function.IntConsumer chosen, Ui.Tabs[] outTabs) {
        LinearLayout root = Ui.column(c);
        FrameLayout pages = new FrameLayout(c);
        for (View v : views) {
            pages.addView(v);
        }
        Ui.Tabs tabs = new Ui.Tabs(c, names, chosen);
        if (outTabs != null && outTabs.length > 0) {
            outTabs[0] = tabs;
        }
        tabs.setPadding(0, Ui.dp(c, 4), 0, Ui.dp(c, 4));
        tabs.select(selected, false);
        HorizontalScrollView strip = new HorizontalScrollView(c);
        strip.setHorizontalScrollBarEnabled(false);
        strip.addView(tabs);
        root.addView(strip);
        root.addView(pages, fill());
        return root;
    }

    /** Shows the chosen page of each window; a demo whose page is not shown stops. */
    private void showTabs() {
        int up = dual ? page : onSettings ? 5 : page;
        if (upperViews != null) {
            for (int i = 0; i < upperViews.length; i++) {
                upperViews[i].setVisibility(i == up ? View.VISIBLE : View.GONE);
            }
        }
        if (dual && lowerViews != null) {
            for (int i = 0; i < lowerViews.length; i++) {
                lowerViews[i].setVisibility(i == (onSettings ? 1 : 0) ? View.VISIBLE : View.GONE);
            }
        }
        if (fgPage != null && up != 1) {
            fgPage.stop(DemoPage.LEFT_TAB);
        }
        if (upPage != null && up != 2) {
            upPage.stop(DemoPage.LEFT_TAB);
        }
    }

    private void stopDemos() {
        if (fgPage != null) {
            fgPage.stop(DemoPage.LEFT_APP);
        }
        if (upPage != null) {
            upPage.stop(DemoPage.LEFT_APP);
        }
    }

    // ---- the live demos (DemoPage.Host)

    @Override
    public Work work() {
        return work;
    }

    @Override
    public String blocked(int kind) {
        if (!thor) {
            return "The demos run on supported AYN handhelds (AYN Thor, Odin2 Portal) only.";
        }
        if (!statusRead) {
            return "Reading device state...";
        }
        if (!rootOk()) {
            return "The demo needs the root service.";
        }
        if (!npuOn()) {
            return "Switch the NPU on first (" + (dual ? "Steps, on the lower screen" : "the NPU tab") + ").";
        }
        if (running != null || status.containsKey("busy_on") || status.containsKey("busy_test")) {
            return "A step is at work. The demo waits for it.";
        }
        if (deviceBusy) {
            return "This device has a question out to the NPU. The demo waits for its answer.";
        }
        if (kind == DemoLink.UP && !BuildInfo.QNN) {
            return "This build of the app carries no Qualcomm QNN runtime, which the upscaler runs on (built without app\\build.ps1 -Qairt).";
        }
        if (kind == DemoLink.FG && !work.dll().isFile()) {
            return "Frame generation needs your Lossless.dll (from Lossless Scaling): choose it under Self-test" + (dual ? ", on the lower screen." : ", in the NPU tab.");
        }
        DemoPage other = kind == DemoLink.FG ? upPage : fgPage;
        if (other != null && other.running()) {
            return "The other demo is running.";
        }
        return null;
    }

    // ---- this device (DeviceView.Host)

    @Override
    public String probeBlocked() {
        if (!thor) {
            // another AYN device: its compute DSP may be switched off, which this app cannot see without root, and whether the query is
            // safe against a stopped one is not known on that kernel family (where a refused start panics the kernel). Other makers: asked.
            return Device.isOtherAyn(Build.MANUFACTURER, Build.MODEL)
                    ? "Not asked on unsupported AYN devices (only AYN Thor and Odin2 Portal are supported). Their compute DSP may be switched off, which an app cannot see without "
                      + "root, and whether the query is safe against a switched-off DSP is not known on their kernel. The facts above need no DSP."
                    : null;
        }
        if (!statusRead) {
            return "Reading device state...";
        }
        if (!rootOk()) {
            return "Without the root service the NPU's state is unknown, and the kit asks the DSP only while the NPU is on.";
        }
        if (!npuOn()) {
            return "Switch the NPU on first: the kit doesn't ask a stopped DSP.";
        }
        if (running != null || demoOn || status.containsKey("busy_on") || status.containsKey("busy_test")) {
            return "A step or demo is at work. Ask when it is done.";
        }
        return null;
    }

    @Override
    public String qnnBlocked() {
        if (!thor) {
            return "On supported AYN handhelds (AYN Thor, Odin2 Portal) only in this version: the check puts code on the compute DSP.";
        }
        if (!BuildInfo.QNN) {
            return "This build of the app carries no Qualcomm QNN runtime (built without app\\build.ps1 -Qairt).";
        }
        return probeBlocked();   // (the NPU on, its state read through the root service, nothing at work)
    }

    @Override
    public boolean dspAsking() {
        return dspAsking;
    }

    @Override
    public boolean qnnChecking() {
        return qnnChecking;
    }

    @Override
    public DspInfo dspResult() {
        return dspInfo;
    }

    @Override
    public String dspFailed() {
        return dspFailed;
    }

    @Override
    public QnnCheck qnnResult() {
        return qnnCheck;
    }

    @Override
    public long qnnStamp() {
        return qnnStamp;
    }

    @Override
    public String qnnFailed() {
        return qnnFailed;
    }

    @Override
    public void askDsp() {
        if (deviceBusy || probeBlocked() != null) {
            return;
        }
        dspAsking = true;
        dspFailed = null;
        deviceBusy = true;
        render();
        ProbeService.ask(this, ui, ProbeService.DSP, text -> {
            dspAsking = false;
            deviceBusy = qnnChecking;
            dspInfo = DspInfo.parse(text);
            if (dspInfo.loaded || dspInfo.why != null) {
                work.saveDspReport(text);
            }
            if (!destroyed && header != null) {
                render();
            }
        }, why -> {
            dspAsking = false;
            deviceBusy = qnnChecking;
            dspFailed = why;
            if (!destroyed && header != null) {
                render();
            }
        });
    }

    @Override
    public void checkQnn() {
        if (deviceBusy || qnnBlocked() != null) {
            return;
        }
        qnnChecking = true;
        qnnFailed = null;
        deviceBusy = true;
        render();
        ProbeService.ask(this, ui, ProbeService.QNN, text -> {
            qnnChecking = false;
            deviceBusy = dspAsking;
            QnnCheck parsed = QnnCheck.parse(text);
            qnnCheck = parsed;
            if (parsed.of > 0) {
                work.saveQnnReport(text, status.get("firmware"));
                qnnStamp = work.qnnReportFile().lastModified();
            } else {
                qnnStamp = 0;
            }
            if (!destroyed && header != null) {
                render();
            }
        }, why -> {
            qnnChecking = false;
            deviceBusy = dspAsking;
            qnnFailed = why;
            if (!destroyed && header != null) {
                render();
            }
        });
    }

    @Override
    public void shareDevice(String text) {
        Intent i = new Intent(Intent.ACTION_SEND);
        i.setType("text/plain");
        i.putExtra(Intent.EXTRA_SUBJECT, "Thor NPU Kit: this device");
        i.putExtra(Intent.EXTRA_TEXT, text);
        startActivity(Intent.createChooser(i, "Share what this device said"));
    }

    @Override
    public void openContribute() {
        onSettings = false;
        page = 4;
        pageChosen = true;
        if (upperTabs != null) {
            upperTabs.select(4, false);
        }
        showTabs();
        if (contribute != null) {
            contribute.refresh();
        }
    }

    // ---- community dataset contribution (ContributeView.Host)

    @Override
    public Submission.Bundle submissionBundle() {
        Submission.Meta meta = new Submission.Meta(BuildInfo.VERSION, BuildInfo.COMMIT, BuildInfo.QNN, BuildInfo.ENGINE, "app");
        Boolean modLoaded = statusRead && rootOk() ? Boolean.valueOf("loaded".equals(status.get("module"))) : null;
        String checkText = thor && !"check".equals(running) ? work.report("check") : null;
        String onText = thor && !"on".equals(running) ? work.report("on") : null;
        String testText = thor && !"test".equals(running) && Work.finished(work.log("test")) ? work.report("test") : null;
        return Submission.build(meta, staticFacts, checkText, onText, modLoaded, testText, dspInfo, thor ? qnnCheck : null, thor ? work.qnnFirmware() : null);
    }

    @Override
    public int submittedMask(String firmwareKey) {
        return prefs == null ? 0 : prefs.getInt("sub_mask_" + firmwareKey, 0);
    }

    @Override
    public String submittedHash(String firmwareKey) {
        return prefs == null ? null : prefs.getString("sub_hash_" + firmwareKey, null);
    }

    @Override
    public String submittedKitVersion(String firmwareKey) {
        return prefs == null ? null : prefs.getString("sub_ver_" + firmwareKey, null);
    }

    @Override
    public boolean submitting() {
        return submitting;
    }

    @Override
    public SubmitClient.Outcome submitOutcome() {
        return submitOutcome;
    }

    @Override
    public void submitReport(Submission.Bundle bundle) {
        if (submitting || bundle == null || !bundle.canSubmit()) {
            return;
        }
        String androidId = Settings.Secure.getString(getContentResolver(), Settings.Secure.ANDROID_ID);
        if (androidId == null || androidId.trim().isEmpty()) {
            submitOutcome = new SubmitClient.Outcome(SubmitClient.Outcome.ERROR, 0, "Could not read Android's app-scoped ID for deduplication.");
            render();
            return;
        }
        final String dedupKey = Submission.clientDedupKey(androidId);
        final String ua = "ThorNpuKit/" + BuildInfo.VERSION;
        submitting = true;
        submitOutcome = null;
        render();
        inBackground(() -> {
            SubmitClient.Outcome res = SubmitClient.submit(BuildInfo.INTAKE_URL, ua, dedupKey, bundle);
            onUi(() -> {
                submitting = false;
                submitOutcome = res;
                if (res.accepted() || res.kind == SubmitClient.Outcome.DUPLICATE) {
                    int merged = submittedMask(bundle.firmwareKey) | bundle.sectionMask;
                    prefs.edit()
                            .putInt("sub_mask_" + bundle.firmwareKey, merged)
                            .putString("sub_hash_" + bundle.firmwareKey, bundle.contentHash)
                            .putString("sub_ver_" + bundle.firmwareKey, BuildInfo.VERSION)
                            .apply();
                }
                render();
            });
        });
    }

    @Override
    public void copyReportJson(String json) {
        ClipboardManager cm = getSystemService(ClipboardManager.class);
        if (cm != null) {
            cm.setPrimaryClip(ClipData.newPlainText("Thor NPU Kit anonymous report", json));
            submitOutcome = new SubmitClient.Outcome(SubmitClient.Outcome.CREATED, 0, "Anonymized JSON copied to clipboard.");
            render();
        }
    }

    @Override
    public void shareReportJson(String json) {
        Intent i = new Intent(Intent.ACTION_SEND);
        i.setType("application/json");
        i.putExtra(Intent.EXTRA_SUBJECT, "Thor NPU Kit anonymous report (v1)");
        i.putExtra(Intent.EXTRA_TEXT, json);
        startActivity(Intent.createChooser(i, "Share anonymized JSON report"));
    }

    @Override
    public void openDatasetPage() {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(BuildInfo.DATASET_URL)));
        } catch (ActivityNotFoundException e) {
            submitOutcome = new SubmitClient.Outcome(SubmitClient.Outcome.ERROR, 0, "No browser found. Address: " + BuildInfo.DATASET_URL);
            render();
        }
    }

    @Override
    public void demoRunning(boolean on) {
        ui.post(() -> {
            demoOn = (fgPage != null && fgPage.running()) || (upPage != null && upPage.running());
            if (header != null) {
                render();
            }
        });
    }

    private View stepsCard(Context c) {
        steps.clear();
        LinearLayout card = Ui.card(c, null);
        fallback = Ui.column(c);
        fallback.addView(Ui.text(c, "Or run the scripts from Thor settings > Run script as Root:", 13, Ui.DIM, false));
        LinearLayout row = Ui.row(c);
        row.setPadding(0, Ui.dp(c, 8), 0, Ui.dp(c, 8));
        row.addView(Ui.secondary(c, "Save scripts to Download", v -> saveScripts()), Ui.gapRight(c, 12));
        fallbackNote = Ui.text(c, "", 13, Ui.DIM, false);
        row.addView(fallbackNote, Ui.weight(1));
        fallback.addView(row);
        fallback.setVisibility(View.GONE);
        card.addView(fallback);

        addStep(c, card, 1, "check", "Check", "Reads this Thor. Changes nothing.", "Run");
        addStep(c, card, 2, "on", "Switch on", "Starts the NPU until the next restart. Startup, in the Settings tab, can repeat it after a restart.", "Switch on");
        StepView test = addStep(c, card, 3, "test", "Self-test", "About a minute. Changes nothing.", "Run");
        LinearLayout dll = Ui.row(c);
        dll.setPadding(0, Ui.dp(c, 6), 0, 0);
        dllLine = Ui.text(c, "", 13, Ui.TEXT, false);
        dll.addView(dllLine, Ui.weight(1));
        dllChoose = Ui.secondary(c, "Choose", v -> pickDll());
        dll.addView(dllChoose, Ui.gapRight(c, 8));
        dllRemove = Ui.secondary(c, "Remove", v -> {
            work.dll().delete();
            dllError = null;
            render();
        });
        dll.addView(dllRemove);
        test.extra.addView(dll);

        View sep = new View(c);
        sep.setBackgroundColor(Ui.LINE);
        card.addView(sep, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, Math.max(1, Ui.dp(c, 1))));
        contributeStepLink = Ui.link(c, "Contribute anonymous results to the public dataset →", v -> openContribute());
        contributeStepLink.setPadding(0, Ui.dp(c, 10), 0, Ui.dp(c, 2));
        contributeStepLink.setVisibility(View.GONE);
        card.addView(contributeStepLink);
        return card;
    }

    private StepView addStep(Context c, LinearLayout card, int n, String step, String title, String about, String label) {
        if (n > 1) {
            View line = new View(c);
            line.setBackgroundColor(Ui.LINE);
            card.addView(line, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, Math.max(1, Ui.dp(c, 1))));
        }
        StepView v = new StepView(c, n, step, title, about, label, b -> ask(step));
        steps.put(step, v);
        card.addView(v);
        return v;
    }

    // ---- settings

    @Override
    public void bothScreens(boolean on) {
        prefs.edit().putBoolean(BOTH, on).apply();
        onSettings = true;
        losses = 0;
        refused = false;
        ui.post(this::applyLayout);   // (not inside the switch's own callback: its window may be the one that goes)
    }

    @Override
    public void openGitHub() {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(SettingsView.GITHUB)));
        } catch (ActivityNotFoundException e) {
            linkNote = "No browser found. The address: " + SettingsView.GITHUB;
            renderSettings();
        }
    }

    private boolean canAutomate() {
        if (!thor || !rootOk() || BootJob.busy || running != null || demoOn || deviceBusy
                || !getSystemService(android.os.UserManager.class).isSystemUser()) return false;
        return startConfirmed();
    }

    /** This app's own Switch on of this boot ended well, and the NPU it started is running. */
    private boolean startConfirmed() {
        String[] start = work.started("on");
        return start != null && BootPolicy.confirmed(status, start[0], Work.exitCode(work.log("on")));
    }

    /** What is at work now that the Startup switch waits for (as canAutomate() does), or null. */
    private String startupWaits() {
        if (running != null) {
            return "A step is at work. This option waits for it.";
        }
        if (demoOn) {
            return "A live demo is running" + (dual ? " on the upper screen" : "") + ". Stop it first.";
        }
        if (deviceBusy) {
            return "This device has a question out to the NPU" + (dual ? " on the upper screen" : "") + ". This option waits for its answer.";
        }
        return null;
    }

    @Override public void automaticStart(boolean on) {
        if (!on) {
            BootJob.disable(this, "Off. The current session is unchanged.");
            renderSettings();
            return;
        }
        renderSettings();
        if (!canAutomate()) return;
        new AlertDialog.Builder(this).setTitle("Switch on after restart?")
                .setMessage("After you unlock the device, the kit can run Check and Switch on through AYN’s root service. "
                        + "It waits at least two minutes, or 75 seconds on a supported Thor when Android’s NPU startup has finished. "
                        + "A refused start can reboot the device. "
                        + "An unexpected restart or failed check turns this option off.\n\n"
                        + "Use only one tool to start the NPU. You can leave AynRamScript’s RAM autostart on. "
                        + "Add the Kit to AYN’s App whitelist to protect it from Clear all.")
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Enable", (dialog, which) -> {
                    if (canAutomate() && !BootJob.enable(this, status.get("boot"))) {
                        BootJob.disable(this, "Could not save the setting.");
                    }
                    renderSettings();
                }).show();
    }

    private void renderSettings() {
        if (settings != null) {
            if (thor) {
                boolean enabled = BootJob.enabled(this), ready = canAutomate();
                String note = BootJob.note(this, status.get("boot"));
                String hint = enabled ? "Turn off to skip future starts. The current session stays on."
                        : ready ? "Optional. The kit checks compatibility again on each normal restart."
                        : BootPolicy.lockedHint(statusRead, rootOk(), getSystemService(android.os.UserManager.class).isSystemUser(),
                                startConfirmed(), startupWaits());
                settings.setAutomatic(enabled, !BootJob.busy && (enabled || ready),
                        BootJob.busy ? "Checking this boot…" : note.isEmpty() ? hint : note + " " + hint);
            }
            settings.setBoth(prefs.getBoolean(BOTH, true), dualNote);
            settings.setSaveNote(saveNote);
            settings.setLinkNote(dual ? "Opens on the upper screen." : null, linkNote);
        }
    }

    // ---- the Thor's state

    private void readStatus() {
        if (!thor) {
            statusRead = true;
            status = Collections.emptyMap();
            statusError = null;
            render();
            return;
        }
        if (BootJob.busy) {
            renderSettings();
            ui.postDelayed(() -> { if (resumed && !destroyed) readStatus(); }, 500);
            return;
        }
        inBackground(() -> {
            Map<String, String> s = null;
            String error = null;
            try {
                s = work.status();
            } catch (Exception e) {
                error = message(e);
            }
            final Map<String, String> got = s;
            final String why = error;
            onUi(() -> {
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
        renderHeader();
        renderSteps();
        renderResults();
        renderSettings();
        if (fgPage != null) {
            fgPage.render();
            upPage.render();
        }
        if (device != null) {
            device.refresh();
        }
        if (contribute != null) {
            contribute.refresh();
        }
        if (contributeStepLink != null) {
            boolean showLink = thor && Report.check(work.report("check")) != null;
            contributeStepLink.setVisibility(showLink ? View.VISIBLE : View.GONE);
        }
    }

    private void renderHeader() {
        if (!thor) {
            header.set("Unsupported device", Ui.WARN, Build.MANUFACTURER + " " + Build.MODEL
                    + (Build.SOC_MODEL.isEmpty() || Build.UNKNOWN.equals(Build.SOC_MODEL) ? "" : "  ·  " + Build.SOC_MODEL));
            header.problem("This kit switches on and tests the NPU on supported AYN handhelds (AYN Thor and Odin2 Portal). Here it changes nothing and asks for no root access: its steps and "
                    + "demos stay off. This device shows what any app can read about this chip"
                    + (Device.isOtherAyn(Build.MANUFACTURER, Build.MODEL) ? " (on unsupported AYN devices it does not ask the compute DSP)."
                       : " and its compute DSP."), Ui.INFO);
            return;
        }
        if (!statusRead) {
            header.set("Reading...", Ui.DIM, "");
            return;
        }
        if (!rootOk()) {
            header.set("No root access", Ui.BAD, "");
            header.problem("The app can't reach AYN's root service" + (statusError == null ? "" : " (" + statusError + ")")
                    + ". If Force SELinux is on in AYN settings, the kit needs it off. Then tap Refresh.", Ui.BAD);
            return;
        }
        String entry = status.getOrDefault("npu_entry", "");
        String processor = status.getOrDefault("npu_processor", "");
        String chip;
        int color;
        if ("running".equals(processor)) {
            chip = "loaded".equals(status.get("module")) ? "NPU on (by the kit)" : "NPU on";
            color = Ui.GOOD;
        } else if (!processor.isEmpty()) {
            chip = "NPU stopped";
            color = Ui.WARN;
        } else if (entry.endsWith(" no")) {
            chip = "NPU off";
            color = Ui.WARN;
        } else if (entry.isEmpty()) {
            chip = "No NPU";
            color = Ui.BAD;
        } else {
            chip = "NPU not ready";
            color = Ui.WARN;
        }
        StringBuilder facts = new StringBuilder(status.getOrDefault("model", "Thor"));
        java.util.regex.Matcher m = java.util.regex.Pattern.compile("_V(\\d[\\d.]*)").matcher(status.getOrDefault("firmware", ""));
        if (m.find()) {
            facts.append("  ·  firmware ").append(m.group(1));
        }
        long up = parseLong(status.get("uptime"));
        if (up >= 0) {
            facts.append("  ·  restarted ").append(up < 3600 ? (up / 60) + " min ago" : (up / 3600) + " h " + (up % 3600 / 60) + " min ago");
        }
        header.set(chip, color, facts.toString());

        if ("Enforcing".equals(status.get("selinux"))) {
            header.problem("Force SELinux is on in AYN settings. Switching the NPU on needs it off (which lowers Android's protection).", Ui.BAD);
        }
        String kernel = status.getOrDefault("kernel", "");
        if (!(kernel.startsWith("5.15.") && kernel.contains("android13-8"))) {
            header.problem("Kernel " + kernel + " isn't the one the kit is made for (5.15, android13-8).", Ui.WARN);
        }
        if (entry.isEmpty()) {
            header.problem("No NPU entry found: the kit can't work on this device.", Ui.BAD);
        }
        for (String[] b : new String[][] {{"on", "switch-on"}, {"test", "self-test"}}) {
            if (status.containsKey("busy_" + b[0])) {
                header.problem("The " + b[1] + "'s lock is held: a run is at work, or one was stopped hard (the next restart clears it).", Ui.INFO);
            }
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
        fallback.setVisibility(thor && statusRead && !rootOk() ? View.VISIBLE : View.GONE);
        fallbackNote.setText(saveNote == null ? "" : saveNote);
        boolean ok = thor && rootOk() && running == null && !demoOn && !deviceBusy;
        for (String step : Work.STEPS) {
            renderStep(step, steps.get(step));
        }
        StepView check = steps.get("check"), on = steps.get("on"), test = steps.get("test");
        check.button.setEnabled(ok);
        boolean permissive = "Permissive".equals(status.get("selinux"));
        boolean checked = ok && work.checkedForBoot(status.get("boot"));   // (a Check of this boot that found the NPU off or stopped, and fit to start)
        on.button.setEnabled(checked && permissive && !npuOn() && !status.containsKey("busy_on"));
        test.button.setEnabled(ok && npuOn() && !status.containsKey("busy_test"));
        check.setNote(statusRead && !rootOk() ? "Needs the root service." : null);
        on.setNote(npuOn() ? onNote() : !ok ? null : !permissive ? "Needs Force SELinux off." : !checked ? "Run Check first (once after every restart)." : null);
        test.setNote(rootOk() && !npuOn() ? "Switch the NPU on first." : null);
        if (!thor) {
            for (StepView v : steps.values()) {
                v.setNote("For AYN Thor and Odin2 Portal only.");
            }
        }
        if (demoOn && running == null) {
            for (StepView v : steps.values()) {
                v.setNote("A live demo is running" + (dual ? " on the upper screen" : "") + ". Stop it first.");
            }
        } else if (deviceBusy && running == null) {
            for (StepView v : steps.values()) {
                v.setNote("This device has a question out to the NPU" + (dual ? " on the upper screen" : "") + ". The steps wait for its answer.");
            }
        }
        for (StepView v : steps.values()) {
            if (!v.button.isEnabled() && v.confirming()) {
                v.hideConfirm();
            }
        }
        boolean dll = work.dll().isFile();
        dllLine.setText(dllError != null ? dllError : dll ? String.format(Locale.ROOT, "Lossless.dll chosen (%.1f MB)", work.dll().length() / 1048576.0)
                : "No Lossless.dll: frame generation is skipped. Pick yours (from Lossless Scaling)" + (dual ? "; the picker opens on the upper screen." : "."));
        dllLine.setTextColor(dllError != null ? Ui.WARN : dll ? Ui.TEXT : Ui.DIM);
        dllChoose.setText(dll ? "Change" : "Choose");
        dllChoose.setEnabled(thor && !"test".equals(running));   // (off the Thor nothing would read it)
        dllRemove.setVisibility(dll ? View.VISIBLE : View.GONE);
        dllRemove.setEnabled(!"test".equals(running));
    }

    /**
     * Under Switch on while the NPU is on: where the start after a restart is set. Only for an NPU the kit's own module started: one that
     * something else starts is left to that.
     */
    private String onNote() {
        if (!"loaded".equals(status.get("module"))) {
            return "The NPU is on.";
        }
        // ("the Settings tab": this card's own notes name Thor settings too, which is another place)
        return BootJob.enabled(this) ? "The NPU is on. Startup, in the Settings tab, is set to switch it on after a restart."
                : "The NPU is on. Startup, in the Settings tab, can switch it on after a restart.";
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

    private static String sentence(String s) {
        if (s == null || s.isEmpty()) {
            return s;
        }
        return Character.toUpperCase(s.charAt(0)) + s.substring(1);
    }

    private void renderStep(String step, StepView v) {
        String[] s = work.started(step);
        String log = work.log(step);
        if (step.equals(running)) {
            if (!starting && s != null) {
                long t = Math.max(0, (System.currentTimeMillis() - parseLong(s[1])) / 1000);
                v.setState(String.format(Locale.ROOT, "Running %d:%02d", t / 60, t % 60), Ui.INFO);
            } else {
                v.setState("Starting", Ui.INFO);
            }
            v.setAnswer(null, 0);
            v.setLog(starting ? "" : Work.shown(log), dual ? 3 : 10);
            v.setReport(null, null);
            return;
        }
        String error = startError.get(step);
        if (error != null) {
            v.setState("Didn't start", Ui.BAD);
            v.setAnswer(error, Ui.BAD);
            v.setLog("", 0);
            v.setReport(null, null);
            return;
        }
        if (s == null) {
            v.setState("", Ui.DIM);
            v.setAnswer(null, 0);
            v.setLog("", 0);
            v.setReport(null, null);
            return;
        }
        String report = work.report(step);
        String text = report.trim().isEmpty() ? Work.shown(log) : report;
        v.setReport(text.trim().isEmpty() ? null : dual && step.equals(reportStep) ? "Hide report" : "Report", x -> showReport(step));
        if (!Work.finished(log)) {
            boolean restarted = rootOk() && !s[0].equals(status.get("boot"));
            v.setState("Stopped", Ui.WARN);
            v.setAnswer(restarted ? "The Thor restarted during this step." : "No end was seen. Run it again if you like.", Ui.WARN);
            v.setLog(Work.shown(log), dual ? 3 : 10);
            return;
        }
        v.setLog("", 0);
        // (a check or a switch-on says something about the boot it ran in only; a self-test's answer is about the chip, and stays)
        if (!"test".equals(step) && rootOk() && !s[0].equals(status.get("boot"))) {
            v.setState("Before restart", Ui.DIM);
            v.setAnswer("check".equals(step) ? "From before the last restart. Run it again." : "From before the last restart.", Ui.DIM);
            return;
        }
        switch (step) {
            case "check": {
                String a = Report.checkAnswer(text);
                if (a != null && !Report.currentCheck(text)) {
                    // (a check by an older version of the kit: its answer stands in the report, but it says nothing the switch-on can use)
                    v.setState("Older version", Ui.DIM);
                    v.setAnswer("From an older version of the kit. Run it again.", Ui.DIM);
                    break;
                }
                String result = Report.checkResult(text);
                int c = Work.exitCode(log) != 0 ? Ui.WARN : "blocked".equals(result) ? Ui.BAD
                        : "running".equals(result) || "eligible".equals(result) || "offline".equals(result) ? Ui.GOOD : Ui.WARN;
                v.setState(c == Ui.BAD ? "Refused" : c == Ui.GOOD ? "Done" : "Unsure", c);
                v.setAnswer(a == null ? "No answer in the report." : sentence(a), c);
                break;
            }
            case "on": {
                String a = Report.onAnswer(text);
                boolean said = a != null && a.startsWith("ON:"), on = said && npuOn();
                if (said && !on) {
                    a = "It started, but the NPU isn't running now.";
                }
                v.setState(on ? "On" : said ? "Stopped" : "Not on", on ? Ui.GOOD : said ? Ui.WARN : Ui.BAD);
                // (the state beside the name already says on or not on: the answer is the script's sentence without its "ON:" or "NOT ON:")
                v.setAnswer(a == null ? "No answer in the report." : sentence(a.replaceFirst("^(NOT )?ON: ", "")), on ? Ui.GOOD : said ? Ui.WARN : Ui.BAD);
                break;
            }
            default: {
                Report.Test t = Report.test(text);
                if (t.frameAnswer == null) {
                    String early = Report.checkAnswer(text);
                    v.setState("Not tested", Ui.WARN);
                    v.setAnswer(early == null ? "No answer in the report." : sentence(early), Ui.WARN);
                } else {
                    int c = t.frameWorks() ? Ui.GOOD : t.frameAnswer.startsWith("does NOT") ? Ui.BAD : Ui.WARN;
                    v.setState(t.frameWorks() ? "Works" : c == Ui.BAD ? "Fault" : "Done", c);
                    String fg = t.frameAnswer.replace("WORKS", "works").replace("does NOT", "does not").replace("(see above)", "(see the report)");
                    SpannableStringBuilder a = new SpannableStringBuilder("Frame generation: " + fg + ".");
                    String tensor = t.worstTensor() != null ? "Tensor unit fault (affects AI models, not frame generation)."
                            : t.allExact() ? null : t.tensor.isEmpty() ? "The tensor unit wasn't tested." : "The tensor unit was only partly tested.";
                    if (tensor != null) {
                        int at = a.length();
                        a.append(" ").append(tensor);
                        a.setSpan(new ForegroundColorSpan(Ui.WARN), at, a.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                    }
                    v.setAnswer(a, c);
                }
            }
        }
    }

    /** The confirmation, in place: what the step does and changes. */
    private void ask(String step) {
        String m, yes;
        switch (step) {
            case "check":
                m = "Reads the NPU's entry, the firmware and kernel, and whether the kit's module fits. A few seconds.";
                yes = "Run check";
                break;
            case "on":
                m = "Loads a small kernel module and starts the NPU until the next restart. Boot partitions aren't touched; the module and a note of "
                        + "the start stay in /data/local/thor-npu. If the NPU refuses to start, the Thor restarts by itself (crash dumps are off for "
                        + "this boot so it doesn't hang), so save your game first. Tried on one Thor.";
                yes = "Switch on";
                break;
            default:
                m = "Tests the NPU's vector unit, frame generation and tensor unit. About a minute."
                        + (work.dll().isFile() ? "" : " No Lossless.dll is chosen, so frame generation itself is skipped.");
                yes = "Run self-test";
        }
        steps.get(step).showConfirm(m, yes, () -> start(step));
    }

    private void start(String step) {
        if (running != null || demoOn || deviceBusy) {
            return;
        }
        running = step;
        starting = true;
        startError.remove(step);
        reportStep = null;
        render();
        inBackground(() -> {
            String error = null;
            try {
                work.start(step);
            } catch (Exception e) {
                error = message(e);
            }
            final String why = error;
            onUi(() -> {
                starting = false;
                if (why != null) {
                    running = null;
                    startError.put(step, why);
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
            // the name is only for the check below
        }
        if (!name.toLowerCase(Locale.ROOT).endsWith(".dll")) {
            dllError = "That isn't a .dll file. Pick Lossless.dll.";
            render();
            return;
        }
        inBackground(() -> {
            String error = null;
            try (InputStream in = getContentResolver().openInputStream(uri)) {
                work.putDll(in);
            } catch (Exception e) {
                error = message(e);
            }
            final String why = error;
            onUi(() -> {
                dllError = why == null ? null : "Lossless.dll not taken: " + why;
                render();
            });
        });
    }

    // ---- the self-test's results

    private void renderResults() {
        boolean live = dual && running != null;
        results.setLive(live ? NAME.get(running) + (starting ? ", starting" : ", running") : null, live && !starting ? Work.shown(work.log(running)) : "");
        boolean reportShown = dual && !live && reportStep != null;
        if (reportShown) {
            final String step = reportStep;
            final String text = reportText(step);
            results.setReport(NAME.get(step) + " report", text, () -> share(step, text), () -> {
                reportStep = null;
                render();
            });
        } else {
            results.setReport(null, null, null, null);
        }

        String[] s = work.started("test");
        String report = work.report("test");
        // (only a run that ended is drawn: a report cut off by a restart or a kill is left to the step's own lines)
        boolean done = s != null && !report.trim().isEmpty() && !"test".equals(running) && Work.finished(work.log("test"));
        if (!done) {
            results.clearTest();
            shownTest = -1;
        } else {
            long stamp = new File(work.dir, "thor-npu-test.txt").lastModified();
            if (stamp != shownTest) {
                shownTest = stamp;
                Report.Test t = Report.test(report);
                pictures = loadPictures(work.picture());
                results.setFrame(t, pictures, pictureProblem, stamp, this::zoom);
                results.setSilicon(t);
            }
        }
        if (live || reportShown) {
            results.hideTest();
        } else {
            results.revealTest();
        }
        String empty = null;
        if (dual && !live && !reportShown && statusRead) {
            if (!done) {
                empty = !rootOk() ? "The steps are on the lower screen."
                        : npuOn() ? "Run the self-test on the lower screen. Its pictures and numbers appear here."
                        : "Run Check, Switch on and the self-test on the lower screen. The results appear here.";
            } else if (!results.hasTest()) {   // (a self-test that ended early: nothing to draw)
                String early = Report.checkAnswer(report);
                empty = "The last self-test drew nothing" + (early == null ? "." : ": " + sentence(early)) + " Its report is on the lower screen.";
            }
        }
        results.setEmpty(empty);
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

    /** A close look at one picture, on this activity's screen (the flip-book that opens it is there too). */
    private void zoom(int first) {
        final Bitmap[] pics = pictures;   // (a later self-test may replace the field while this is open)
        if (pics == null) {
            return;
        }
        Dialog d = new Dialog(this, android.R.style.Theme_Black_NoTitleBar_Fullscreen);
        FrameLayout frame = new FrameLayout(this);
        ZoomView z = new ZoomView(this);
        z.setBitmap(pics[first]);
        frame.addView(z);
        LinearLayout bar = Ui.row(this);
        bar.setBackgroundColor(0xC0000000);
        int p = Ui.dp(this, 8);
        bar.setPadding(p, p, p, p);
        TextView which = Ui.text(this, FlipView.NAME[first], 15, first == 1 ? Ui.INFO : Ui.TEXT, true);
        bar.addView(which, Ui.weight(1));
        String[] labels = {"Real", "NPU", "Next real"};
        for (int k = 0; k < 3; k++) {
            final int n = k;
            bar.addView(Ui.secondary(this, labels[k], v -> {
                z.setBitmap(pics[n]);
                which.setText(FlipView.NAME[n]);
                which.setTextColor(n == 1 ? Ui.INFO : Ui.TEXT);
            }), Ui.gapRight(this, 8));
        }
        bar.addView(Ui.primary(this, "Close", v -> d.dismiss()));
        frame.addView(bar, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM));
        TextView hint = Ui.text(this, "Pinch or double-tap to zoom, drag to move", 12, Ui.DIM, false);
        hint.setPadding(Ui.dp(this, 12), Ui.dp(this, 8), 0, 0);
        frame.addView(hint, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.TOP));
        d.setContentView(frame);
        d.show();
    }

    // ---- reports

    private String reportText(String step) {
        String text = work.report(step);
        return text.trim().isEmpty() ? Work.shown(work.log(step)) : text;
    }

    /** One screen: a dialog. Both screens: shown on the upper screen in place of the results, and hidden again from the same link. */
    private void showReport(String step) {
        if (dual) {
            reportStep = step.equals(reportStep) ? null : step;
            render();
            return;
        }
        String text = reportText(step);
        ScrollView s = new ScrollView(this);
        TextView t = Ui.mono(this, text);
        t.setTextColor(Ui.TEXT);
        int p = Ui.dp(this, 16);
        t.setPadding(p, p, p, p);
        s.addView(t);
        new AlertDialog.Builder(this).setTitle(NAME.get(step) + " report").setView(s).setNegativeButton("Close", null)
                .setPositiveButton("Share", (d, w) -> share(step, text)).show();
    }

    private void share(String step, String text) {
        Intent i = new Intent(Intent.ACTION_SEND);
        i.setType("text/plain");
        i.putExtra(Intent.EXTRA_SUBJECT, "Thor NPU " + NAME.get(step).toLowerCase(Locale.ROOT) + " report");
        i.putExtra(Intent.EXTRA_TEXT, text);
        startActivity(Intent.createChooser(i, "Share the report"));
    }

    // ---- without the app's buttons

    /**
     * The three scripts into Download, for the settings menu. This app's own earlier copies go first, under any name Android gave them
     * (SavedName), so that no old one is left to be picked. A name that another app's or adb's file holds is not taken over: Android would
     * store the new copy under another name, which the menu's launcher does not find, so that copy is removed again and the note says so.
     */
    @Override
    public void saveScripts() {
        if (!thor) {
            return;
        }
        saveNote = "Saving...";
        final boolean canRoot = rootOk();
        render();
        inBackground(() -> {
            int saved = 0;
            String error = null;
            java.util.List<String> already = new java.util.ArrayList<>();
            java.util.List<String> taken = new java.util.ArrayList<>();
            for (String name : new String[] {"thor-npu-check.sh", "thor-npu-on.sh", "thor-npu-test.sh"}) {
                try {
                    removeOwnCopies(name);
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
                    // the name Android stored (a file of that name that this app does not own keeps it: the new one gets another)
                    String stored;
                    try (Cursor c = getContentResolver().query(u, new String[] {MediaStore.Downloads.DISPLAY_NAME}, null, null, null)) {
                        stored = c != null && c.moveToFirst() ? c.getString(0) : null;
                    }
                    if (stored != null && !stored.equals(name)) {
                        getContentResolver().delete(u, null, null);   // (the menu would never run it under that name)
                        if (work.downloadMatchesAsset(name, canRoot)) {
                            already.add(name);
                        } else {
                            taken.add(name);
                        }
                        continue;
                    }
                    saved++;
                } catch (Exception e) {
                    error = message(e);
                }
            }
            final String shown = SavedName.saveSummary(saved, already, taken, error);
            onUi(() -> {
                saveNote = shown;
                render();
            });
        });
    }

    /**
     * This app's own copies of a script in Download, under its name or a name Android gave a copy (SavedName). Without a storage permission
     * Android lists an app only the files it put there itself; the owner is checked as well, and a file Android refuses to delete is left.
     */
    private void removeOwnCopies(String name) {
        String[] cols = {MediaStore.Downloads._ID, MediaStore.Downloads.DISPLAY_NAME, MediaStore.Downloads.OWNER_PACKAGE_NAME};
        java.util.List<Uri> own = new java.util.ArrayList<>();
        try (Cursor c = getContentResolver().query(MediaStore.Downloads.EXTERNAL_CONTENT_URI, cols, null, null, null)) {
            while (c != null && c.moveToNext()) {
                String owner = c.getString(2);
                if (SavedName.copyOf(name, c.getString(1)) && (owner == null || owner.equals(getPackageName()))) {
                    own.add(ContentUris.withAppendedId(MediaStore.Downloads.EXTERNAL_CONTENT_URI, c.getLong(0)));
                }
            }
        }
        for (Uri u : own) {
            try {
                getContentResolver().delete(u, null, null);
            } catch (SecurityException e) {
                // (not this app's after all: it stays)
            }
        }
    }

    private static long parseLong(String s) {
        try {
            return Long.parseLong(s == null ? "" : s.trim());
        } catch (NumberFormatException e) {
            return -1;
        }
    }
}
