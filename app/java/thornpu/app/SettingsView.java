package thornpu.app;

import android.content.Context;
import android.content.res.ColorStateList;
import android.widget.CompoundButton;
import android.widget.LinearLayout;
import android.widget.Switch;
import android.widget.TextView;

/** Settings: both screens or one, the scripts for Thor settings' own menu, and what the app is, with its Licences screen in place of the rest. */
final class SettingsView extends LinearLayout {
    static final String GITHUB = "https://github.com/daniel-h-0/thor-npu-kit";
    private final Switch both;
    private final Switch automatic;
    private final TextView automaticNote;
    private final LinearLayout main;
    private LicencesView licences;
    private final TextView bothNote, saveNote, linkNote;
    private boolean quiet;

    interface Actions {
        void bothScreens(boolean on);

        void automaticStart(boolean on);

        void saveScripts();

        void openGitHub();
    }

    /** thor: whether this is a supported AYN handheld (AYN Thor or Odin2 Portal); elsewhere the scripts for AYN's menu are not offered. */
    SettingsView(Context c, Actions a, boolean thor) {
        super(c);
        setOrientation(VERTICAL);
        main = Ui.column(c);
        addView(main);

        LinearLayout screens = Ui.card(c, "Screens");
        both = new Switch(c);
        both.setText("Use both screens");
        both.setTextSize(15);
        both.setTextColor(Ui.TEXT);
        int[][] states = {{android.R.attr.state_checked}, {}};
        both.setThumbTintList(new ColorStateList(states, new int[] {Ui.ACCENT, 0xFFB0B4BA}));
        both.setTrackTintList(new ColorStateList(states, new int[] {0x803D7BD9, 0xFF4A505A}));
        both.setOnCheckedChangeListener((CompoundButton b, boolean on) -> {
            if (!quiet) {
                a.bothScreens(on);
            }
        });
        screens.addView(both, Ui.wide());
        bothNote = Ui.text(c, "", 13, Ui.DIM, false);
        screens.addView(bothNote);
        main.addView(screens);

        LinearLayout startup = Ui.card(c, "Startup");
        automatic = new Switch(c);
        automatic.setText("Switch on the NPU after restart");
        automatic.setTextSize(15);
        automatic.setTextColor(Ui.TEXT);
        automatic.setThumbTintList(both.getThumbTintList());
        automatic.setTrackTintList(both.getTrackTintList());
        automatic.setOnCheckedChangeListener((button, on) -> {
            if (!quiet) a.automaticStart(on);
        });
        startup.addView(automatic, Ui.wide());
        automaticNote = Ui.text(c, "", 13, Ui.DIM, false);
        startup.addView(automaticNote);
        if (thor) main.addView(startup);

        LinearLayout scripts = Ui.card(c, "Without the app");
        saveNote = Ui.text(c, "", 13, Ui.DIM, false);
        if (thor) {
            scripts.addView(Ui.text(c, "The same three scripts run from AYN settings > Run script as Root. Their answers are written beside them.",
                    13, Ui.DIM, false));
            LinearLayout row = Ui.row(c);
            row.setPadding(0, Ui.dp(c, 8), 0, 0);
            row.addView(Ui.secondary(c, "Save to Download", v -> a.saveScripts()), Ui.gapRight(c, 12));
            row.addView(saveNote, Ui.weight(1));
            scripts.addView(row);
        } else {
            scripts.addView(Ui.text(c, "The kit's scripts are for AYN's own settings menu (AYN Thor and Odin2 Portal), so they aren't offered on this device.", 13,
                    Ui.DIM, false));
        }
        main.addView(scripts);

        LinearLayout about = Ui.card(c, "About");
        about.addView(Ui.text(c, "Thor NPU Kit " + BuildInfo.VERSION, 15, Ui.TEXT, true));
        about.addView(Ui.text(c, "Built from " + BuildInfo.COMMIT + ". Internet access is for reports you submit. The boot permission "
                + "supports optional startup through AYN's root service. Nothing is sent in the background.", 13, Ui.DIM, false));
        TextView link = Ui.link(c, GITHUB.replace("https://", ""), v -> a.openGitHub());
        link.setPadding(0, Ui.dp(c, 8), 0, 0);
        about.addView(link);
        linkNote = Ui.text(c, "", 12, Ui.DIM, false);
        linkNote.setPadding(0, 0, 0, Ui.dp(c, 8));
        about.addView(linkNote);
        about.addView(Ui.text(c, "The app is GPL-3.0-or-later; its other parts have their own licences. Frame generation engine: "
                + "github.com/daniel-h-0/lsfg-hexagon.", 13, Ui.DIM, false));
        LinearLayout licenceRow = Ui.row(c);
        licenceRow.setPadding(0, Ui.dp(c, 8), 0, Ui.dp(c, 4));
        licenceRow.addView(Ui.secondary(c, "Licences", v -> openLicences()), Ui.gapRight(c, 12));
        licenceRow.addView(Ui.text(c, "Every part of the app, its licence and where its source is. Offline.", 13, Ui.DIM, false), Ui.weight(1));
        about.addView(licenceRow);
        StringBuilder sums = new StringBuilder("sha256, first 16 digits\n");
        for (String[] f : BuildInfo.ASSETS) {
            if (f[0].startsWith("thor-npu-")) {
                sums.append(f[1], 0, 16).append("  ").append(f[0]).append('\n');
            }
        }
        sums.append(BuildInfo.DSP, 0, 16).append("  the engine's NPU library\n");
        sums.append("engine at ").append(BuildInfo.ENGINE, 0, 12).append('\n');
        TextView s = Ui.mono(c, sums.toString().trim());
        s.setPadding(0, Ui.dp(c, 8), 0, 0);
        about.addView(s);
        main.addView(about);
    }

    /** The Licences screen in place of the settings (made the first time: it reads the APK's list then). */
    private void openLicences() {
        if (licences == null) {
            licences = new LicencesView(getContext(), this::closeLicences);
            addView(licences);
        }
        licences.reset();
        main.setVisibility(GONE);
        licences.setVisibility(VISIBLE);
    }

    private void closeLicences() {
        licences.reset();
        licences.setVisibility(GONE);
        main.setVisibility(VISIBLE);
    }

    void setAutomatic(boolean on, boolean available, String note) {
        quiet = true;
        automatic.setChecked(on);
        automatic.setEnabled(available);
        quiet = false;
        automaticNote.setText(note);
    }

    /** The switch's state (without telling anyone) and the line under it. */
    void setBoth(boolean on, String note) {
        quiet = true;
        both.setChecked(on);
        quiet = false;
        bothNote.setText(note);
    }

    /** The line under the GitHub link: where it opens, or (non-null) why it did not. */
    void setLinkNote(String where, String problem) {
        linkNote.setText(problem != null ? problem : where == null ? "" : where);
        linkNote.setTextColor(problem != null ? Ui.WARN : Ui.DIM);
    }

    void setSaveNote(String s) {
        saveNote.setText(s == null ? "" : s);
    }
}
