package thornpu.app;

import android.content.Context;
import android.content.res.ColorStateList;
import android.view.View;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * Dual-screen-safe view for explicitly opt-in, anonymized community dataset contributions.
 * Shows exactly which local measurements are ready, plain-language privacy & CC0 disclosure,
 * an unchecked-by-default consent box, direct HTTPS submit (with repeat/enrichment state),
 * offline copy/share JSON fallbacks, and the complete exact JSON preview.
 */
final class ContributeView extends LinearLayout {
    interface Host {
        Submission.Bundle submissionBundle();

        /** Bitmask of sections already accepted for bundle.firmwareKey, or 0 if never submitted. */
        int submittedMask(String firmwareKey);

        String submittedHash(String firmwareKey);

        String submittedKitVersion(String firmwareKey);

        boolean submitting();

        SubmitClient.Outcome submitOutcome();

        void submitReport(Submission.Bundle bundle);

        void copyReportJson(String json);

        void shareReportJson(String json);

        void openDatasetPage();
    }

    private final Host host;
    private final TextView readyChip, readyLead, staleNote, stateNote, previewToggle, previewBox;
    private final LinearLayout checklist;
    private final CheckBox consent;
    private final Button submitBtn, copyBtn, shareBtn;
    private Submission.Bundle current;
    private boolean showJson = true;

    ContributeView(Context c, Host h) {
        super(c);
        setOrientation(VERTICAL);
        host = h;

        // 1. Readiness card
        LinearLayout ready = Ui.card(c, "Contribute anonymous results");
        readyChip = Ui.chipOf(ready);
        readyLead = Ui.text(c, "", 13, Ui.DIM, false);
        ready.addView(readyLead);
        checklist = Ui.column(c);
        checklist.setPadding(0, Ui.dp(c, 8), 0, 0);
        ready.addView(checklist);
        staleNote = Ui.text(c, "", 12, Ui.WARN, false);
        staleNote.setPadding(0, Ui.dp(c, 6), 0, 0);
        staleNote.setVisibility(GONE);
        ready.addView(staleNote);
        addView(ready);

        // 2. Privacy, consent & submit card
        LinearLayout privacy = Ui.card(c, "Privacy & public dataset");
        privacy.addView(Ui.text(c,
                "Nothing is sent automatically. Submitting is completely optional and helps map AYN Thor and Odin2 Portal NPU compatibility and benchmark performance "
                        + "(other Android devices are accepted too; public summaries spotlight AYN Thor and Odin2 Portal).",
                13, Ui.TEXT, false));
        privacy.addView(bullet(c, "Included: ",
                "Structured device/SoC facts, Check compatibility flags, and whichever benchmark metrics you have run (HVX exactness, LSFG 1080p "
                        + "timings/PSNR/motion checksum, coarse HMX tensor width & channel-mod-8 summaries, FastRPC DSP capabilities, and QNN upscaler timings/accuracy)."));
        privacy.addView(bullet(c, "Never included: ",
                "Serial numbers, accounts, Wi-Fi/network info, installed apps, file paths, install tokens, Lossless.dll, screenshots, raw logs, free-text notes, "
                        + "or exact tensor die coordinates."));
        privacy.addView(bullet(c, "Duplicate prevention: ",
                "Sends a separate one-way SHA-256 hash derived from Android's app-scoped ID (ANDROID_ID) so repeat runs from the same device update one entry "
                        + "instead of duplicating counts. That hash is kept privately on the intake server, is never published, and cannot be linked to your name or other apps. "
                        + "Your IP address is used only transiently for daily rate limiting and is never stored."));
        privacy.addView(bullet(c, "Public CC0 dataset & irreversibility: ",
                "Reviewed summaries are published publicly under CC0 1.0 (Public Domain) for anyone to inspect and analyze. Because no personal identity is stored, "
                        + "individual entries cannot be looked up or deleted after submission. Rare custom firmware or kernel strings may still distinguish an unusual build."));

        TextView dsLink = Ui.link(c, "Dataset repository: " + BuildInfo.DATASET_URL.replace("https://", ""), v -> host.openDatasetPage());
        dsLink.setPadding(0, Ui.dp(c, 8), 0, Ui.dp(c, 4));
        privacy.addView(dsLink);

        consent = new CheckBox(c);
        consent.setText("I reviewed the JSON preview below and consent to publishing this anonymized summary in a public CC0 dataset.");
        consent.setTextColor(Ui.TEXT);
        consent.setTextSize(13);
        consent.setButtonTintList(ColorStateList.valueOf(Ui.ACCENT));
        consent.setChecked(false);
        consent.setPadding(Ui.dp(c, 6), Ui.dp(c, 8), 0, Ui.dp(c, 8));
        consent.setOnCheckedChangeListener((b, checked) -> updateSubmitButton());
        privacy.addView(consent, Ui.wide(c, 4));

        LinearLayout actions = Ui.row(c);
        actions.setPadding(0, Ui.dp(c, 4), 0, 0);
        submitBtn = Ui.primary(c, "Submit anonymously", v -> {
            if (current != null && consent.isChecked()) {
                host.submitReport(current);
            }
        });
        copyBtn = Ui.secondary(c, "Copy JSON", v -> {
            if (current != null) {
                host.copyReportJson(current.prettyJson);
            }
        });
        shareBtn = Ui.secondary(c, "Share JSON", v -> {
            if (current != null) {
                host.shareReportJson(current.prettyJson);
            }
        });
        actions.addView(submitBtn, Ui.gapRight(c, 8));
        actions.addView(copyBtn, Ui.gapRight(c, 8));
        actions.addView(shareBtn);
        privacy.addView(actions);

        stateNote = Ui.text(c, "", 13, Ui.DIM, false);
        stateNote.setPadding(0, Ui.dp(c, 8), 0, 0);
        stateNote.setVisibility(GONE);
        privacy.addView(stateNote);
        addView(privacy);

        // 3. Exact JSON preview card
        LinearLayout preview = Ui.card(c, "Exact JSON preview");
        LinearLayout head = Ui.row(c);
        head.addView(Ui.text(c, "Every field that will be sent in the report body (excluding the private dedup hash):", 12, Ui.DIM, false), Ui.weight(1));
        previewToggle = Ui.link(c, "Hide", null);
        head.addView(previewToggle);
        preview.addView(head);
        previewBox = Ui.logBox(c);
        previewBox.setTextColor(Ui.TEXT);
        previewBox.setTextIsSelectable(true);
        previewToggle.setOnClickListener(v -> {
            showJson = !showJson;
            previewToggle.setText(showJson ? "Hide" : "Show");
            previewBox.setVisibility(showJson ? VISIBLE : GONE);
        });
        preview.addView(previewBox, Ui.wide(c, 8));
        addView(preview);

        refresh();
    }

