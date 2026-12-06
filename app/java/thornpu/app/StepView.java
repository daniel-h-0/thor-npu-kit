package thornpu.app;

import android.content.Context;
import android.graphics.Rect;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * One step on screen: number, name, state and its button in one row; a line under it (what it does, or why it cannot run now); its answer;
 * the confirmation, in place, before it runs; and the lines it prints, as many as the screen has room for.
 */
final class StepView extends LinearLayout {
    final String step;
    final Button button;
    /** Room for a step's own extra row (the self-test's Lossless.dll). */
    final LinearLayout extra;
    private final TextView state, sub, answer, log, more, report;
    private final LinearLayout confirm;
    private final TextView confirmText;
    private final Button confirmYes;
    private final String about;
    private String logText = "";
    private int shown = 10;
    private boolean all;

    StepView(Context c, int number, String step, String title, String about, String label, View.OnClickListener click) {
        super(c);
        this.step = step;
        this.about = about;
        setOrientation(VERTICAL);
        setPadding(0, Ui.dp(c, 10), 0, Ui.dp(c, 10));

        LinearLayout head = Ui.row(c);
        TextView n = Ui.text(c, String.valueOf(number), 15, Ui.DIM, true);
        n.setMinWidth(Ui.dp(c, 22));
        head.addView(n);
        head.addView(Ui.text(c, title, 16, Ui.TEXT, true), Ui.gapRight(c, 10));
        state = Ui.chip(c, "", Ui.DIM);
        state.setVisibility(GONE);
        head.addView(state);
        Ui.spacer(head);
        button = Ui.primary(c, label, click);
        head.addView(button);
        addView(head);

        LinearLayout body = Ui.column(c);
        body.setPadding(Ui.dp(c, 22), 0, 0, 0);
        sub = Ui.text(c, about, 13, Ui.DIM, false);
        body.addView(sub);
        extra = Ui.column(c);
        body.addView(extra);

        LinearLayout answerRow = Ui.row(c);
        answer = Ui.text(c, "", 14, Ui.TEXT, true);
        answer.setPadding(0, Ui.dp(c, 4), 0, 0);
        answerRow.addView(answer, Ui.weight(1));
        report = Ui.link(c, "Report", null);
        report.setVisibility(GONE);
        answerRow.addView(report);
        answer.setVisibility(GONE);
        body.addView(answerRow);

        confirm = Ui.column(c);
        confirm.setVisibility(GONE);
        confirmText = Ui.text(c, "", 14, Ui.TEXT, false);
        confirm.addView(confirmText);
        LinearLayout yesNo = Ui.row(c);
        yesNo.setPadding(0, Ui.dp(c, 8), 0, 0);
        confirmYes = Ui.primary(c, "", null);
        yesNo.addView(confirmYes, Ui.gapRight(c, 8));
        yesNo.addView(Ui.secondary(c, "Cancel", v -> hideConfirm()));
        confirm.addView(yesNo);
        body.addView(confirm, Ui.wide(c, 8));

        log = Ui.logBox(c);
        log.setVisibility(GONE);
        body.addView(log, Ui.wide(c, 8));
        more = Ui.link(c, "", v -> {
            all = !all;
            render();
        });
        more.setVisibility(GONE);
        body.addView(more);
        addView(body);
    }

    void setState(String s, int color) {
        Ui.recolor(state, s, color);
    }

    /** The line under the step's name: what it does, or (non-null) why it cannot run now. */
    void setNote(String why) {
        sub.setText(why == null || why.isEmpty() ? about : why);
    }

    /** The step's answer in one color; a span inside it (a fault beside a pass) keeps its own. */
    void setAnswer(CharSequence s, int color) {
        answer.setVisibility(s == null || s.length() == 0 ? GONE : VISIBLE);
        answer.setText(s);
        answer.setTextColor(color);
    }

    /** The "Report" link beside the answer; null hides it. */
    void setReport(String label, View.OnClickListener click) {
        report.setVisibility(label == null ? GONE : VISIBLE);
        report.setText(label == null ? "" : label);
        report.setOnClickListener(click);
    }

    /** The confirmation in place of a dialog: what the step does, its own yes, and Cancel. */
    void showConfirm(String message, String yes, Runnable onYes) {
        confirmText.setText(message);
        confirmYes.setText(yes);
        confirmYes.setOnClickListener(v -> {
            hideConfirm();
            onYes.run();
        });
        confirm.setVisibility(VISIBLE);
        button.setVisibility(GONE);
        // (the last step's confirmation opens below the lower screen's edge: scroll it into view once it is laid out)
        confirm.post(() -> confirm.requestRectangleOnScreen(new Rect(0, 0, confirm.getWidth(), confirm.getHeight()), false));
    }

    void hideConfirm() {
        confirm.setVisibility(GONE);
        button.setVisibility(VISIBLE);
    }

    boolean confirming() {
        return confirm.getVisibility() == VISIBLE;
    }

    /** The step's lines; at most `lines` of them from the end, with a link to all (0: none shown). */
    void setLog(String text, int lines) {
        logText = text == null ? "" : text;
        shown = lines;
        render();
    }

    private void render() {
        String[] lines = logText.split("\n", -1);
        boolean empty = logText.trim().isEmpty() || shown == 0;
        log.setVisibility(empty ? GONE : VISIBLE);
        if (empty) {
            more.setVisibility(GONE);
            return;
        }
        if (lines.length <= shown || all) {
            log.setText(logText);
        } else {
            StringBuilder s = new StringBuilder();
            for (int i = lines.length - shown; i < lines.length; i++) {
                s.append(lines[i]).append(i + 1 < lines.length ? "\n" : "");
            }
            log.setText(s);
        }
        boolean longer = lines.length > shown && shown > 1;
        more.setVisibility(longer ? VISIBLE : GONE);
        more.setText(all ? "Last lines only" : "All " + lines.length + " lines");
    }
}
