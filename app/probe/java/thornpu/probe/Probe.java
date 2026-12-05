package thornpu.probe;

import android.content.Context;
import android.os.Build;
import android.os.IBinder;
import android.os.Parcel;
import android.os.Process;
import java.io.File;
import java.lang.reflect.InvocationTargetException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;

/**
 * Asks AYN's root service (PServerBinder, behind Thor settings > Run script as Root) two fixed, read-only questions from inside an
 * installed app, and says what came back or what stopped it:
 * 1. the reply channel: one line, read back from the call's reply (the service reads one line, then closes the pipe);
 * 2. the file channel: several lines that root appends into a file this app created first (so the app owns it and may read it back),
 *    the way the app's real steps would bring back a whole report.
 */
final class Probe {
    static final String COMMAND = "echo \"$(id) $(getenforce)\"";

    private Probe() {}

    static String run(Context context) {
        StringBuilder out = new StringBuilder();
        out.append("app uid ").append(Process.myUid()).append("; ").append(Build.MANUFACTURER).append(' ').append(Build.MODEL)
                .append("; Android ").append(Build.VERSION.RELEASE).append(" (").append(Build.DISPLAY).append(")\n");
        IBinder service;
        try {
            service = (IBinder) Class.forName("android.os.ServiceManager")
                    .getMethod("getService", String.class).invoke(null, "PServerBinder");
        } catch (InvocationTargetException e) {
            return out.append("NO ACCESS (service lookup): ").append(e.getCause()).toString();
        } catch (Throwable t) {
            return out.append("NO ACCESS (service lookup): ").append(t).toString();
        }
        if (service == null) {
            return out.append("NO SERVICE: PServerBinder is not visible to this app").toString();
        }

        String reply = ask(service, COMMAND);
        if (reply == null) {
            out.append("REFUSED (call): see the log");
        } else if (reply.contains("uid=0")) {
            out.append("ANSWERED: ").append(reply);
        } else if (reply.isEmpty()) {
            out.append("EMPTY REPLY: the service answered nothing (a silent refusal looks like this)");
        } else {
            out.append("OTHER REPLY: ").append(reply);
        }

        File file = new File(context.getFilesDir(), "file-channel.txt");
        String path = file.getAbsolutePath();
        if (!path.matches("[A-Za-z0-9/._-]+")) {
            return out.append("\nFILE CHANNEL: not tried (unexpected characters in ").append(path).append(')').toString();
        }
        try {
            Files.deleteIfExists(file.toPath());
            Files.createFile(file.toPath());
            String command = "(id; getenforce; uname -r) >> " + path;
            if (command.length() > 200) {
                return out.append("\nFILE CHANNEL: not tried (command longer than 200 characters)").toString();
            }
            ask(service, command);
            String text = "";
            for (int i = 0; i < 30; i++) {   // up to 3 s, in case the service answers before the command is done
                text = new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8).trim();
                if (text.split("\n").length >= 3) {
                    break;
                }
                Thread.sleep(100);
            }
            long lines = text.isEmpty() ? 0 : text.split("\n").length;
            out.append("\nFILE CHANNEL: ").append(text.contains("uid=0") && lines >= 3 ? "WORKS" : "FAILED")
                    .append(" (").append(lines).append(" lines read back)\n").append(text);
            Files.deleteIfExists(file.toPath());
        } catch (Throwable t) {
            out.append("\nFILE CHANNEL: FAILED: ").append(t);
        }
        return out.toString();
    }

    /** The service's reply, trimmed; "" for none; null if the call threw. */
    private static String ask(IBinder service, String command) {
        Parcel data = Parcel.obtain();
        Parcel reply = Parcel.obtain();
        try {
            data.writeStringArray(new String[] {command, "1"});
            service.transact(0, data, reply, 0);
            byte[] text = reply.createByteArray();
            return text == null ? "" : new String(text, StandardCharsets.UTF_8).trim();
        } catch (Throwable t) {
            android.util.Log.w("thornpu.probe", "call failed", t);
            return null;
        } finally {
            data.recycle();
            reply.recycle();
        }
    }
}
