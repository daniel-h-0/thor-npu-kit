package thornpu.app;

import java.util.regex.Pattern;

/**
 * The names a script saved to Download may have. Android keeps a name that another app's or adb's file already holds for that file and
 * stores the new one under another: on the Thor "thor-npu-check.sh (1)", elsewhere "thor-npu-check (1).sh". The settings menu's launcher
 * finds a script only as Download/*.sh, so a copy under such a name is never run from the menu, and Save to Download removes this app's own
 * copies under any of these names before it saves. Plain Java, so the host tests run it (SavedNameTest).
 */
final class SavedName {
    private SavedName() {}

    /** Whether shown is the script's own name or a name Android gives a copy of it when that name is taken. */
    static boolean copyOf(String script, String shown) {
        if (script == null || shown == null) {
            return false;
        }
        if (shown.equals(script)) {
            return true;
        }
        String base = script.endsWith(".sh") ? script.substring(0, script.length() - 3) : null;
        return shown.matches(Pattern.quote(script) + " \\(\\d{1,4}\\)")
                || base != null && shown.matches(Pattern.quote(base) + " \\(\\d{1,4}\\)\\.sh");
    }
}
