package thornpu.app;

import java.util.List;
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

    /** The status line shown after Save to Download finishes. */
    static String saveSummary(int saved, List<String> already, List<String> taken, String error) {
        int upToDate = already == null ? 0 : already.size();
        String note;
        if (error != null) {
            note = "Not all saved (" + error + ").";
        } else if (saved == 0 && upToDate > 0 && (taken == null || taken.isEmpty())) {
            note = "Already up to date: " + (upToDate == 1 ? "1 script" : "all " + upToDate + " scripts")
                    + " in Download match this version.";
        } else {
            note = "Saved: " + saved + (saved == 1 ? " script" : " scripts") + " in Download"
                    + (upToDate > 0 ? "; " + upToDate + " already up to date." : ".");
        }
        if (taken != null && !taken.isEmpty()) {
            note += " Not saved: " + String.join(", ", taken) + ". Another file in Download, not this app's, has "
                    + (taken.size() == 1 ? "that name" : "those names")
                    + ", and the settings menu finds a script only under its own name. Delete that file in Files, then save again.";
        }
        return note;
    }
}
