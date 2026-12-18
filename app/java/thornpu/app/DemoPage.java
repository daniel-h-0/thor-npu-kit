package thornpu.app;

import android.content.Context;
import android.opengl.GLSurfaceView;
import android.os.Handler;
import android.os.Looper;
import android.view.Choreographer;
import android.view.Display;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.View;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.IOException;
import java.nio.ByteBuffer;

/**
 * A live demo's page, a tab of the upper screen: its controls, the picture and the readout. The picture is a GLSurfaceView made once the helper is
 * ready (the first frame-generation start converts the user's Lossless.dll, up to a minute) and removed when the demo ends. A demo runs only while
 * its page is shown: leaving the tab, the app or the screen layout, or starting a step, stops it (the host calls stop()).
 *
 * The page says that it is a demo (its title, its button, the line under the title, the text on the empty stage) and, after the host stopped a
 * running one, on that stage why: a user took Start for the switch that turns frame generation on in games, and the stop on leaving the tab
 * for a fault.
 *
 * Frame generation: a scene drawn as a game at the screen's rate divided by the multiplier, and the frames between made from the motion the NPU
 * finds (LSFG's flow, from the user's Lossless.dll). Upscaling: the scene drawn at 960x540, doubled by a network on the NPU.
 */
final class DemoPage extends LinearLayout {
    interface Host {
        Work work();

        /** Why a demo cannot start now, or null. */
        String blocked(int kind);

        /** A demo started (true) or ended (false): the steps wait while one runs. */
        void demoRunning(boolean on);

        /** Latest completed Check QNN result for this device, or null if not yet run. */
        QnnCheck qnnResult();
    }

    /** What the host stopped a running demo for (stop(String)): the end of "Stopped when ...". */
    static final String LEFT_TAB = "you opened another tab", LEFT_APP = "you left the app or the screen went off",
            LEFT_LAYOUT = "the screen layout changed";

    private static final String[] FG_MODES = {"Generated", "Game rate", "Every refresh"};
    private static final int[] MULTS = {2, 3, 4};

    private final int kind;
    private final Host host;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Button start;
    private final TextView state, note, readout, placeholder;
    private final FrameLayout stage;
    private Ui.Choice modes, mults, nets, views, zooms;
    private TextView markPill, pausePill, netNote;

    // the choices (kept while the page lives, so a new start begins with them)
    private int fgMode = FgRenderer.GENERATED, mult = 2, net, view = UpRenderer.SPLIT, zoom = 1;
    private boolean mark, paused;
    private String left;   // (what the host stopped the last run for, a LEFT_ text, until the next start; null: nothing to tell)

    // the run
    private DemoSession session;
    private GLSurfaceView gl;
    private FgRenderer fg;
    private UpRenderer up;
    private int supported;   // (frame generation: the multipliers the helper takes, bit m)
    private long readoutNs;
    private float lastX, lastY;
    private boolean vsyncOn;

    private final Choreographer.FrameCallback vsync = new Choreographer.FrameCallback() {
        @Override
        public void doFrame(long frameTimeNanos) {
            FgRenderer r = fg;
            if (!vsyncOn || r == null) {
                return;
            }
            r.vsyncNs = frameTimeNanos;
            Choreographer.getInstance().postFrameCallback(this);
        }
    };

    private final Runnable tick = new Runnable() {
        @Override
        public void run() {
            if (session == null) {
                return;
            }
            long now = System.nanoTime();
            double seconds = Math.max(0.2, (now - readoutNs) / 1e9);
            readoutNs = now;
            double hz = refreshRate();
            if (fg != null) {
                fg.periodNs = Math.round(1e9 / hz);
                readout.setText(fg.readout(hz, seconds));
            } else if (up != null) {
                readout.setText(up.readout(seconds));
            }
            ui.postDelayed(this, 1000);
        }
    };

