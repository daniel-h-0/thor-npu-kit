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
import java.util.function.Consumer;

/**
 * Asks the compute DSP what it is (app/native/dspinfo.c: FastRPC's capability query, read only) in a process of its own, ":probe" in the
 * manifest, started fresh for each question and ended after its answer. A vendor's FastRPC library that crashes or hangs then takes only that
 * process with it, never the app. No root: this is what any app may ask, on any device.
 */
public final class ProbeService extends Service {
    static final String RECEIVER = "receiver", TEXT = "text", ERROR = "error";
    static final String LIBRARY = "libcdsprpc.so";
    static final int CDSP = 3;
    static final long TIMEOUT_MS = 10_000;

    static native String dspInfo(String library, int domain);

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
        new Thread(() -> {
            Bundle b = new Bundle();
            try {
                System.loadLibrary("thornpu_probe");
                String t = dspInfo(LIBRARY, CDSP);
                b.putString(TEXT, t == null ? "" : t);
            } catch (Throwable t) {
                b.putString(ERROR, t.toString());
            }
            back.send(0, b);
            stopSelf(startId);
            Process.killProcess(Process.myPid());   // (a vendor library never stays loaded in a process that lives on)
        }, "dspinfo").start();
        return START_NOT_STICKY;
    }

    @SuppressWarnings("deprecation")   // (the typed form is API 33; this app runs from 31)
    private static ResultReceiver receiver(Intent intent) {
        return Build.VERSION.SDK_INT >= 33 ? intent.getParcelableExtra(RECEIVER, ResultReceiver.class) : intent.getParcelableExtra(RECEIVER);
    }

    /**
     * From the app's own process: asks once, and calls done on the main thread with the probe's lines, or with null and why. A probe that
     * gives no answer within TIMEOUT_MS is ended.
     */
    static void ask(Context c, Handler main, Consumer<String> text, Consumer<String> failed) {
        final boolean[] over = {false};
        Runnable late = () -> {
            if (over[0]) {
                return;
            }
            over[0] = true;
            end(c);
            failed.accept("The probe gave no answer within " + TIMEOUT_MS / 1000 + " s and was ended.");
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
                    failed.accept("The probe could not run: " + e);
                } else {
                    text.accept(b.getString(TEXT, ""));
                }
            }
        };
        main.postDelayed(late, TIMEOUT_MS);
        try {
            c.startService(new Intent(c, ProbeService.class).putExtra(RECEIVER, r));
        } catch (RuntimeException e) {
            over[0] = true;
            main.removeCallbacks(late);
            failed.accept("The probe could not start: " + e);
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
