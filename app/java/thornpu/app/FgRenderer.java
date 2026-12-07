package thornpu.app;

import android.opengl.GLES30;
import android.opengl.GLSurfaceView;
import java.nio.ByteBuffer;
import java.util.Locale;
import javax.microedition.khronos.egl.EGLConfig;
import javax.microedition.khronos.opengles.GL10;

/**
 * The frame-generation demo on the GPU: a game drawing the scene at the panel's rate divided by the multiplier, and the NPU's motion turning
 * each pair of game frames into the frames between them.
 *
 * Every screen refresh is one slot. Game frame N is drawn at its own slot (multiplier x N); its brightness goes to the helper, which asks the NPU
 * for the motion at k / multiplier. What is shown lags DELAY game frames: at the slots of game frame N the screen shows game frame N - DELAY and
 * then the frames generated between it and N - DELAY + 1, whose motion came with the helper's answer for N - DELAY + 1. A generated frame
 * whose motion is not there in time is not made on the GPU either: the game frame is shown again and counted as missed. Slots come from the
 * screen's own refresh times, each from the time since the one before (never from a nominal period times the time since the start, which
 * drifts): a late screen frame skips its slots (counted) instead of shifting the rest.
 */
final class FgRenderer implements GLSurfaceView.Renderer {
    static final int GENERATED = 0, GAME_RATE = 1, FULL_RATE = 2;
    private static final int DELAY = 2, RING = 4;

    private final DemoSession session;
    private final ByteBuffer mem;
    volatile int mode = GENERATED, mult = 2;
    volatile boolean mark;
    volatile long vsyncNs, periodNs = 1_000_000_000L / 120;

    // GL state
    private int scene, luma, show, generate;
    private final int[] ring = new int[RING], ringFb = new int[RING], mot = new int[DemoLink.REGIONS];
    private int lumaTex, lumaFb, truth, truthFb;
    private int sw = 1, sh = 1;
    private final float[] view = new float[4];

    // the schedule
    private long lastV = Long.MIN_VALUE, last = -1, segStart, rendered = -1, framesBase;
    private int segMult = -1, segMode = -1;
    private final DemoSession.Job[] jobOf = new DemoSession.Job[2];

    // what the readout shows: counts and sums since the last readout
    private int shown, generatedShown, missed, dropped, late, readN;
    private double readMs, npuMs, npuMax, levelsMs, convMs, engineMs, copyMs, helperMs, waitMs, waitMax;
    private int npuN;
    private long seenJob = -1;

    FgRenderer(DemoSession session, ByteBuffer mem) {
        this.session = session;
        this.mem = mem.duplicate();
    }

    private volatile boolean broken;

    /** A failure of the GPU side (a shader or target this GPU refused): the demo ends with it on the page, the app stays. */
    private void broke(RuntimeException e) {
        broken = true;
        session.fail("the demo's drawing failed (" + e.getMessage() + ")");
    }

    @Override
    public void onSurfaceCreated(GL10 unused, EGLConfig config) {
        try {
            setUp();
        } catch (RuntimeException e) {
            broke(e);
        }
    }

    @Override
    public void onDrawFrame(GL10 unused) {
        if (broken) {
            return;
        }
        try {
            frame();
        } catch (RuntimeException e) {
            broke(e);
        }
    }

    private void setUp() {
        scene = Gl.program(Gl.SCENE);
        luma = Gl.program(Gl.LUMA4);
        show = Gl.program(Gl.SHOW);
        generate = Gl.program(Gl.GENERATE);
        for (int i = 0; i < RING; i++) {
            ring[i] = Gl.texture(DemoLink.W, DemoLink.H, false, true);
            ringFb[i] = Gl.target(ring[i]);
        }
        truth = Gl.texture(DemoLink.W, DemoLink.H, false, true);
        truthFb = Gl.target(truth);
        lumaTex = Gl.texture(DemoLink.W / 4, DemoLink.H, false, false);
        lumaFb = Gl.target(lumaTex);
        for (int i = 0; i < DemoLink.REGIONS; i++) {
            mot[i] = Gl.texture(DemoLink.MW, DemoLink.MH, true, true);
        }
        GLES30.glUseProgram(luma);
        GLES30.glUniform3i(GLES30.glGetUniformLocation(luma, "w"), 77, 150, 29);
    }

    @Override
    public void onSurfaceChanged(GL10 unused, int w, int h) {
        sw = Math.max(1, w);
        sh = Math.max(1, h);
        float s = Math.min(sw / (float) DemoLink.W, sh / (float) DemoLink.H);   // (the whole picture, letterboxed)
        view[2] = DemoLink.W * s;
        view[3] = DemoLink.H * s;
        view[0] = (sw - view[2]) / 2;
        view[1] = (sh - view[3]) / 2;
    }