    DemoPage(Context c, int kind, Host host) {
        super(c);
        this.kind = kind;
        this.host = host;
        boolean wide = Ui.widthDp(c) >= 560;
        setOrientation(wide ? HORIZONTAL : VERTICAL);
        setPadding(0, Ui.dp(c, 8), 0, 0);

        LinearLayout controls = Ui.column(c);
        LinearLayout head = Ui.row(c);
        head.addView(Ui.text(c, kind == DemoLink.FG ? "Frame generation demo" : "Neural upscaling demo", 17, Ui.TEXT, true), Ui.weight(1));
        state = Ui.chip(c, "", Ui.DIM);
        state.setVisibility(GONE);
        head.addView(state);
        controls.addView(head);
        controls.addView(Ui.text(c, "This demo runs only while this tab is open and changes nothing in your games.", 13, Ui.TEXT, false), Ui.wide(c, 4));
        controls.addView(Ui.text(c, kind == DemoLink.FG
                ? "A scene drawn as a game at the screen's rate divided by the multiplier; the frames between come from the motion the NPU finds "
                        + "(LSFG's flow, from your Lossless.dll). A late answer shows the game frame again, never a frame made on the GPU."
                : "A scene drawn at 960x540 (each pixel the mean of four, as a game drawn smaller with its own antialiasing), doubled to 1920x1080 by "
                        + "a network on the NPU, beside a plain bilinear doubling and the scene drawn at 1920x1080.",
                12, Ui.DIM, false), Ui.wide(c, 4));
        start = Ui.primary(c, "Start demo", v -> {
            if (session == null) {
                begin();
            } else {
                stop();
            }
        });
        controls.addView(start, Ui.wide(c, 10));
        if (kind == DemoLink.FG) {
            modes = new Ui.Choice(c, FG_MODES, k -> {
                fgMode = k;
                if (fg != null) {
                    fg.mode = k;
                }
            });
            modes.select(fgMode, false);
            mults = new Ui.Choice(c, new String[] {"2x", "3x", "4x"}, k -> {
                mult = MULTS[k];
                if (fg != null) {
                    fg.mult = mult;
                }
            });
            mults.select(indexOf(MULTS, mult), false);
            markPill = Ui.pill(c, "Mark generated frames");
            markPill.setOnClickListener(v -> {
                mark = !mark;
                Ui.setPill(markPill, mark);
                if (fg != null) {
                    fg.mark = mark;
                }
            });
            controls.addView(option(c, "Show", modes), Ui.wide(c, 10));
            controls.addView(option(c, "Multiplier", mults), Ui.wide(c, 6));
            controls.addView(markPill, wrapTop(c, 8));
        } else {
            nets = new Ui.Choice(c, Nets.names(), Nets.rows(), k -> {
                net = k;
                showNetNote();
                if (up != null) {
                    up.wantNet = Nets.ALL[k].id;
                }
            });
            nets.select(net, false);
            views = new Ui.Choice(c, new String[] {"Split", "Network", "Bilinear", "1080p"}, k -> {
                view = new int[] {UpRenderer.SPLIT, UpRenderer.NEURAL, UpRenderer.BILINEAR, UpRenderer.NATIVE}[k];
                if (up != null) {
                    up.mode = view;
                }
            });
            views.select(0, false);
            zooms = new Ui.Choice(c, new String[] {"1:1", "2:1"}, k -> {
                zoom = k + 1;
                if (up != null) {
                    up.zoom = zoom;
                }
            });
            zooms.select(0, false);
            pausePill = Ui.pill(c, "Pause the scene");
            pausePill.setOnClickListener(v -> {
                paused = !paused;
                Ui.setPill(pausePill, paused);
                if (up != null) {
                    up.paused = paused;
                }
            });
            controls.addView(option(c, "Network", nets), Ui.wide(c, 10));
            netNote = Ui.text(c, "", 12, Ui.DIM, false);
            controls.addView(netNote, Ui.wide(c, 4));
            showNetNote();
            controls.addView(option(c, "Show", views), Ui.wide(c, 6));
            controls.addView(option(c, "Pixels", zooms), Ui.wide(c, 6));
            controls.addView(pausePill, wrapTop(c, 8));
        }
        note = Ui.text(c, "", 13, Ui.WARN, false);
        note.setVisibility(GONE);
        controls.addView(note, Ui.wide(c, 8));
        readout = Ui.logBox(c);
        readout.setTypeface(android.graphics.Typeface.DEFAULT);
        readout.setVisibility(GONE);
        controls.addView(readout, Ui.wide(c, 10));
        controls.setPadding(0, 0, 0, Ui.dp(c, 16));

        stage = new FrameLayout(c);
        stage.setBackgroundColor(0xFF000000);
        placeholder = Ui.text(c, "", 14, Ui.DIM, false);
        placeholder.setGravity(Gravity.CENTER);
        placeholder.setPadding(Ui.dp(c, 24), 0, Ui.dp(c, 24), 0);
        stage.addView(placeholder, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        ScrollView side = new ScrollView(c);
        side.addView(controls);
        if (wide) {
            addView(side, new LayoutParams(Ui.dp(c, 300), LayoutParams.MATCH_PARENT));
            LayoutParams lp = new LayoutParams(0, LayoutParams.MATCH_PARENT, 1);
            lp.leftMargin = Ui.dp(c, 12);
            lp.bottomMargin = Ui.dp(c, 12);
            addView(stage, lp);
        } else {
            addView(side, new LayoutParams(LayoutParams.MATCH_PARENT, 0, 1));
            LayoutParams lp = new LayoutParams(LayoutParams.MATCH_PARENT, 0, 1.4f);
            lp.topMargin = Ui.dp(c, 8);
            lp.bottomMargin = Ui.dp(c, 12);
            addView(stage, lp);
        }
        render();
    }

    /** Under the picker: this device's Check QNN result for the chosen network, or unit-neutral layout facts until checked. */
    private void showNetNote() {
        if (netNote == null) {
            return;
        }
        QnnCheck q = host.qnnResult();
        Nets n = Nets.ALL[net];
        int kind = n.noteKind(q);
        netNote.setText(n.note(q));
        netNote.setTextColor(kind == Nets.NOTE_GOOD ? Ui.GOOD : kind == Nets.NOTE_WARN ? Ui.WARN : kind == Nets.NOTE_BAD ? Ui.BAD : Ui.DIM);
        netNote.setVisibility(VISIBLE);
    }

    private static View option(Context c, String label, Ui.Choice choice) {
        LinearLayout row = Ui.row(c);
        row.addView(Ui.text(c, label, 13, Ui.DIM, false), new LayoutParams(Ui.dp(c, 76), LayoutParams.WRAP_CONTENT));
        row.addView(choice, new LayoutParams(0, LayoutParams.WRAP_CONTENT, 1));   // (the rest of the row: the pills wrap within it)
        return row;
    }

    private static LayoutParams wrapTop(Context c, float topDp) {
        LayoutParams lp = new LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT);
        lp.topMargin = Ui.dp(c, topDp);
        return lp;
    }

