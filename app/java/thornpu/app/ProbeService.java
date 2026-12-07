package thornpu.app;

import android.app.ActivityManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Process;
import android.os.ResultReceiver;
import java.io.File;
import java.util.function.Consumer;

/**
 * This device's two questions, each in a process of its own, ":probe" in the manifest, started fresh for each and ended after its answer. A
 * vendor library that crashes or hangs then takes only that process with it, never the app. No root.
 * <ul>
 * <li>DSP: what the compute DSP is (app/native/dspinfo.c: FastRPC's capability query, read only), as any app may ask it on any device.
 * <li>QNN: the demos' helper's upscaler check, run in the app's own process on the QNN runtime the app carries (app/native/qnncheck.c). It
 * puts code on the DSP: MainActivity offers it on the Thor only.
 * </ul>
 */
public final class ProbeService extends Service {
    static final String RECEIVER = "receiver", JOB = "job", TEXT = "text", ERROR = "error";
    static final String LIBRARY = "libcdsprpc.so";
    static final int CDSP = 3;
    /** The jobs, and how long each may take before its process is ended (the QNN check prepares and checks every network the app carries). */
    static final int DSP = 0, QNN = 1;
    static final long[] TIMEOUT_MS = {10_000, 600_000};
    private static final String[] WHAT = {"The probe", "QNN's check"};

    static native String dspInfo(String library, int domain);

    static native String qnnCheck(String nativeDir, String workDir, String outDir);

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        ResultReceiver back = intent == null ? null : receiver(intent);
        if (back == null) {
            stopSelf(startId);
            return START_NOT_STICKY;
        }
        final int job = intent.getIntExtra(JOB, DSP);
        new Thread(() -> {
            Bundle b = new Bundle();
            try {
                String t;
                if (job == QNN) {
                    // the files it loads: the skel and the networks in the work folder (the app's own process puts them there), the ARM
                    // libraries in the native folder, each as built
                    Work w = new Work(this);
                    w.verify("libQnnHtpV73Skel.so");
                    for (String[] a : BuildInfo.ASSETS) {
                        if (a[0].endsWith(".net")) {
                            w.verify(a[0]);
                        }
                    }
                    w.verifyNative();
                    File out = new File(getCacheDir(), "qnncheck");
                    if (!out.isDirectory() && !out.mkdirs()) {
                        throw new java.io.IOException("no folder " + out);
                    }
                    System.loadLibrary("thornpu_qnn");
                    t = qnnCheck(w.nativeDir(), w.dir.getAbsolutePath(), out.getAbsolutePath());
                } else {
                    System.loadLibrary("thornpu_probe");
                    t = dspInfo(LIBRARY, CDSP);
                }
                b.putString(TEXT, t == null ? "" : t);
            } catch (Throwable t) {
                b.putString(ERROR, t.toString());
            }
            back.send(0, b);
            stopSelf(startId);
            Process.killProcess(Process.myPid());   // (a vendor library never stays loaded in a process that lives on)
        }, job == QNN ? "qnncheck" : "dspinfo").start();
        return START_NOT_STICKY;
    }

    @SuppressWarnings("deprecation")   // (the typed form is API 33; this app runs from 31)
    private static ResultReceiver receiver(Intent intent) {
        return Build.VERSION.SDK_INT >= 33 ? intent.getParcelableExtra(RECEIVER, ResultReceiver.class) : intent.getParcelableExtra(RECEIVER);
    }

    /**
     * From the app's own process: runs one job, and calls text on the main thread with its lines, or failed with why. A job that gives no answer
     * within its TIMEOUT_MS is ended.
     */
    static void ask(Context c, Handler main, int job, Consumer<String> text, Consumer<String> failed) {
        final boolean[] over = {false};
        Runnable late = () -> {
            if (over[0]) {
                return;
            }
            over[0] = true;
            end(c);
            failed.accept(WHAT[job] + " gave no answer within " + TIMEOUT_MS[job] / 1000 + " s and was ended.");
        };
        ResultReceiver r = new ResultReceiver(main) {
            @Override
            protected void onReceiveResult(int code, Bundle b) {
                if (over[0]) {
                    return;
                }
                over[0] = true;
                main.removeCallbacks(late);
                String e = b == null ? "no answer" : b.getString(ERROR);
                if (e != null) {
                    failed.accept(WHAT[job] + " could not run: " + e);
                } else {
                    text.accept(b.getString(TEXT, ""));
                }
            }
        };
        main.postDelayed(late, TIMEOUT_MS[job]);
        try {
            c.startService(new Intent(c, ProbeService.class).putExtra(RECEIVER, r).putExtra(JOB, job));
        } catch (RuntimeException e) {
            over[0] = true;
            main.removeCallbacks(late);
            failed.accept(WHAT[job] + " could not start: " + e);
        }
    }

    /** Ends the probe's process, if it is there. */
    private static void end(Context c) {
        ActivityManager am = c.getSystemService(ActivityManager.class);
        if (am == null || am.getRunningAppProcesses() == null) {
            return;
        }
        String name = c.getPackageName() + ":probe";
        for (ActivityManager.RunningAppProcessInfo p : am.getRunningAppProcesses()) {
            if (name.equals(p.processName)) {
                Process.killProcess(p.pid);
            }
        }
    }
}
