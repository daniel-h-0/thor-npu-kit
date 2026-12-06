package thornpu.app;

import android.content.Context;
import android.graphics.Bitmap;
import android.text.format.DateFormat;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.util.Locale;
import java.util.function.IntConsumer;

/**
 * The self-test's results: frame generation (the flip-book, the picture's closeness, the time a frame takes) and the tensor unit (its faulty
 * lanes drawn). On a wide window each card is two columns. With both screens in use it also holds what the upper screen shows instead: a step's
 * lines while it runs, a report, or a line saying where results will appear.
 */
final class ResultsView extends LinearLayout {
    private final boolean wide;
    private final LinearLayout live, report, frame, silicon;
    private final TextView liveTitle, liveLog, emptyText, reportTitle, reportText;
    private final LinearLayout reportButtons;

    ResultsView(Context c) {
        super(c);
        setOrientation(VERTICAL);
        wide = Ui.widthDp(c) >= 640;

        live = Ui.card(c, null);
        liveTitle = Ui.text(c, "", 17, Ui.TEXT, true);
        live.addView(liveTitle);
        liveLog = Ui.logBox(c);
        live.addView(liveLog, Ui.wide(c, 8));
        live.setVisibility(GONE);
        addView(live);

        report = Ui.card(c, null);
        LinearLayout reportHead = Ui.row(c);
        reportTitle = Ui.text(c, "", 17, Ui.TEXT, true);
        reportHead.addView(reportTitle, Ui.weight(1));
        reportButtons = Ui.row(c);
        reportHead.addView(reportButtons);
        report.addView(reportHead);
        reportText = Ui.logBox(c);
        reportText.setTextIsSelectable(true);
        report.addView(reportText, Ui.wide(c, 8));
        report.setVisibility(GONE);
        addView(report);

        emptyText = Ui.text(c, "", 15, Ui.DIM, false);
        emptyText.setGravity(Gravity.CENTER);
        emptyText.setPadding(Ui.dp(c, 24), Ui.dp(c, 48), Ui.dp(c, 24), Ui.dp(c, 48));
        emptyText.setVisibility(GONE);
        addView(emptyText);

        frame = Ui.card(c, "Frame generation");
        frame.setVisibility(GONE);
        addView(frame);
        silicon = Ui.card(c, "Tensor unit");
        silicon.setVisibility(GONE);
        addView(silicon);
    }

    /** A step's lines while it runs (both screens: the upper one shows them); null hides them. */
    void setLive(String title, String log) {
        live.setVisibility(title == null ? GONE : VISIBLE);
        if (title == null) {
            return;
        }
        liveTitle.setText(title);
        String[] lines = log.split("\n", -1);
        int from = Math.max(0, lines.length - 24);
        StringBuilder s = new StringBuilder();
        for (int i = from; i < lines.length; i++) {
            s.append(lines[i]).append(i + 1 < lines.length ? "\n" : "");
        }
        liveLog.setText(s.length() == 0 ? "Starting..." : s);
    }

    /** A report in place of the results (both screens); null hides it. */
    void setReport(String title, String text, Runnable share, Runnable close) {
        report.setVisibility(title == null ? GONE : VISIBLE);
        reportButtons.removeAllViews();
        if (title == null) {
            return;
        }
        Context c = getContext();
        reportTitle.setText(title);
        reportText.setText(text);
        reportButtons.addView(Ui.secondary(c, "Share", v -> share.run()), Ui.gapRight(c, 8));
        reportButtons.addView(Ui.secondary(c, "Close", v -> close.run()));
    }

    /** A line where the results will appear; null hides it. */
    void setEmpty(String text) {
        emptyText.setVisibility(text == null ? GONE : VISIBLE);
        emptyText.setText(text == null ? "" : text);
    }

    void hideTest() {
        frame.setVisibility(GONE);
        silicon.setVisibility(GONE);
    }

    /** Whether a self-test's results are drawn (either card has content). */
    boolean hasTest() {
        return frame.getChildCount() > 1 || silicon.getChildCount() > 1;
    }

    /** The last results drawn, shown again (after a report or a run covered them). */
    void revealTest() {
        frame.setVisibility(frame.getChildCount() > 1 ? VISIBLE : GONE);
        silicon.setVisibility(silicon.getChildCount() > 1 ? VISIBLE : GONE);
    }

    /** Forgets the results drawn (a new run, or none). */
    void clearTest() {
        clear(frame);
        clear(silicon);
        hideTest();
    }

    private static void clear(LinearLayout card) {
        while (card.getChildCount() > 1) {
            card.removeViewAt(1);
        }
    }

    // ---- frame generation