    private static int indexOf(int[] a, int v) {
        for (int i = 0; i < a.length; i++) {
            if (a[i] == v) {
                return i;
            }
        }
        return 0;
    }

    boolean running() {
        return session != null;
    }

    /** Puts the page's own state on screen (and, stopped, whether a start is possible now). */
    void render() {
        boolean on = session != null;
        start.setText(on ? "Stop demo" : "Start demo");
        String why = on ? null : host.blocked(kind);
        start.setEnabled(on || why == null);
        if (!on) {
            // (the stage is in sight wherever the column beside it is scrolled to: the readout is at that column's lower end)
            String first = left != null ? "Stopped when " + left + ". Only the demo stopped: the NPU was left on."
                    : kind == DemoLink.FG
                    ? "Start demo runs the scene and asks the NPU for the motion between its frames. The first start after a new Lossless.dll "
                            + "prepares the engine first (up to a minute)."
                    : "Start demo prepares the chosen network on Qualcomm's QNN runtime, which the app carries (under a second), and runs the "
                            + "scene through it.";
            placeholder.setText(why != null ? why : first + "\n\n" + (kind == DemoLink.FG
                    ? "In your games, frame generation comes from the app that runs them, if that app supports the NPU. This demo switches "
                            + "nothing on there."
                    : "In your games, NPU upscaling comes from the app that runs them, if that app supports it. This demo switches nothing on "
                            + "there."));
            placeholder.setVisibility(VISIBLE);
        }
        if (mults != null) {
            for (int i = 0; i < MULTS.length; i++) {
                mults.allow(i, !on || supported == 0 || (supported & (1 << MULTS[i])) != 0);
            }
        }
        showNetNote();
    }