    private double sceneTime(long slot, long per) {
        return slot * (per / 1e9) * 30.0;   // the scene's own unit: a 30th of a second
    }

    private void frame() {
        final long v = vsyncNs, per = periodNs;
        final int m = mult, md = mode;
        if (v == 0) {
            return;
        }
        // this refresh's slot: the refreshes since the last one drawn, by their own times (more than one: the ones between were missed)
        long s = lastV == Long.MIN_VALUE ? 0 : last + Math.max(1, Math.round((double) (v - lastV) / per));
        lastV = v;
        if (last >= 0 && s > last + 1) {
            synchronized (this) {
                late += (int) (s - last - 1);
            }
        }
        last = s;
        if (m != segMult || md != segMode) {   // a new multiplier or mode: the game starts over (and the engine's history with a jump in the frame number)
            segMult = m;
            segMode = md;
            segStart = s;
            rendered = -1;
            framesBase += 1000;
            jobOf[0] = jobOf[1] = null;
            seenJob = -1;   // (the jobs are numbered from 0 again: answers left unread until they passed the last number, 2026-12-07)
        }
        takeAnswers();
        final long rel = s - segStart, n = rel / m;
        final int j = (int) (rel % m);
        if (md == FULL_RATE) {
            draw(scene, truthFb, sceneTime(s, per));
            showPicture(truth, false);
            count(false, false);
            return;
        }
        if (n > rendered) {
            for (long k = Math.max(rendered + 1, n - (RING - 2)); k <= n; k++) {
                drawGameFrame(k, m, md == GENERATED, per);
            }
            rendered = n;
        }
        final long g = n - DELAY;
        if (g < 0) {
            GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, 0);
            GLES30.glClearColor(0, 0, 0, 1);
            GLES30.glClear(GLES30.GL_COLOR_BUFFER_BIT);
            return;
        }
        if (md == GAME_RATE || j == 0) {
            showPicture(ring[(int) (g % RING)], false);
            count(false, false);
            return;
        }
        DemoSession.Job jb = jobOf[(int) ((g + 1) % 2)];
        DemoLink.Msg a = jb == null ? null : jb.answer;
        if (jb != null && jb.index == g + 1 && jb.done && a != null && a.type == DemoLink.DONE && a.a == 1 && a.b >= j) {
            for (int r = 0; r < DemoLink.REGIONS; r++) {
                mem.position(DemoLink.OUT + jb.bank * DemoLink.OUTB + (j - 1) * DemoLink.SET + r * DemoLink.REGION);
                Gl.upload(mot[r], DemoLink.MW, DemoLink.MH, true, mem);
            }
            Gl.sampler(generate, "before", 0, ring[(int) (g % RING)]);
            Gl.sampler(generate, "after", 1, ring[(int) ((g + 1) % RING)]);
            for (int r = 0; r < DemoLink.REGIONS; r++) {
                Gl.sampler(generate, "m" + r, 2 + r, mot[r]);
            }
            GLES30.glUniform1f(GLES30.glGetUniformLocation(generate, "T"), j / (float) m);
            GLES30.glUniform1i(GLES30.glGetUniformLocation(generate, "mark"), mark ? 1 : 0);
            GLES30.glUniform4f(GLES30.glGetUniformLocation(generate, "view"), view[0], view[1], view[2], view[3]);
            Gl.pass(generate, 0, sw, sh);
            count(true, false);
        } else {
            showPicture(ring[(int) (g % RING)], false);   // (the NPU's answer is late: the game frame again, never a GPU-made frame)
            count(false, true);
        }
    }

    private void draw(int program, int fb, double t) {
        GLES30.glUseProgram(program);
        GLES30.glUniform1f(GLES30.glGetUniformLocation(program, "t"), (float) t);
        Gl.pass(program, fb, DemoLink.W, DemoLink.H);
    }

    /** Game frame k: the scene into the ring; with frame generation on, its brightness to the helper (unless its bank is still in use). */
    private void drawGameFrame(long k, int m, boolean fg, long per) {
        draw(scene, ringFb[(int) (k % RING)], sceneTime(segStart + k * m, per));
        if (!fg) {
            return;
        }
        int bank = (int) (k % 2);
        DemoSession.Job old = jobOf[bank];
        if (old != null && !old.done) {
            synchronized (this) {
                dropped++;   // (the NPU is two game frames behind: this one is not sent)
            }
            return;
        }
        Gl.sampler(luma, "src", 0, ring[(int) (k % RING)]);
        Gl.pass(luma, lumaFb, DemoLink.W / 4, DemoLink.H);
        long t = System.nanoTime();
        mem.position(DemoLink.IN + bank * DemoLink.INB);
        Gl.read(lumaFb, DemoLink.W / 4, DemoLink.H, mem);   // (it waits for the GPU: the time is the read-back's own cost)
        double ms = (System.nanoTime() - t) / 1e6;
        DemoSession.Job job = new DemoSession.Job(k, (int) (framesBase + k), m, bank, 0);
        synchronized (this) {
            readMs += ms;
            readN++;
        }
        if (session.submit(job)) {
            jobOf[bank] = job;
        } else {
            jobOf[bank] = null;
            synchronized (this) {
                dropped++;
            }
        }
    }

    private void showPicture(int texture, boolean marked) {
        Gl.sampler(show, "img", 0, texture);
        GLES30.glUniform1i(GLES30.glGetUniformLocation(show, "mark"), marked ? 1 : 0);
        GLES30.glUniform4f(GLES30.glGetUniformLocation(show, "view"), view[0], view[1], view[2], view[3]);
        Gl.pass(show, 0, sw, sh);
    }

    private synchronized void count(boolean generated, boolean miss) {
        shown++;
        if (generated) {
            generatedShown++;
        }
        if (miss) {
            missed++;
        }
    }

    /** The helper's times, once for each answered job. */
    private void takeAnswers() {
        for (DemoSession.Job jb : jobOf) {
            if (jb == null || !jb.done || jb.index <= seenJob || jb.answer == null || jb.answer.type != DemoLink.DONE) {
                continue;
            }
            seenJob = Math.max(seenJob, jb.index);
            DemoLink.Msg a = jb.answer;
            if (a.a != 1) {
                continue;   // (no motion yet: the first frame after a start)
            }
            double wait = (jb.doneNs - jb.madeNs) / 1e6;   // (from the frame's brightness read back to the answer, the queue included)
            synchronized (this) {
                npuMs += a.f[0];
                npuMax = Math.max(npuMax, a.f[0]);
                levelsMs += a.f[1];
                convMs += a.f[2];
                engineMs += a.f[3];
                copyMs += a.f[4] + a.f[5];
                helperMs += a.f[6];
                waitMs += wait;
                waitMax = Math.max(waitMax, wait);
                npuN++;
            }
        }
    }

    /** The readout for the time since the last call (the UI thread calls it about once a second). */
    synchronized String readout(double hz, double seconds) {
        int m = mult, md = mode;
        double budget = 1000.0 * m / hz;
        StringBuilder b = new StringBuilder();
        b.append(String.format(Locale.ROOT, "Screen %.1f Hz. Game %.1f fps; %s.%n", hz, md == FULL_RATE ? hz : hz / m,
                md == GENERATED ? String.format(Locale.ROOT, "%dx frame generation on the NPU", m)
                        : md == GAME_RATE ? "no frame generation (each game frame held " + m + " refreshes)" : "every refresh drawn by the game (the truth to compare with)"));
        b.append(String.format(Locale.ROOT, "Shown: %.0f a second, %.0f of them generated", shown / seconds, generatedShown / seconds));
        if (md == GENERATED) {
            b.append(String.format(Locale.ROOT, "; %d game frames shown again for a late answer, %d game frames not sent (the NPU behind)", missed, dropped));
        }
        b.append(String.format(Locale.ROOT, "; %d late screen refreshes.%n", late));
        if (md == GENERATED) {
            if (npuN > 0) {
                b.append(String.format(Locale.ROOT, "NPU per game frame: %.2f ms, longest %.2f (the game's frame time: %.1f ms). Of it the engine %.2f ms.%n",
                        npuMs / npuN, npuMax, budget, engineMs / npuN));
                b.append(String.format(Locale.ROOT, "Around it: the brightness read back %.2f ms; in the helper the six smaller levels %.2f ms, copies %.2f ms, the motion converted %.2f ms, %.2f ms in all.%n",
                        readN > 0 ? readMs / readN : 0, levelsMs / npuN, copyMs / npuN, convMs / npuN, helperMs / npuN));
                b.append(String.format(Locale.ROOT, "An answer after %.1f ms on average, longest %.1f; due after %.1f ms (%d refreshes).",
                        waitMs / npuN, waitMax, 1000.0 * (m + 1) / hz, m + 1));
            } else {
                b.append("Waiting for the NPU's first motion.");
            }
        }
        shown = generatedShown = missed = dropped = late = readN = npuN = 0;
        readMs = npuMs = npuMax = levelsMs = convMs = engineMs = copyMs = helperMs = waitMs = waitMax = 0;
        return b.toString();
    }
}
