package thornpu.app;

import android.content.Context;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.security.MessageDigest;
import java.util.Map;

/**
 * The app's work folder (files/run, private to the app): the unlock's three files exactly as built (the same bytes as dist/, checked against the
 * hashes built into the app before every start), go.sh and status.sh, and what the steps write back: their logs, reports and the self-test's picture.
 * Root writes only into files the app made (so the app may read them back) or makes its reports ordinary files of this folder, as the scripts do.
 */
final class Work {
    static final String[] STEPS = {"check", "on", "test"};
    private final Context context;
    final File dir;

    Work(Context context) {
        this(context, "run");
    }

    Work(Context context, String folder) {
        this.context = context;
        this.dir = new File(context.getFilesDir(), folder);
    }

    /** The folder's path, as it goes into a root command (only plain characters). */
    String path() throws IOException {
        String p = dir.getAbsolutePath();
        if (!p.matches("[A-Za-z0-9/._-]+")) {
            throw new IOException("unexpected characters in the app's folder: " + p);
        }
        return p;
    }

    /** Puts every bundled file into the folder, unless it is there with the built hash already; checks each copy. */
    void install() throws IOException {
        if (!dir.isDirectory() && !dir.mkdirs()) {
            throw new IOException("no folder " + dir);
        }
        for (String[] a : BuildInfo.ASSETS) {
            File f = new File(dir, a[0]);
            if (f.isFile() && a[1].equals(sha256(f))) {
                continue;
            }
            File tmp = new File(dir, a[0] + ".new");
            try (InputStream in = context.getAssets().open(a[0])) {
                copy(in, tmp);
            }
            if (!a[1].equals(sha256(tmp))) {
                tmp.delete();
                throw new IOException(a[0] + ": the copy is not the file the app was built with");
            }
            if (!tmp.renameTo(f)) {
                throw new IOException("could not put " + a[0] + " in place");
            }
        }
        // QNN's ARM libraries came as files of this folder up to 0.5.x; since 0.6.0 they are the app's native libraries (BuildInfo.NATIVE).
        // An old copy goes, so that nothing can run from it.
        File[] old = dir.listFiles((d, name) -> name.startsWith("libQnn") && name.endsWith(".so") && !bundled(name));
        if (old != null) {
            for (File f : old) {
                if (!f.delete()) {
                    throw new IOException("could not remove the old " + f.getName());
                }
            }
        }
    }

    private static boolean bundled(String name) {
        for (String[] a : BuildInfo.ASSETS) {
            if (a[0].equals(name)) {
                return true;
            }
        }
        return false;
    }

    /** The app's native library folder (the APK's lib/arm64-v8a, extracted at install: not writable by the app), as a root command may read it. */
    String nativeDir() throws IOException {
        String p = context.getApplicationInfo().nativeLibraryDir;
        if (p == null || !p.matches("/data/app/[A-Za-z0-9/._=~+-]+/lib/arm64") || p.contains("..")) {
            throw new IOException("unexpected native library folder: " + p);
        }
        return p;
    }

    /** Throws unless each of QNN's ARM libraries is in the native library folder with the hash built into the app. */
    void verifyNative() throws IOException {
        for (String[] a : BuildInfo.NATIVE) {
            File f = new File(nativeDir(), a[0]);
            if (!f.isFile() || !a[1].equals(sha256(f))) {
                throw new IOException(a[0] + " in the app's native libraries is not the file the app was built with");
            }
        }
    }

    /** Expected SHA-256 of a bundled asset from BuildInfo.ASSETS, or null if not bundled. */
    static String assetSha256(String name) {
        for (String[] a : BuildInfo.ASSETS) {
            if (a[0].equals(name)) {
                return a[1];
            }
        }
        return null;
    }

    /**
     * Checks whether an existing Download/<name> script matches this APK's bundled bytes without requiring storage permissions. Tries an
     * unprivileged read first, then (only when useRoot is true) checks the SHA-256 via the root service for one of the three known script names.
     */
    boolean downloadMatchesAsset(String name, boolean useRoot) {
        if (name == null || !name.matches("thor-npu-(check|on|test)\\.sh")) {
            return false;
        }
        String want = assetSha256(name);
        if (want == null) {
            return false;
        }
        File f = new File("/sdcard/Download", name);
        try {
            if (!Files.isSymbolicLink(f.toPath()) && f.isFile()) {
                return want.equals(sha256(f));
            }
        } catch (IOException | SecurityException ignored) {
            // (scoped storage hides unowned files in Download from direct reads)
        }
        if (!useRoot) {
            return false;
        }
        try {
            String got = Root.run("f=/data/media/0/Download/" + name + "; [ -f $f ] && [ ! -L $f ] && sha256sum $f | cut -c1-64");
            return want.equals(got);
        } catch (Root.RootException e) {
            return false;
        }
    }

