package thornpu.app;

import android.content.Context;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

/** One step of the unlock on screen: what it does, its button, its state, the lines it prints while it runs, and its answer. */
final class StepView extends LinearLayout {
    private static final int SHOWN = 12;
    final String step;
    final Button button;
    final LinearLayout extra;
    private final TextView state, note, answer, log, more;
    private String logText = "";
    private boolean all;

    StepView(Context c, int number, String step, String title, String about, String label, View.OnClickListener click) {
        super(c);
        this.step = step;
        setOrientation(VERTICAL);
        setPadding(0, Ui.dp(c, 10), 0, Ui.dp(c, 14));

        LinearLayout head = Ui.row(c);
        TextView n = Ui.text(c, number + ".", 17, Ui.DIM, true);
        n.setPadding(0, 0, Ui.dp(c, 8), 0);
        head.addView(n);
        head.addView(Ui.text(c, title, 17, Ui.TEXT, true), Ui.weight(1));
        state = Ui.chip(c, "not run", Ui.DIM);
        head.addView(state);
        addView(head);

        TextView a = Ui.text(c, about, 14, Ui.DIM, false);
        a.setPadding(0, Ui.dp(c, 4), 0, Ui.dp(c, 6));
        addView(a);
        extra = Ui.column(c);
        addView(extra);

        LinearLayout buttons = Ui.row(c);
        button = Ui.button(c, label, click);
        buttons.addView(button);
        note = Ui.text(c, "", 13, Ui.DIM, false);
        note.setPadding(Ui.dp(c, 12), 0, 0, 0);
        buttons.addView(note, Ui.weight(1));
        addView(buttons);

        answer = Ui.text(c, "", 15, Ui.TEXT, true);
        answer.setPadding(0, Ui.dp(c, 6), 0, 0);
        answer.setVisibility(GONE);
        addView(answer);
        log = Ui.mono(c, "");
        log.setPadding(Ui.dp(c, 10), Ui.dp(c, 8), Ui.dp(c, 10), Ui.dp(c, 8));
        log.setBackgroundColor(0xFF14161A);
        log.setVisibility(GONE);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT);
        lp.topMargin = Ui.dp(c, 8);
        addView(log, lp);
        more = Ui.text(c, "", 13, Ui.INFO, false);
        more.setPadding(0, Ui.dp(c, 4), 0, 0);
        more.setVisibility(GONE);
        more.setOnClickListener(v -> {
            all = !all;
            render();
        });
        addView(more);
    }

    void setState(String s, int color) {
        Ui.recolor(state, s, color);
    }

    void setNote(String s) {
        note.setText(s);
    }

    void setAnswer(String s, int color) {
        answer.setVisibility(s == null || s.isEmpty() ? GONE : VISIBLE);
        answer.setText(s);
        answer.setTextColor(color);
    }

    void setLog(String text) {
        logText = text == null ? "" : text;
        render();
    }

    private void render() {
        String[] lines = logText.split("\n", -1);
        boolean empty = logText.trim().isEmpty();
        log.setVisibility(empty ? GONE : VISIBLE);
        if (empty) {
            more.setVisibility(GONE);
            return;
        }
        if (lines.length <= SHOWN || all) {
            log.setText(logText);
        } else {
            StringBuilder s = new StringBuilder();
            for (int i = lines.length - SHOWN; i < lines.length; i++) {
                s.append(lines[i]).append(i + 1 < lines.length ? "\n" : "");
            }
            log.setText(s);
        }
        more.setVisibility(lines.length > SHOWN ? VISIBLE : GONE);
        more.setText(all ? "Show the last lines only" : "Show all " + lines.length + " lines");
    }
}