    void setFrame(Report.Test t, Bitmap[] pictures, String pictureProblem, long stamp, IntConsumer zoom) {
        Context c = getContext();
        clear(frame);
        if (t.frameAnswer == null && t.timings.isEmpty()) {
            frame.setVisibility(GONE);
            return;
        }
        frame.setVisibility(VISIBLE);
        Ui.recolor(Ui.chipOf(frame), t.frameWorks() ? "Works" : t.frameAnswer != null && t.frameAnswer.startsWith("does NOT") ? "Fails" : "See report",
                t.frameWorks() ? Ui.GOOD : t.frameAnswer != null && t.frameAnswer.startsWith("does NOT") ? Ui.BAD : Ui.WARN);

        frame.addView(Ui.text(c, "Last self-test · " + DateFormat.format("d MMM, HH:mm", stamp) + " · " + t.tensorSummary(),
                13, t.allExact() ? Ui.GOOD : Ui.WARN, true), Ui.wide(c, 4));
        LinearLayout picture = Ui.column(c);
        if (pictures != null) {
            picture.addView(Ui.text(c, "Saved playback · NPU motion, CPU blend · Tap to zoom", 12, Ui.DIM, false));
            FlipView flip = new FlipView(c);
            flip.set(pictures);
            flip.setOnClickListener(v -> zoom.accept(flip.current()));
            picture.addView(flip, Ui.wide());
            LinearLayout controls = Ui.row(c);
            controls.setPadding(0, Ui.dp(c, 8), 0, 0);
            Button play = Ui.secondary(c, "Pause", null);
            play.setOnClickListener(v -> {
                flip.setPlaying(!flip.playing());
                play.setText(flip.playing() ? "Pause" : "Play");
            });
            Button with = Ui.secondary(c, "Hide NPU frame", null);
            with.setOnClickListener(v -> {
                flip.setWithNpu(!flip.withNpu());
                with.setText(flip.withNpu() ? "Hide NPU frame" : "Show NPU frame");
            });
            Button speed = Ui.secondary(c, "4 / s", null);
            speed.setOnClickListener(v -> {
                int n = flip.perSecond() == 2 ? 4 : flip.perSecond() == 4 ? 8 : 2;
                flip.setPerSecond(n);
                speed.setText(n + " / s");
            });
            controls.addView(play, Ui.gapRight(c, 8));
            controls.addView(Ui.secondary(c, "Step", v -> flip.step()), Ui.gapRight(c, 8));
            controls.addView(with, Ui.gapRight(c, 8));
            controls.addView(speed);
            picture.addView(controls);
        } else {
            if (pictureProblem != null) {
                picture.addView(Ui.text(c, "The picture can't be shown: " + pictureProblem + ".", 13, Ui.WARN, false));
            }
            for (String n : t.frameNotes) {
                picture.addView(Ui.text(c, n, 13, Ui.DIM, false));
            }
        }

        LinearLayout numbers = Ui.column(c);
        if (!Double.isNaN(t.db)) {
            numbers.addView(label(c, "Picture"));
            numbers.addView(Ui.text(c, String.format(Locale.ROOT, "%.1f dB from the true frame", t.db), 15, Ui.TEXT, true));
            String verdict = t.pictureVerdict == null ? "" : sentenceOf(t.pictureVerdict) + ". ";
            numbers.addView(Ui.text(c, verdict + (Double.isNaN(t.againDb) ? "" : String.format(Locale.ROOT, "Repeating the old frame: %.1f dB.", t.againDb)),
                    12, Ui.DIM, false));
        }
        if (pictures != null) {
            for (String note : t.frameNotes) {
                if (note.contains("timing:") || note.contains("ANOTHER")) numbers.addView(Ui.text(c, note, 12, Ui.WARN, false));
            }
        }
        if (t.same >= 0) {
            numbers.addView(label(c, "Repeatable"));
            numbers.addView(Ui.text(c, String.format(Locale.ROOT, "%d of %d runs the same", t.same, t.sameOf), 15,
                    t.same == t.sameOf ? Ui.TEXT : Ui.WARN, true));
        }
        if (!t.timings.isEmpty()) {
            numbers.addView(label(c, "Motion time per input frame"));
            numbers.addView(Ui.text(c, "Bar = average · Tick = maximum · Track = budget for 120 Hz", 12, Ui.DIM, false));
            for (Report.Timing g : t.timings) {
                boolean fast = g.verdict.startsWith("fast enough");
                LinearLayout r = Ui.row(c);
                r.addView(Ui.text(c, g.multiplier + "x", 13, Ui.TEXT, true), Ui.gapRight(c, 8));
                r.addView(Ui.text(c, String.format(Locale.ROOT, "%.1f / %.1f ms · max %.1f", g.ms, g.budgetMs, g.longestMs), 13, fast ? Ui.TEXT : Ui.WARN, false), Ui.weight(1));
                numbers.addView(r, Ui.wide(c, 2));
                BarView bar = new BarView(c);
                bar.set(g.ms, g.longestMs, g.budgetMs, fast ? Ui.GOOD : Ui.WARN);
                numbers.addView(bar, Ui.wide(c, 2));
            }
        }
        if (!t.vector.isEmpty()) {
            boolean exact = t.vector.size() == 3;
            for (String l : t.vector) {
                exact &= l.contains("speed: exact") && !l.contains("default");
            }
            TextView v = Ui.text(c, exact ? "Vector checks passed at all three speeds" : "Vector unit: see the report", 13, exact ? Ui.GOOD : Ui.WARN, false);
            v.setPadding(0, Ui.dp(c, 10), 0, 0);
            numbers.addView(v);
        }
        frame.addView(columns(c, picture, numbers, 3, 2));
    }