    private void setState(String s, int color) {
        Ui.recolor(state, s, color);
    }

    private void setNote(String s) {
        note.setText(s == null ? "" : s);
        note.setVisibility(s == null || s.isEmpty() ? GONE : VISIBLE);
    }

    /** Starts the demo: the helper first, the picture once it is ready. */
    private void begin() {
        left = null;
        String why = host.blocked(kind);
        if (why != null) {
            setNote(why);
            render();
            return;
        }
        setNote(null);
        supported = 0;
        final DemoSession[] mine = new DemoSession[1];
        mine[0] = new DemoSession(host.work(), kind, kind == DemoLink.UP ? Nets.ALL[net].id : null, new DemoSession.Listener() {
            @Override
            public void ready(DemoLink.Msg answer) {
                ui.post(() -> {
                    if (session == mine[0] && !mine[0].stopped()) {
                        showPicture(answer);
                    }
                });
            }

            @Override
            public void ended(String why) {
                ui.post(() -> {
                    if (session == mine[0]) {
                        finish(why);
                    }
                });
            }
        });
        session = mine[0];
        host.demoRunning(true);
        setState("Starting", Ui.INFO);
        placeholder.setText(kind == DemoLink.FG ? "Starting the helper and preparing the engine on the NPU..." : "Starting the helper and preparing "
                + Nets.ALL[net].name + " on Qualcomm's QNN...");
        readout.setVisibility(GONE);
        render();
        session.start();
    }

    /** The helper is ready: the picture and its renderer. */
    private void showPicture(DemoLink.Msg ready) {
        ByteBuffer mem;
        try {
            mem = DemoLink.memory();
        } catch (IOException e) {
            stop();
            setNote(e.getMessage());
            return;
        }
        GLSurfaceView v = new GLSurfaceView(getContext());
        v.setEGLContextClientVersion(3);
        v.setEGLConfigChooser(8, 8, 8, 0, 0, 0);
        if (kind == DemoLink.FG) {
            supported = ready.a;
            if ((supported & (1 << mult)) == 0) {
                for (int m : MULTS) {
                    if ((supported & (1 << m)) != 0) {
                        mult = m;
                        mults.select(indexOf(MULTS, m), false);
                        break;
                    }
                }
            }
            fg = new FgRenderer(session, mem);
            fg.mode = fgMode;
            fg.mult = mult;
            fg.mark = mark;
            fg.periodNs = Math.round(1e9 / refreshRate());
            v.setRenderer(fg);
            setState("Running", Ui.GOOD);
        } else {
            up = new UpRenderer(session, mem, ready.text);
            up.netOps = ready.c;
            up.netEncoding = ready.d;
            up.netPrepareMs = ready.f[0];
            up.mode = view;
            up.zoom = zoom;
            up.paused = paused;
            if (!Nets.ALL[net].id.equals(ready.text)) {
                up.wantNet = Nets.ALL[net].id;   // (the choice changed while the first network was prepared)
            }
            v.setRenderer(up);
            v.setOnTouchListener(this::pan);
            setState("Running", Ui.GOOD);
        }
        v.setRenderMode(GLSurfaceView.RENDERMODE_CONTINUOUSLY);
        v.getHolder().addCallback(new SurfaceHolder.Callback() {
            @Override
            public void surfaceCreated(SurfaceHolder h) {
                // The panel's top rate, so that a 120 Hz screen shows every generated frame (a hint: the screen's own setting may refuse it)
                h.getSurface().setFrameRate(120f, Surface.FRAME_RATE_COMPATIBILITY_FIXED_SOURCE);
            }

            @Override
            public void surfaceChanged(SurfaceHolder h, int format, int w, int hgt) {
            }

            @Override
            public void surfaceDestroyed(SurfaceHolder h) {
            }
        });
        gl = v;
        stage.addView(v, 0, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        placeholder.setVisibility(GONE);
        if (fg != null) {
            vsyncOn = true;
            Choreographer.getInstance().postFrameCallback(vsync);
        }
        readoutNs = System.nanoTime();
        readout.setText(kind == DemoLink.FG ? "Waiting for the first second's numbers." : "Waiting for the first pictures.");
        readout.setVisibility(VISIBLE);
        ui.removeCallbacks(tick);
        ui.postDelayed(tick, 1000);
        render();
    }

    private boolean pan(View v, MotionEvent e) {
        UpRenderer r = up;
        if (r == null) {
            return false;
        }
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                lastX = e.getX();
                lastY = e.getY();
                return true;
            case MotionEvent.ACTION_MOVE: {
                float z = r.zoom;   // (the picture follows the finger; its middle stays where the view still shows only the picture)
                r.panX = UpRenderer.center(r.panX - (e.getX() - lastX) / z, v.getWidth() / (2f * z), DemoLink.W);
                r.panY = UpRenderer.center(r.panY - (e.getY() - lastY) / z, v.getHeight() / (2f * z), DemoLink.H);
                lastX = e.getX();
                lastY = e.getY();
                return true;
            }
            default:
                return true;
        }
    }