    /** Throws unless the file is there with the hash built into the app. */
    void verify(String name) throws IOException {
        for (String[] a : BuildInfo.ASSETS) {
            if (a[0].equals(name)) {
                File f = new File(dir, name);
                if (!f.isFile() || !a[1].equals(sha256(f))) {
                    throw new IOException(name + " is not the file the app was built with");
                }
                return;
            }
        }
        throw new IOException(name + " is not one of the app's files");
    }

    /** Reads the Thor's state (status.sh, read only). */
    synchronized Map<String, String> status() throws IOException, Root.RootException {
        install();
        verify("status.sh");
        File out = new File(dir, "status.txt");
        fresh(out);
        String reply = Root.run("sh " + path() + "/status.sh");
        String text = read(out);
        if (!text.contains("end=1")) {
            throw new IOException("the status did not come back (" + (reply.isEmpty() ? "no answer" : reply) + ")");
        }
        Map<String, String> values = Report.keyValues(text);
        if (!"0".equals(values.get("uid")) || !"1".equals(values.get("end"))) {
            throw new IOException("the status service did not return a complete root report");
        }
        return values;
    }

    boolean checkedForBoot(String boot) {
        String[] start = started("check");
        return start != null && Report.canActivate(report("check"), start[0], boot, exitCode(log("check")));
    }

    /**
     * Starts a step, unless its lock says it is at work already (or was killed: then a restart clears the lock). Its old log, report and picture go
     * only once that is known, just before the start.
     */
    synchronized void start(String step) throws IOException, Root.RootException {
        Map<String, String> now = status();
        if (now.containsKey("busy_" + step)) {
            throw new IOException("This step is at work already. If none is, it was stopped hard: a restart of the Thor clears that.");
        }
        String boot = now.getOrDefault("boot", "?");
        if ("on".equals(step) && !checkedForBoot(boot)) {
            throw new IOException("Run Check first: switching on needs a Check from this boot that allows it.");
        }
        verify("go.sh");
        verify("thor-npu-" + step + ".sh");
        new File(dir, "thor-npu-" + step + ".txt").delete();
        if (step.equals("test")) {
            new File(dir, "thor-npu-test.png").delete();
        }
        fresh(new File(dir, step + ".log"));
        // The start record (what shows a step as running) is written only once the step answered that it started: a refused, failed or
        // interrupted start, or the app ending in between, never leaves a step shown as running for its minutes
        File start = new File(dir, step + ".start");
        start.delete();
        String reply = runWaiting("sh " + path() + "/go.sh " + step);
        if (!reply.equals("started " + step)) {
            throw new IOException(reply.equals("busy demo") ? "A live demo is running. Stop it first."
                    : reply.startsWith("busy ") ? "This step is at work already."
                    : "the step did not start (" + (reply.isEmpty() ? "no answer from the root service" : reply) + ")");
        }
        write(start, boot + " " + System.currentTimeMillis());
    }

    /**
     * Starts the live demos' helper (demo.sh), which then waits 15 seconds for the app on demo.sock. A helper that is still ending (the last demo
     * was just stopped) is waited for, up to 5 seconds. Its old log goes first; what it prints lands in demo.log.
     */
    synchronized void startDemo() throws IOException, Root.RootException {
        Map<String, String> now = status();
        if (now.containsKey("busy_on") || now.containsKey("busy_test")) {
            throw new IOException("A step is at work. The demo waits for it.");
        }
        verify("demo.sh");
        verify("thor-npu-demo");
        verify("libthorflow_skel.so");
        for (String[] a : BuildInfo.ASSETS) {
            if (a[0].endsWith(".net") || a[0].startsWith("libQnn")) {   // (the networks, and QNN's V73 skel when the app carries QNN)
                verify(a[0]);
            }
        }
        // QNN's ARM libraries: demo.sh copies them from the native library folder named in qnn.dir (none without QNN)
        File qnnDir = new File(dir, "qnn.dir");
        if (BuildInfo.QNN) {
            verifyNative();
            write(qnnDir, nativeDir() + "\n");
        } else {
            qnnDir.delete();
        }
        new File(dir, "demo.sock").delete();
        fresh(new File(dir, "demo.log"));
        String reply = runWaiting("sh " + path() + "/demo.sh " + android.os.Process.myUid());
        if (!reply.equals("started demo")) {
            throw new IOException(reply.equals("busy demo") ? "The last demo's helper is still running. Try again in a few seconds."
                    : reply.startsWith("busy ") ? "A step is at work. The demo waits for it."
                    : "the demo's helper did not start (" + (reply.isEmpty() ? "no answer from the root service" : reply) + ")");
        }
    }

    /** A root command that may meet a demo's helper still ending (it answers "busy demo"): tried again for up to 5 seconds. */
    private static String runWaiting(String command) throws IOException, Root.RootException {
        for (long end = System.currentTimeMillis() + 5000; ; ) {
            String reply = Root.run(command);
            if (!reply.equals("busy demo") || System.currentTimeMillis() > end) {
                return reply;
            }
            try {
                Thread.sleep(250);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw new IOException("interrupted");
            }
        }
    }