    private static String sentenceOf(String s) {
        return s.isEmpty() ? s : Character.toUpperCase(s.charAt(0)) + s.substring(1);
    }

    private static TextView label(Context c, String s) {
        TextView t = Ui.text(c, s, 12, Ui.DIM, false);
        t.setPadding(0, Ui.dp(c, 10), 0, 0);
        return t;
    }

    /** Two parts side by side on a wide window, one under the other otherwise. */
    private View columns(Context c, View left, View right, float wl, float wr) {
        LinearLayout l = wide ? Ui.row(c) : Ui.column(c);
        if (wide) {
            l.setGravity(Gravity.TOP);
            LinearLayout.LayoutParams a = Ui.weight(wl);
            a.rightMargin = Ui.dp(c, 16);
            l.addView(left, a);
            l.addView(right, Ui.weight(wr));
        } else {
            l.addView(left, Ui.wide());
            l.addView(right, Ui.wide(c, 4));
        }
        return l;
    }

    // ---- the tensor unit

    void setSilicon(Report.Test t) {
        Context c = getContext();
        clear(silicon);
        if (t.tensor.isEmpty()) {
            silicon.setVisibility(GONE);
            return;
        }
        silicon.setVisibility(VISIBLE);
        Report.TensorRun worst = t.worstTensor();
        boolean allExact = t.allExact();
        Ui.recolor(Ui.chipOf(silicon), worst != null ? "Fault" : allExact ? "Exact" : "Partly tested", worst != null ? Ui.WARN : allExact ? Ui.GOOD : Ui.DIM);

        LinearLayout text = Ui.column(c);
        int upTo = t.exactUpTo();
        String head;
        if (worst != null) {
            head = (upTo > 0 ? "Exact up to " + upTo + " channels. " : "") + String.format(Locale.ROOT, "At %d channels, 1 in %,d values differed across %d positions.",
                    worst.channels, worst.oneIn, worst.affected >= 0 ? worst.affected : worst.places.size());
        } else if (allExact) {
            head = "Every width tested was exact.";
        } else {
            head = "Not every width could be tested (see the report).";
        }
        text.addView(Ui.text(c, head, 14, Ui.TEXT, false));
        TextView why = Ui.text(c, "This test covers copy convolutions. LSFG motion uses the vector unit.", 13, Ui.DIM, false);
        why.setPadding(0, Ui.dp(c, 4), 0, Ui.dp(c, 6));
        text.addView(why);
        for (Report.TensorRun r : t.tensor) {
            LinearLayout row = Ui.row(c);
            TextView ch = Ui.text(c, r.channels + " channels", 13, Ui.DIM, false);
            ch.setMinWidth(Ui.dp(c, 92));
            row.addView(ch);
            String what = r.exact ? "exact" : r.wrong > 0 ? String.format(Locale.ROOT, "1 in %,d wrong", r.oneIn) : r.other;
            row.addView(Ui.text(c, what, 13, r.exact ? Ui.GOOD : r.wrong > 0 ? Ui.WARN : Ui.DIM, false), Ui.weight(1));
            text.addView(row);
        }

        if (worst == null) {
            silicon.addView(text);
            return;
        }
        LinearLayout grid = Ui.column(c);
        SiliconView v = new SiliconView(c);
        v.set(worst);
        grid.addView(v, Ui.wide());
        grid.addView(Ui.text(c, "One 8 × 8 block per output channel, numbered from 0. Red marks positions with errors at " + worst.channels + " channels."
                + (worst.affected > worst.places.size() ? " (First " + worst.places.size() + " of " + worst.affected + " places shown.)" : ""),
                12, Ui.DIM, false));
        silicon.addView(columns(c, grid, text, 3, 2));
    }
}
