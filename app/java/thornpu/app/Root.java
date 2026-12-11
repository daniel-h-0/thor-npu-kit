package thornpu.app;

import android.os.Build;
import android.os.IBinder;
import android.os.Parcel;
import java.lang.reflect.InvocationTargetException;
import java.nio.charset.StandardCharsets;

/**
 * AYN's root service (PServerBinder): the one behind Thor settings > Run script as Root, reached the same way (proven from an installed app on
 * 2026-12-05). It runs one command through `sh -c` as root and gives back one line of its output. Only short commands go to it: it ran a 212-character
 * command whole, ignored one of 262 and crashed on one of 4,000, so this class refuses anything over 200 characters. All the real work is in files.
 */
final class Root {
    static final int LIMIT = 200;

    /** Why the service could not be used, in words for the owner; null while it can. */
    private static String unreachable;
    private static IBinder service;

    private Root() {}

    /** Whether this is the device the kit is made for (AYN's maker and model, read without root): the one gate before any root call. */
    static boolean onThor() {
        return Device.isThor(Build.MANUFACTURER, Build.MODEL);
    }

    /** The service, looked up once; null if this app cannot reach it (see {@link #why()}), and never looked up off the Thor. */
    static synchronized IBinder service() {
        if (!onThor()) {
            unreachable = "This is not an AYN Thor or Odin2 Portal: the kit uses no root service here.";
            return null;
        }
        if (service != null && service.isBinderAlive()) {
            return service;
        }
        service = null;
        try {
            service = (IBinder) Class.forName("android.os.ServiceManager")
                    .getMethod("getService", String.class).invoke(null, "PServerBinder");
            unreachable = service == null ? "AYN's root service is not there, or this app may not see it." : null;
        } catch (InvocationTargetException e) {
            unreachable = "Android refused the way to AYN's root service (" + e.getCause() + ").";
        } catch (Throwable t) {
            unreachable = "Android refused the way to AYN's root service (" + t + ").";
        }
        return service;
    }

    static synchronized String why() {
        return unreachable;
    }

    /**
     * Runs one short command as root and returns the first line of its output ("" for none). Throws if the command is too long or the service
     * cannot be reached or the call fails.
     */
    static String run(String command) throws RootException {
        if (!onThor()) {
            throw new RootException("not sent: this is not an AYN Thor or Odin2 Portal, and the kit only reads here");
        }
        if (command.length() > LIMIT) {
            throw new RootException("not sent: a command for the root service must stay under " + LIMIT + " characters");
        }
        if (command.indexOf('\n') >= 0) {
            throw new RootException("not sent: one line only");
        }
        IBinder b = service();
        if (b == null) {
            throw new RootException(why());
        }
        Parcel data = Parcel.obtain();
        Parcel reply = Parcel.obtain();
        try {
            data.writeStringArray(new String[] {command, "1"});
            if (!b.transact(0, data, reply, 0)) {
                throw new RootException("the root service did not know the call");
            }
            byte[] text = reply.createByteArray();
            return text == null ? "" : new String(text, StandardCharsets.UTF_8).trim();
        } catch (RootException e) {
            throw e;
        } catch (Throwable t) {
            throw new RootException("the call to the root service failed: " + t);
        } finally {
            data.recycle();
            reply.recycle();
        }
    }

    static final class RootException extends Exception {
        private static final long serialVersionUID = 1L;

        RootException(String message) {
            super(message);
        }
    }
}
