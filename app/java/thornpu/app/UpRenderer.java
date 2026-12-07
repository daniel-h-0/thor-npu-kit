package thornpu.app;

import android.opengl.GLES30;
import android.opengl.GLSurfaceView;
import java.nio.ByteBuffer;
import java.util.Locale;
import javax.microedition.khronos.egl.EGLConfig;
import javax.microedition.khronos.opengles.GL10;

/**
 * The upscaler demo on the GPU. The scene is drawn at 1920x1080 (the truth) and made 960x540 from it (each pixel the mean of four, as a game drawn
 * smaller with its own antialiasing); that picture's brightness goes to the helper, and the NPU's network answers with the brightness at
 * 1920x1080. One picture is with the NPU at a time; the screen shows the last answered one, with the colour of the bilinear picture, beside a
 * plain bilinear doubling and the truth. About once a second the truth's brightness goes along for the helper's scores.
 */
final class UpRenderer implements GLSurfaceView.Renderer {
    static final int NEURAL = 0, BILINEAR = 1, NATIVE = 2, SPLIT = 3;
    /** The networks the app carries (demo/nets): the helper's name for each (its file, without .net) and the name shown. */
    static final String[][] NETS = {{"fsrcnnx-16-0-4-1", "FSRCNNX 16-0-4-1"}, {"artcnn-c4f16", "ArtCNN C4F16"}};
    private static final int SW = DemoLink.W / 2, SH = DemoLink.H / 2;

    private final DemoSession session;
    private final ByteBuffer mem;
    volatile int mode = SPLIT, zoom = 1;
    volatile float panX = DemoLink.W / 2f, panY = DemoLink.H / 2f;   // the middle of what is shown, in 1920x1080 pixels
    volatile boolean paused;
    volatile String wantNet;   // a network to switch to (the UI sets it)
    volatile String net = "", netNote = "";
    volatile int netOps, netEncoding;
    volatile float netPrepareMs;

    private int scene, half, in8, luma, upscaled;
    private final int[] big = new int[2], bigFb = new int[2], small = new int[2], smallFb = new int[2], answer = new int[2];
    private int in8Tex, in8Fb, truthTex, truthFb;
    private int sw = 1, sh = 1;
    private int shownBank = -1, nextBank;
    private DemoSession.Job job;
    private boolean netPending;
    private long startNs = -1, lastScoreNs;
    private double sceneT, pausedAt = -1;

    // since the last readout
    private int pictures;
    private double npuMs, npuMax, readMs, copyMs, helperMs;
    private float psnrNpu = Float.NaN, psnrBilinear = Float.NaN;

    UpRenderer(DemoSession session, ByteBuffer mem, String net) {
        this.session = session;
        this.mem = mem.duplicate();
        this.net = net;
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
        half = Gl.program(Gl.HALF);
        in8 = Gl.program(Gl.IN8);
        luma = Gl.program(Gl.LUMA4);
        upscaled = Gl.program(Gl.UPSCALED);
        for (int i = 0; i < 2; i++) {
            big[i] = Gl.texture(DemoLink.W, DemoLink.H, false, false);
            bigFb[i] = Gl.target(big[i]);
            small[i] = Gl.texture(SW, SH, false, true);
            smallFb[i] = Gl.target(small[i]);
            answer[i] = Gl.texture(SW, SH, false, false);
        }
        in8Tex = Gl.texture(SW, SH, false, false);
        in8Fb = Gl.target(in8Tex);
        truthTex = Gl.texture(DemoLink.W / 4, DemoLink.H, false, false);
        truthFb = Gl.target(truthTex);
        GLES30.glUseProgram(luma);
        GLES30.glUniform3i(GLES30.glGetUniformLocation(luma, "w"), 54, 183, 19);
    }

    @Override
    public void onSurfaceChanged(GL10 unused, int w, int h) {
        sw = Math.max(1, w);
        sh = Math.max(1, h);
    }