    /** Stops the demo (from the page's button, or by the host: tab, app or layout left, a step started). */
    void stop() {
        DemoSession s = session;
        if (s != null) {
            s.stop();   // (ended() follows on the session's thread; finish() then finds session already cleared)
        }
        finish(null);
    }

    /** The host stops the demo, and the page says what for (a LEFT_ text). A page with no demo running stays as it is. */
    void stop(String why) {
        if (session == null) {
            return;   // (the host stops both pages at every change of tab, running or not)
        }
        stop();
        told(why);
    }

    /** Says on the empty stage what the host stopped the page's demo for, until the next start (null: nothing to say). */
    void told(String why) {
        left = why;
        if (why != null && session == null) {
            setState("Stopped", Ui.DIM);
        }
        render();
    }

    /**
     * What the page that replaces this one in a rebuilt layout has to say (told()): a demo still running here stops with this page, and a
     * reason already on it goes along. With both screens every return to the app builds new pages. The reason lives with the activity and
     * is stored nowhere: it is gone once the app is closed (Back) or its process ends.
     */
    String handOver() {
        return session != null ? LEFT_LAYOUT : left;
    }

    /** The demo ended (why == null: stopped): the picture goes, the last readout stays. */
    private void finish(String why) {
        if (session == null) {
            return;
        }
        session = null;
        vsyncOn = false;
        Choreographer.getInstance().removeFrameCallback(vsync);
        ui.removeCallbacks(tick);
        if (gl != null) {
            gl.onPause();
            stage.removeView(gl);
            gl = null;
        }
        fg = null;
        up = null;
        supported = 0;
        setState(why == null ? "Stopped" : "Ended", why == null ? Ui.DIM : Ui.WARN);
        if (why != null) {
            String tail = lastLines(Work.shown(Work.read(host.work().demoLog())), 3);
            setNote(sentence(why) + (why.endsWith(".") ? "" : ".") + (tail.isEmpty() ? "" : "\nThe helper's last lines:\n" + tail));
        }
        host.demoRunning(false);
        render();
    }

    private static String lastLines(String text, int n) {
        String[] lines = text.trim().split("\n");
        StringBuilder s = new StringBuilder();
        for (int i = Math.max(0, lines.length - n); i < lines.length; i++) {
            s.append(i > Math.max(0, lines.length - n) ? "\n" : "").append(lines[i].trim());
        }
        return s.toString().trim();
    }

    private static String sentence(String s) {
        return s.isEmpty() ? s : Character.toUpperCase(s.charAt(0)) + s.substring(1);
    }

    /** The refresh rate of the screen this page is on. */
    private double refreshRate() {
        Display d = getDisplay();
        float r = d == null ? 0 : d.getRefreshRate();
        return r >= 20 && r <= 500 ? r : 60.0;
    }

    @Override
    protected void onDetachedFromWindow() {
        stop();   // (a rebuilt layout drops this page: its demo goes with it)
        super.onDetachedFromWindow();
    }
}
