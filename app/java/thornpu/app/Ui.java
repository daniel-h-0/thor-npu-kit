package thornpu.app;

import android.content.Context;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

/** The app's few building blocks, made in code (no layout files). */
final class Ui {
    static final int BACKGROUND = 0xFF111317;
    static final int CARD = 0xFF1B1E24;
    static final int LINE = 0xFF2A2E36;
    static final int TEXT = 0xFFE8EAED;
    static final int DIM = 0xFF9AA0A6;
    static final int GOOD = 0xFF5BD68B;
    static final int WARN = 0xFFF2B84B;
    static final int BAD = 0xFFF26B6B;
    static final int INFO = 0xFF6BB7F2;
    static final int ACCENT = 0xFF3D7BD9;

    private Ui() {}

    static int dp(Context c, float v) {
        return Math.round(v * c.getResources().getDisplayMetrics().density);
    }

    static TextView text(Context c, CharSequence s, float sp, int color, boolean bold) {
        TextView t = new TextView(c);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        if (bold) {
            t.setTypeface(Typeface.DEFAULT_BOLD);
        }
        t.setLineSpacing(0, 1.15f);
        return t;
    }

    static TextView mono(Context c, CharSequence s) {
        TextView t = text(c, s, 12, DIM, false);
        t.setTypeface(Typeface.MONOSPACE);
        t.setTextIsSelectable(true);
        return t;
    }

    static LinearLayout column(Context c) {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.VERTICAL);
        return l;
    }

    static LinearLayout row(Context c) {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.HORIZONTAL);
        l.setGravity(Gravity.CENTER_VERTICAL);
        return l;
    }

    /** A card: a rounded panel with a title. Returns the card; add views to it. */
    static LinearLayout card(Context c, String title) {
        LinearLayout l = column(c);
        GradientDrawable g = new GradientDrawable();
        g.setColor(CARD);
        g.setCornerRadius(dp(c, 14));
        l.setBackground(g);
        int p = dp(c, 18);
        l.setPadding(p, p, p, p);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(c, 14);
        l.setLayoutParams(lp);
        if (title != null) {
            TextView t = text(c, title, 19, TEXT, true);
            t.setPadding(0, 0, 0, dp(c, 8));
            l.addView(t);
        }
        return l;
    }

    static Button button(Context c, String label, View.OnClickListener click) {
        Button b = new Button(c);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(15);
        b.setOnClickListener(click);
        return b;
    }

    /** A small round dot of a color, for a state. */
    static View dot(Context c, int color) {
        View v = new View(c);
        GradientDrawable g = new GradientDrawable();
        g.setShape(GradientDrawable.OVAL);
        g.setColor(color);
        v.setBackground(g);
        int s = dp(c, 10);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(s, s);
        lp.rightMargin = dp(c, 10);
        v.setLayoutParams(lp);
        return v;
    }

    /** A label in a rounded box of a color. */
    static TextView chip(Context c, String s, int color) {
        TextView t = text(c, s, 13, color, true);
        GradientDrawable g = new GradientDrawable();
        g.setColor(0x00000000);
        g.setStroke(dp(c, 1.5f), color);
        g.setCornerRadius(dp(c, 20));
        t.setBackground(g);
        t.setPadding(dp(c, 10), dp(c, 3), dp(c, 10), dp(c, 3));
        return t;
    }

    static void recolor(TextView chip, String s, int color) {
        chip.setText(s);
        chip.setTextColor(color);
        GradientDrawable g = (GradientDrawable) chip.getBackground();
        g.setStroke(dp(chip.getContext(), 1.5f), color);
    }

    static View gap(Context c, float heightDp) {
        View v = new View(c);
        v.setLayoutParams(new LinearLayout.LayoutParams(1, dp(c, heightDp)));
        return v;
    }

    static LinearLayout.LayoutParams weight(float w) {
        return new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, w);
    }
}