    private void frame() {
        long now = System.nanoTime();
        if (startNs < 0) {
            startNs = now;
        }
        if (job != null && job.done) {
            DemoLink.Msg a = job.answer;
            if (job.type == DemoLink.NET) {
                netPending = false;
                if (a != null && a.type == DemoLink.READY) {
                    net = a.text;
                    netOps = a.c;
                    netEncoding = a.d;
                    netPrepareMs = a.f[0];
                    netNote = "";
                } else {
                    netNote = a == null ? "No answer for " + title(job.net) + "." : a.text;
                }
            } else if (a != null && a.type == DemoLink.DONE) {
                mem.position(DemoLink.OUT + job.bank * DemoLink.OUTB);
                Gl.upload(answer[job.bank], SW, SH, false, mem);
                shownBank = job.bank;
                synchronized (this) {
                    pictures++;
                    npuMs += a.f[0];
                    npuMax = Math.max(npuMax, a.f[0]);
                    copyMs += a.f[3] + a.f[4];
                    helperMs += a.f[5];
                    if (a.a == 1) {
                        psnrNpu = a.f[1];
                        psnrBilinear = a.f[2];
                    }
                }
            }
            job = null;
        }
        String want = wantNet;
        if (job == null && want != null) {   // a network switch, between pictures
            wantNet = null;
            DemoSession.Job j = new DemoSession.Job(want);
            if (session.submit(j)) {
                job = j;
                netPending = true;
            }
        }
        if (job == null && !netPending && netNote.isEmpty()) {
            nextPicture(now);
        }
        if (shownBank < 0) {
            GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, 0);
            GLES30.glClearColor(0.07f, 0.075f, 0.09f, 1);
            GLES30.glClear(GLES30.GL_COLOR_BUFFER_BIT);
            return;
        }
        Gl.sampler(upscaled, "answer", 0, answer[shownBank]);
        Gl.sampler(upscaled, "small", 1, small[shownBank]);
        Gl.sampler(upscaled, "native", 2, big[shownBank]);
        GLES30.glUniform4f(GLES30.glGetUniformLocation(upscaled, "view"), 0, 0, sw, sh);
        GLES30.glUniform1i(GLES30.glGetUniformLocation(upscaled, "mode"), mode);
        GLES30.glUniform1i(GLES30.glGetUniformLocation(upscaled, "zoom"), zoom);
        float z = zoom, hx = sw / (2f * z), hy = sh / (2f * z);
        GLES30.glUniform2f(GLES30.glGetUniformLocation(upscaled, "pan"), center(panX, hx, DemoLink.W) - hx, center(panY, hy, DemoLink.H) - hy);
        Gl.pass(upscaled, 0, sw, sh);
    }

    /** The next picture: the scene at its time into the bank not on screen, its 960x540 brightness to the helper. */
    private void nextPicture(long now) {
        final int b = nextBank;
        double t = (now - startNs) / 1e9 * 10.0;   // (a slow pan: a third of the frame-generation demo's speed)
        if (paused) {
            if (pausedAt < 0) {
                pausedAt = sceneT;
            }
            t = pausedAt;
        } else if (pausedAt >= 0) {
            startNs += (long) ((t - pausedAt) / 10.0 * 1e9);
            t = pausedAt;
            pausedAt = -1;
        }
        sceneT = t;
        GLES30.glUseProgram(scene);
        GLES30.glUniform1f(GLES30.glGetUniformLocation(scene, "t"), (float) t);
        Gl.pass(scene, bigFb[b], DemoLink.W, DemoLink.H);
        Gl.sampler(half, "src", 0, big[b]);
        Gl.pass(half, smallFb[b], SW, SH);
        Gl.sampler(in8, "src", 0, small[b]);
        Gl.pass(in8, in8Fb, SW, SH);
        long r = System.nanoTime();
        mem.position(DemoLink.IN + b * DemoLink.INB);
        Gl.read(in8Fb, SW, SH, mem);
        int scores = 0;
        if (now - lastScoreNs > 1_000_000_000L) {
            Gl.sampler(luma, "src", 0, big[b]);
            Gl.pass(luma, truthFb, DemoLink.W / 4, DemoLink.H);
            mem.position(DemoLink.TRUTH);
            Gl.read(truthFb, DemoLink.W / 4, DemoLink.H, mem);
            lastScoreNs = now;
            scores = 1;
        }
        synchronized (this) {
            readMs += (System.nanoTime() - r) / 1e6;
        }
        DemoSession.Job j = new DemoSession.Job(0, 0, 0, b, scores);
        if (session.submit(j)) {
            job = j;
            nextBank = 1 - b;
        }
    }

    /** A middle for what is shown (half its size each way) that keeps it inside the picture, or the picture's middle if it is smaller. */
    static float center(float c, float half, int size) {
        return 2 * half >= size ? size / 2f : Math.max(half, Math.min(size - half, c));
    }

    static String title(String id) {
        for (String[] n : NETS) {
            if (n[0].equals(id)) {
                return n[1];
            }
        }
        return id;
    }

    synchronized String readout(double seconds) {
        StringBuilder s = new StringBuilder();
        s.append(String.format(Locale.ROOT, "%s on the NPU (Qualcomm's QNN 2.52, carried by the app, performance vote): %d operations, prepared in %.0f ms%s.%n",
                title(net), netOps, netPrepareMs, netEncoding == 1 ? ", its 8-bit weights given as unsigned with offset -128 (the same numbers)" : ""));
        s.append("960x540 in, 1920x1080 out: the network makes the brightness; the colour is the bilinear picture's.\n");
        if (!netNote.isEmpty()) {
            s.append(netNote).append('\n');
        } else if (pictures > 0) {
            s.append(String.format(Locale.ROOT, "NPU %.2f ms a picture (QNN's execute), longest %.2f; the helper %.2f ms in all, %.2f of it copying; "
                    + "%.0f pictures a second (read-back %.2f ms each).%n", npuMs / pictures, npuMax, helperMs / pictures, copyMs / pictures,
                    pictures / seconds, readMs / pictures));
        } else {
            s.append(netPending ? "Preparing the network.\n" : "Waiting for the NPU.\n");
        }
        if (!Float.isNaN(psnrNpu)) {
            s.append(String.format(Locale.ROOT, "Brightness against the picture drawn at 1920x1080: the network %.2f dB, bilinear %.2f dB (more is closer).", psnrNpu, psnrBilinear));
        }
        pictures = 0;
        npuMs = npuMax = readMs = copyMs = helperMs = 0;
        return s.toString();
    }
}