    private static TextView bullet(Context c, String lead, String rest) {
        android.text.SpannableStringBuilder sb = new android.text.SpannableStringBuilder(lead + rest);
        sb.setSpan(new android.text.style.StyleSpan(android.graphics.Typeface.BOLD), 0, lead.length(), android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        TextView t = Ui.text(c, sb, 12, Ui.DIM, false);
        t.setPadding(0, Ui.dp(c, 6), 0, 0);
        return t;
    }

    void refresh() {
        Context c = getContext();
        String prevHash = current == null ? null : current.contentHash;
        current = host.submissionBundle();
        if (current != null && prevHash != null && !prevHash.equals(current.contentHash)) {
            // Reset opt-in checkbox whenever the underlying payload changes so consent always matches the reviewed preview.
            consent.setChecked(false);
        }

        checklist.removeAllViews();
        if (current == null) {
            Ui.recolor(readyChip, "Unavailable", Ui.DIM);
            readyLead.setText("Reading device information...");
            previewBox.setText("");
            updateSubmitButton();
            return;
        }

        if (current.thor) {
            readyLead.setText("You can submit right after Check, or run Self-test, Ask the DSP, and Check QNN first to include NPU performance metrics. "
                    + "Submitting Check now lets you update the same entry later when you run more benchmarks.");
            addCheckRow(c, current.hasCheck, "Step 1 · Check", current.hasCheck ? "Included" : "Not run yet (recommended first)");
            addCheckRow(c, current.hasSwitchOn, "Step 2 · Switch on", current.hasSwitchOn ? "Outcome included" : "Optional");
            addCheckRow(c, current.hasSelftest, "Step 3 · Self-test (HVX & HMX)",
                    current.hasSelftest ? (current.hasLsfg ? "Included (with LSFG 1080p timings & checksum)" : "Included (without Lossless.dll)")
                            : current.selftestStale ? "Skipped (recorded on an older firmware)" : "Optional — run to add HVX/LSFG/HMX metrics");
            addCheckRow(c, current.hasDsp, "This device · Ask the DSP",
                    current.hasDsp ? "Included" : "Optional — run while NPU is on");
            addCheckRow(c, current.hasQnn, "This device · Check QNN",
                    current.hasQnn ? "Included (" + current.qnnOk + "/" + current.qnnOf + " exact, 10 upscalers)"
                            : current.qnnStale ? "Skipped (recorded on an older firmware)" : "Optional — run to add upscaler benchmarks");
        } else {
            readyLead.setText("Other arm64 devices can contribute rootless chip and FastRPC capability facts. "
                    + "The public dashboard spotlights AYN Thor and Odin2 Portal data and lists other devices in a secondary table.");
            addCheckRow(c, true, "This device · Chip & FastRPC facts", "Included (no custom build fingerprint)");
            addCheckRow(c, current.hasDsp, "This device · Ask the DSP",
                    current.hasDsp ? "Included" : "Optional — tap Ask the DSP on This device first if supported");
        }

        if (current.selftestStale || current.qnnStale) {
            staleNote.setText("Note: Saved benchmarks from an older firmware version were automatically excluded so they do not mix with your current Check report. Re-run them to include.");
            staleNote.setVisibility(VISIBLE);
        } else {
            staleNote.setVisibility(GONE);
        }

        previewBox.setText(current.prettyJson);
        previewBox.setVisibility(showJson ? VISIBLE : GONE);
        updateSubmitButton();
    }

    private void addCheckRow(Context c, boolean included, String label, String detail) {
        LinearLayout row = Ui.row(c);
        row.setPadding(0, Ui.dp(c, 3), 0, Ui.dp(c, 3));
        TextView mark = Ui.text(c, included ? "✓" : "○", 14, included ? Ui.GOOD : Ui.DIM, true);
        mark.setMinWidth(Ui.dp(c, 22));
        row.addView(mark);
        row.addView(Ui.text(c, label, 13, Ui.TEXT, included), Ui.weight(2));
        row.addView(Ui.text(c, detail, 12, included ? Ui.GOOD : Ui.DIM, false), Ui.weight(3));
        checklist.addView(row);
    }

    private void updateSubmitButton() {
        boolean busy = host.submitting();
        boolean hasEndpoint = SubmitClient.isHttpsEndpoint(BuildInfo.INTAKE_URL);
        if (current == null) {
            submitBtn.setEnabled(false);
            copyBtn.setEnabled(false);
            shareBtn.setEnabled(false);
            return;
        }
        copyBtn.setEnabled(true);
        shareBtn.setEnabled(true);

        int prevMask = host.submittedMask(current.firmwareKey);
        String prevHash = host.submittedHash(current.firmwareKey);
        String prevVer = host.submittedKitVersion(current.firmwareKey);
        boolean submittedBefore = prevMask != 0 || (prevHash != null && !prevHash.isEmpty());
        boolean hasEnrichment = submittedBefore && !current.contentHash.equals(prevHash)
                && ((current.sectionMask & ~prevMask) != 0 || SubmitClient.compareSemver(BuildInfo.VERSION, prevVer) > 0);
        boolean upToDate = submittedBefore && !hasEnrichment;

        if (!current.canSubmit()) {
            Ui.recolor(readyChip, "Run Check first", Ui.WARN);
        } else if (busy) {
            Ui.recolor(readyChip, "Submitting...", Ui.INFO);
        } else if (upToDate) {
            Ui.recolor(readyChip, "Submitted", Ui.GOOD);
        } else if (hasEnrichment) {
            Ui.recolor(readyChip, "Update available", Ui.INFO);
        } else {
            Ui.recolor(readyChip, "Ready", Ui.GOOD);
        }

        submitBtn.setText(busy ? "Submitting..." : upToDate ? "Already submitted" : hasEnrichment ? "Update submission" : "Submit anonymously");
        submitBtn.setEnabled(!busy && hasEndpoint && current.canSubmit() && !upToDate && consent.isChecked());
        consent.setEnabled(!busy && hasEndpoint && current.canSubmit() && !upToDate);

        SubmitClient.Outcome out = host.submitOutcome();
        if (busy) {
            setNote("Preparing proof-of-work check and sending over HTTPS...", Ui.INFO);
        } else if (out != null) {
            int col = out.accepted() ? Ui.GOOD
                    : (out.kind == SubmitClient.Outcome.DUPLICATE || out.kind == SubmitClient.Outcome.LIMIT || out.kind == SubmitClient.Outcome.RATE_LIMITED)
                            ? Ui.WARN : Ui.BAD;
            setNote(out.message, col);
        } else if (!current.canSubmit()) {
            setNote("Run Step 1 (Check) first before submitting full results from this device.", Ui.WARN);
        } else if (!hasEndpoint) {
            setNote("Online submission endpoint is not configured in this build. You can still inspect, copy, or share the anonymized JSON below.", Ui.DIM);
        } else if (upToDate) {
            setNote("These results are already submitted for this device and firmware. Run additional benchmarks (Self-test, Ask the DSP, or Check QNN) to update your entry.", Ui.GOOD);
        } else if (hasEnrichment) {
            setNote("New benchmark results are ready. Updating replaces this device's existing entry for this firmware without creating a duplicate.", Ui.INFO);
        } else if (!consent.isChecked()) {
            setNote("Review the preview below and check the consent box above to enable submission.", Ui.DIM);
        } else {
            stateNote.setVisibility(GONE);
        }
    }

    private void setNote(String text, int color) {
        stateNote.setText(text);
        stateNote.setTextColor(color);
        stateNote.setVisibility(VISIBLE);
    }
}
