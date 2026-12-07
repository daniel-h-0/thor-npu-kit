package thornpu.app;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.util.function.IntConsumer;

/** The app's few building blocks, made in code (no layout files). Every view is made with the context of the window it is shown in. */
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
    static final int LOG = 0xFF14161A;

    private Ui() {}

    static int dp(Context c, float v) {
        return Math.round(v * c.getResources().getDisplayMetrics().density);
    }

    /** The window's width in dp, for choosing one column or two. */
    static int widthDp(Context c) {
        return c.getResources().getConfiguration().screenWidthDp;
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

    /** A box of mono text on the log color, for the lines a step prints. */
    static TextView logBox(Context c) {
        TextView t = mono(c, "");
        t.setTextIsSelectable(false);
        t.setPadding(dp(c, 10), dp(c, 8), dp(c, 10), dp(c, 8));
        GradientDrawable g = new GradientDrawable();
        g.setColor(LOG);
        g.setCornerRadius(dp(c, 8));
        t.setBackground(g);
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

    /** A card: a rounded panel. With a title, a row of the title and a chip (returned by chipOf) heads it. */
    static LinearLayout card(Context c, String title) {
        LinearLayout l = column(c);
        GradientDrawable g = new GradientDrawable();
        g.setColor(CARD);
        g.setCornerRadius(dp(c, 14));
        l.setBackground(g);
        int p = dp(c, 16);
        l.setPadding(p, p, p, p);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(c, 12);
        l.setLayoutParams(lp);
        if (title != null) {
            LinearLayout head = row(c);
            head.addView(text(c, title, 17, TEXT, true), weight(1));
            TextView chip = chip(c, "", DIM);
            chip.setVisibility(View.GONE);
            chip.setTag("chip");
            head.addView(chip);
            head.setPadding(0, 0, 0, dp(c, 8));
            l.addView(head);
        }
        return l;
    }

    /** The chip in a card's title row. */
    static TextView chipOf(LinearLayout card) {
        return (TextView) card.findViewWithTag("chip");
    }

    /** A button that fades when it is switched off. */
    static final class Btn extends Button {
        Btn(Context c) {
            super(c, null, 0, 0);
        }

        @Override
        public void setEnabled(boolean enabled) {
            super.setEnabled(enabled);
            setAlpha(enabled ? 1f : 0.38f);
        }
    }

    private static Button styled(Context c, String label, View.OnClickListener click, int fill, int stroke, int textColor) {
        Btn b = new Btn(c);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(14);
        b.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        b.setTextColor(textColor);
        b.setGravity(Gravity.CENTER);
        b.setMinHeight(dp(c, 40));
        b.setMinimumHeight(dp(c, 40));
        b.setMinWidth(dp(c, 64));
        b.setMinimumWidth(dp(c, 64));
        b.setPadding(dp(c, 16), dp(c, 8), dp(c, 16), dp(c, 8));
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(fill);
        if (stroke != 0) {
            shape.setStroke(dp(c, 1), stroke);
        }
        shape.setCornerRadius(dp(c, 20));
        GradientDrawable mask = new GradientDrawable();
        mask.setColor(0xFFFFFFFF);
        mask.setCornerRadius(dp(c, 20));
        b.setBackground(new RippleDrawable(ColorStateList.valueOf(0x40FFFFFF), shape, mask));
        b.setOnClickListener(click);
        return b;
    }

    /** The one main action of a place: filled. */
    static Button primary(Context c, String label, View.OnClickListener click) {
        return styled(c, label, click, ACCENT, 0, 0xFFFFFFFF);
    }

    /** Any other action: outlined. */
    static Button secondary(Context c, String label, View.OnClickListener click) {
        return styled(c, label, click, 0x00000000, 0xFF4A505A, TEXT);
    }

    /** A small action in running text. */
    static TextView link(Context c, String label, View.OnClickListener click) {
        TextView t = text(c, label, 14, INFO, false);
        t.setPadding(dp(c, 8), dp(c, 6), dp(c, 8), dp(c, 6));
        t.setOnClickListener(click);
        return t;
    }

    /** A label in a rounded box of a color. */
    static TextView chip(Context c, String s, int color) {
        TextView t = text(c, s, 12, color, true);
        GradientDrawable g = new GradientDrawable();
        g.setColor(0x00000000);
        g.setStroke(dp(c, 1.5f), color);
        g.setCornerRadius(dp(c, 20));
        t.setBackground(g);
        t.setPadding(dp(c, 10), dp(c, 2), dp(c, 10), dp(c, 2));
        return t;
    }

    static void recolor(TextView chip, String s, int color) {
        chip.setVisibility(s == null || s.isEmpty() ? View.GONE : View.VISIBLE);
        chip.setText(s);
        chip.setTextColor(color);
        GradientDrawable g = (GradientDrawable) chip.getBackground();
        g.setStroke(dp(chip.getContext(), 1.5f), color);
    }

    static LinearLayout.LayoutParams weight(float w) {
        return new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, w);
    }

    /**
     * Empty room that pushes the rest of a row to its end. Its height is 0: a plain View asked to wrap its content takes all the height it is
     * offered, and in 0.2.0 that made the header row as tall as the screen and left the results none.
     */
    static void spacer(LinearLayout row) {
        row.addView(new View(row.getContext()), new LinearLayout.LayoutParams(0, 0, 1));
    }

    static LinearLayout.LayoutParams wide() {
        return new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
    }

    static LinearLayout.LayoutParams wide(Context c, float topDp) {
        LinearLayout.LayoutParams lp = wide();
        lp.topMargin = dp(c, topDp);
        return lp;
    }

    static LinearLayout.LayoutParams gapRight(Context c, float dpRight) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.rightMargin = dp(c, dpRight);
        return lp;
    }

    /** A small rounded option, filled when it is on (setPill). */
    static TextView pill(Context c, String label) {
        TextView t = text(c, label, 13, TEXT, true);
        t.setGravity(Gravity.CENTER);
        t.setPadding(dp(c, 12), dp(c, 6), dp(c, 12), dp(c, 6));
        t.setMinWidth(dp(c, 40));
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(c, 16));
        t.setBackground(g);
        setPill(t, false);
        return t;
    }

    static void setPill(TextView t, boolean on) {
        GradientDrawable g = (GradientDrawable) t.getBackground();
        g.setColor(on ? ACCENT : 0x00000000);
        g.setStroke(dp(t.getContext(), 1), on ? ACCENT : 0xFF4A505A);
        t.setTextColor(on ? 0xFFFFFFFF : TEXT);
    }

    /** One of a few options, as a row of pills: the chosen one filled. Options can be switched off (faded, not chosen by a tap). */
    static final class Choice extends LinearLayout {
        private final TextView[] pills;
        private final boolean[] off;
        private final IntConsumer chosen;
        private int selected = -1;

        Choice(Context c, String[] labels, IntConsumer chosen) {
            this(c, labels, null, chosen);
        }

        /** rows: each label's row, from 0 and in order (for more choices than one row holds); null: one row. */
        Choice(Context c, String[] labels, int[] rows, IntConsumer chosen) {
            super(c);
            this.chosen = chosen;
            boolean stacked = rows != null && rows.length == labels.length && rows.length > 0 && rows[rows.length - 1] > 0;
            setOrientation(stacked ? VERTICAL : HORIZONTAL);
            setGravity(Gravity.CENTER_VERTICAL);
            pills = new TextView[labels.length];
            off = new boolean[labels.length];
            LinearLayout line = this;
            for (int i = 0; i < labels.length; i++) {
                final int k = i;
                if (stacked && (i == 0 || rows[i] != rows[i - 1])) {
                    line = row(c);
                    LayoutParams lp = new LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT);
                    lp.topMargin = i == 0 ? 0 : dp(c, 6);
                    addView(line, lp);
                }
                pills[i] = pill(c, labels[i]);
                pills[i].setOnClickListener(v -> {
                    if (!off[k] && isEnabled()) {
                        select(k, true);
                    }
                });
                line.addView(pills[i], gapRight(c, 6));
            }
        }

        int selected() {
            return selected;
        }

        void select(int k, boolean tell) {
            if (k == selected) {
                return;
            }
            selected = k;
            for (int i = 0; i < pills.length; i++) {
                setPill(pills[i], i == k);
            }
            if (tell) {
                chosen.accept(k);
            }
        }

        void allow(int k, boolean on) {
            off[k] = !on;
            pills[k].setAlpha(on && isEnabled() ? 1f : 0.38f);
        }

        @Override
        public void setEnabled(boolean enabled) {
            super.setEnabled(enabled);
            for (int i = 0; i < pills.length; i++) {
                pills[i].setAlpha(enabled && !off[i] ? 1f : 0.38f);
            }
        }
    }

    /** A row of tabs: the chosen one bright and underlined. */
    static final class Tabs extends LinearLayout {
        private final TextView[] names;
        private final View[] lines;
        private final IntConsumer chosen;
        private int selected = -1;

        Tabs(Context c, String[] labels, IntConsumer chosen) {
            super(c);
            this.chosen = chosen;
            setOrientation(HORIZONTAL);
            names = new TextView[labels.length];
            lines = new View[labels.length];
            for (int i = 0; i < labels.length; i++) {
                final int k = i;
                LinearLayout col = column(c);
                col.setGravity(Gravity.CENTER_HORIZONTAL);
                TextView t = text(c, labels[i], 15, DIM, true);
                t.setPadding(dp(c, 14), dp(c, 8), dp(c, 14), dp(c, 6));
                // The label wraps its text, so the column (and the underline across it) is as wide as the label; with a column's default
                // (match the parent) the first tab took the whole row and squeezed the second into a column one letter wide.
                col.addView(t, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT));
                View line = new View(c);
                line.setBackgroundColor(ACCENT);
                col.addView(line, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(c, 2)));
                col.setOnClickListener(v -> select(k, true));
                names[i] = t;
                lines[i] = line;
                addView(col, gapRight(c, 8));
            }
        }

        int selected() {
            return selected;
        }

        void select(int k, boolean tell) {
            if (k == selected) {
                return;
            }
            selected = k;
            for (int i = 0; i < names.length; i++) {
                names[i].setTextColor(i == k ? TEXT : DIM);
                lines[i].setVisibility(i == k ? VISIBLE : INVISIBLE);
            }
            if (tell) {
                chosen.accept(k);
            }
        }
    }
}
