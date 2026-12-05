package thornpu.probe;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.util.Log;

/** The probe without the screen: adb shell am broadcast -f 32 -n thornpu.probe/.ProbeReceiver (the answer is the result data). */
public final class ProbeReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        final PendingResult result = goAsync();
        new Thread(() -> {
            String answer = Probe.run(context);
            Log.i("thornpu.probe", answer);
            result.setResultCode(1);
            result.setResultData(answer);
            result.finish();
        }).start();
    }
}
