package thornpu.app;

import android.app.job.JobInfo;
import android.app.job.JobScheduler;
import android.content.BroadcastReceiver;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.SystemClock;
import android.os.UserManager;

/** No root work in the receiver. A queued job belongs to this boot only. */
public final class BootReceiver extends BroadcastReceiver {
    static final int JOB = 1;

    @Override public void onReceive(Context context, Intent intent) {
        if (!Intent.ACTION_BOOT_COMPLETED.equals(intent.getAction()) || !Root.onThor()
                || !context.getSystemService(UserManager.class).isSystemUser() || !BootJob.enabled(context)) return;
        JobInfo job = new JobInfo.Builder(JOB, new ComponentName(context, BootJob.class))
                .setMinimumLatency(Math.max(0, BootPolicy.checkFrom(Build.MODEL, Build.DISPLAY) - SystemClock.elapsedRealtime()))
                .build();
        if (context.getSystemService(JobScheduler.class).schedule(job) != JobScheduler.RESULT_SUCCESS) {
            BootJob.disable(context, "Android could not schedule the check.");
        }
    }
}