    File demoLog() {
        return new File(dir, "demo.log");
    }

    String log(String step) {
        return read(new File(dir, step + ".log"));
    }

    String report(String step) {
        return read(new File(dir, "thor-npu-" + step + ".txt"));
    }

    File picture() {
        return new File(dir, "thor-npu-test.png");
    }

    File qnnReportFile() {
        return new File(dir, "qnn-check.txt");
    }

    String qnnReport() {
        return read(qnnReportFile());
    }

    File qnnMetaFile() {
        return new File(dir, "qnn-check.meta");
    }

    /** Firmware string recorded when the saved Check QNN report ran, or null if unknown. */
    String qnnFirmware() {
        String s = read(qnnMetaFile()).trim();
        return s.isEmpty() ? null : s;
    }

    /** Persists a completed Check QNN report and its firmware tag so Upscaling, This device, and Contribute remember it cleanly across restarts/OTAs. */
    void saveQnnReport(String text, String firmware) {
        saveFile(qnnReportFile(), text);
        if (firmware != null && !firmware.trim().isEmpty()) {
            saveFile(qnnMetaFile(), firmware.trim() + "\n");
        }
    }

    File dspReportFile() {
        return new File(dir, "dsp-info.txt");
    }

    String dspReport() {
        return read(dspReportFile());
    }

    /** Persists a completed Ask the DSP probe answer so Contribute and This device retain it across restarts. */
    void saveDspReport(String text) {
        saveFile(dspReportFile(), text);
    }

    private void saveFile(File target, String text) {
        try {
            if (!dir.isDirectory() && !dir.mkdirs()) {
                return;
            }
            File tmp = new File(dir, target.getName() + ".new");
            write(tmp, text == null ? "" : text);
            if (!tmp.renameTo(target)) {
                write(target, text == null ? "" : text);
                tmp.delete();
            }
        } catch (IOException ignored) {
            // (the report stays in memory for this session even if disk write fails)
        }
    }

    /** The boot and the time (ms) a step was started in, or null if it never was. */
    String[] started(String step) {
        String s = read(new File(dir, step + ".start")).trim();
        String[] p = s.split(" ");
        return p.length == 2 ? p : null;
    }

    static boolean finished(String log) {
        return log.startsWith("##EXIT ") || log.contains("\n##EXIT ");
    }

    /** The step's exit code from its log, or -1. */
    static int exitCode(String log) {
        int i = log.lastIndexOf("##EXIT ");
        if (i < 0) {
            return -1;
        }
        try {
            return Integer.parseInt(log.substring(i + 7).trim().split("\\s")[0]);
        } catch (NumberFormatException e) {
            return -1;
        }
    }

    /** The log without the end mark. */
    static String shown(String log) {
        int i = log.lastIndexOf("##EXIT ");
        return (i < 0 ? log : log.substring(0, i)).replaceAll("\\s+$", "");
    }

    File dll() {
        return new File(dir, "Lossless.dll");
    }

    synchronized void putDll(InputStream in) throws IOException {
        install();
        File tmp = new File(dir, "Lossless.dll.new");
        copy(in, tmp);
        if (tmp.length() < 100_000) {
            tmp.delete();
            throw new IOException("that file is too small to be Lossless.dll");
        }
        if (!tmp.renameTo(dll())) {
            throw new IOException("could not put Lossless.dll in place");
        }
    }

    // ---- small file helpers

    /** An empty file the app owns, so that root's writes into it stay readable to the app. */
    private static void fresh(File f) throws IOException {
        f.delete();
        if (!f.createNewFile()) {
            throw new IOException("could not make " + f.getName());
        }
    }

    static String read(File f) {
        try {
            return new String(Files.readAllBytes(f.toPath()), StandardCharsets.UTF_8);
        } catch (IOException e) {
            return "";
        }
    }

    private static void write(File f, String s) throws IOException {
        Files.write(f.toPath(), s.getBytes(StandardCharsets.UTF_8));
    }

    private static void copy(InputStream in, File to) throws IOException {
        try (OutputStream out = new FileOutputStream(to)) {
            byte[] b = new byte[65536];
            int n;
            while ((n = in.read(b)) > 0) {
                out.write(b, 0, n);
            }
        }
    }

    static String sha256(File f) throws IOException {
        try (InputStream in = new FileInputStream(f)) {
            MessageDigest d = MessageDigest.getInstance("SHA-256");
            byte[] b = new byte[65536];
            int n;
            while ((n = in.read(b)) > 0) {
                d.update(b, 0, n);
            }
            StringBuilder s = new StringBuilder();
            for (byte x : d.digest()) {
                s.append(String.format("%02x", x));
            }
            return s.toString();
        } catch (java.security.NoSuchAlgorithmException e) {
            throw new IOException(e);
        }
    }
}
