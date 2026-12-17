package thornpu.app;

import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.os.UserManager;
import java.util.Map;

/** One attempt per normal boot. No persisted scheduler job, system hook or retry. */
public final class BootJob extends JobService {
    private static final String ARMED = "firmware", BOOT = "confirmed_boot", NOTE = "note";
    static volatile boolean busy;
    static volatile int visible;
    private volatile boolean stopped;

    private static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("automatic_activation", MODE_PRIVATE);
    }

    static boolean enabled(Context c) {
        return prefs(c).contains(ARMED);
    }

    static String note(Context c, String currentBoot) {
        SharedPreferences p = prefs(c);
        return BootPolicy.startupNote(p.getString(NOTE, ""), p.getString(BOOT, null), currentBoot, enabled(c));
    }

    static boolean enable(Context c, String boot) {
        if (!Root.onThor() || busy || !c.getSystemService(UserManager.class).isSystemUser()) return false;
        return prefs(c).edit().putString(ARMED, Build.FINGERPRINT).putString(BOOT, boot).remove(NOTE).commit();
    }

    static void disable(Context c, String note) {
        prefs(c).edit().clear().putString(NOTE, note).apply();
        c.getSystemService(JobScheduler.class).cancel(BootReceiver.JOB);
    }

    @Override public boolean onStartJob(JobParameters params) {
        if (params.getJobId() != BootReceiver.JOB || !Root.onThor() || !enabled(this)
                || !getSystemService(UserManager.class).isSystemUser() || busy) return false;
        if (!Build.FINGERPRINT.equals(prefs(this).getString(ARMED, ""))) {
            prefs(this).edit().clear().putString(NOTE, "Firmware changed. Run the steps manually.").apply();
            return false;
        }
        if (visible > 0) {
            prefs(this).edit().putString(NOTE, "Skipped while the kit was open.").apply();
            return false;
        }
        busy = true;
        stopped = false;
        new Thread(() -> runOnce(params), "npu-boot").start();
        return true;
    }

    @Override public boolean onStopJob(JobParameters params) {
        stopped = true;
        return false;
    }

    private void runOnce(JobParameters params) {
        SharedPreferences p = prefs(this);
        String previous = p.getString(BOOT, null);
        Attempt attempt = new Attempt();
        String problem = "Check or Switch on was interrupted.";
        try {
            // A reboot, process death or timeout from here through verification leaves automatic activation off.
            if (!stopped && p.edit().clear().putString(NOTE, problem).commit()) {
                problem = BootPolicy.run(attempt, previous);
            }
        } catch (Exception e) {
            problem = "Startup check failed. Open the NPU tab to run the steps manually.";
        }
        final String result = problem;
        new Handler(Looper.getMainLooper()).post(() -> {
            busy = false;
            if (stopped) return;
            if (result == null) {
                p.edit().putString(ARMED, Build.FINGERPRINT).putString(BOOT, attempt.boot)
                        .putString(NOTE, BootPolicy.VERIFIED).apply();
            } else {
                p.edit().clear().putString(NOTE, result).apply();
            }
            jobFinished(params, false);
        });
    }

    private final class Attempt implements BootPolicy.Steps {
        // Keep manual reports available to the user and the opt-in contribution preview.
        private final Work work = new Work(BootJob.this, "boot-run");
        private String boot;

        @Override public long elapsed() { return SystemClock.elapsedRealtime(); }
        @Override public Map<String, String> status() throws Exception { return work.status(); }

        @Override public boolean waitUntil(long deadline) throws InterruptedException {
            while (!stopped && visible == 0) {
                long remaining = deadline - elapsed();
                if (remaining <= 0) return true;
                Thread.sleep(Math.min(remaining, 400L));
            }
            return false;
        }

        @Override public boolean check(String id) throws Exception {
            boot = id;
            return step("check", 120_000L) && work.checkedForBoot(id)
                    && "eligible".equals(Report.checkResult(work.report("check")));
        }

        @Override public boolean start(String id) throws Exception {
            return boot.equals(id) && step("on", 360_000L);
        }

        private boolean step(String name, long timeout) throws Exception {
            if (stopped || visible > 0 || elapsed() > BootPolicy.LATEST) return false;
            work.start(name);
            long end = elapsed() + timeout;
            while (!stopped && elapsed() < end) {
                String log = work.log(name);
                if (Work.finished(log)) {
                    String[] start = work.started(name);
                    return start != null && boot.equals(start[0]) && Work.exitCode(log) == 0;
                }
                Thread.sleep(400);
            }
            return false;
        }
    }
}
