package thornpu.probe;

import android.os.Build;
import android.os.IBinder;
import android.os.Parcel;
import android.os.Process;
import java.lang.reflect.InvocationTargetException;
import java.nio.charset.StandardCharsets;

/**
 * Asks AYN's root service (PServerBinder, behind Thor settings > Run script as Root) to run one fixed, read-only
 * command from inside an installed app, and says what came back or what stopped it.
 */
final class Probe {
    /** One line of output only: the service reads one line, then closes the pipe. Far below its 200-character limit. */
    static final String COMMAND = "echo \"$(id) $(getenforce)\"";

    private Probe() {}

    static String run() {
        String head = "app uid " + Process.myUid() + "; " + Build.MANUFACTURER + " " + Build.MODEL
                + "; Android " + Build.VERSION.RELEASE + " (" + Build.DISPLAY + ")\n";
        return head + ask(COMMAND);
    }

    private static String ask(String command) {
        if (command.length() > 200) {
            return "NOT SENT: longer than 200 characters";
        }
        IBinder service;
        try {
            service = (IBinder) Class.forName("android.os.ServiceManager")
                    .getMethod("getService", String.class).invoke(null, "PServerBinder");
        } catch (InvocationTargetException e) {
            return "NO ACCESS (service lookup): " + e.getCause();
        } catch (Throwable t) {
            return "NO ACCESS (service lookup): " + t;
        }
        if (service == null) {
            return "NO SERVICE: PServerBinder is not visible to this app";
        }
        Parcel data = Parcel.obtain();
        Parcel reply = Parcel.obtain();
        try {
            data.writeStringArray(new String[] {command, "1"});
            boolean known = service.transact(0, data, reply, 0);
            byte[] text = reply.createByteArray();
            String answer = text == null ? "(no output)" : new String(text, StandardCharsets.UTF_8).trim();
            return (known ? "ANSWERED: " : "UNKNOWN CALL: ") + answer;
        } catch (Throwable t) {
            return "REFUSED (call): " + t;
        } finally {
            data.recycle();
            reply.recycle();
        }
    }
}
