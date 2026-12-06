package thornpu.app;

import android.content.Context;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

/** The Thor's state at a glance: the app's name, one chip for the NPU, one line of facts, and a line for each thing that needs the owner. */
final class HeaderView extends LinearLayout {
    private final TextView chip, facts;
    private final LinearLayout problems;

    HeaderView(Context c, View.OnClickListener refresh) {
        super(c);
        setOrientation(VERTICAL);
        LinearLayout top = Ui.row(c);
        top.addView(Ui.text(c, "Thor NPU Kit", 20, Ui.TEXT, true), Ui.gapRight(c, 12));
        chip = Ui.chip(c, "Reading...", Ui.DIM);
        top.addView(chip);
        top.addView(new View(c), Ui.weight(1));
        top.addView(Ui.link(c, "Refresh", refresh));
        addView(top);
        facts = Ui.text(c, "", 13, Ui.DIM, false);
        addView(facts);
        problems = Ui.column(c);
        addView(problems);
    }

    void set(String chipText, int chipColor, String factLine) {
        Ui.recolor(chip, chipText, chipColor);
        facts.setText(factLine);
        facts.setVisibility(factLine == null || factLine.isEmpty() ? GONE : VISIBLE);
        problems.removeAllViews();
    }

    void problem(String text, int color) {
        TextView t = Ui.text(getContext(), text, 13, color, false);
        t.setPadding(0, Ui.dp(getContext(), 4), 0, 0);
        problems.addView(t);
    }
}
