package thornpu.app;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.View;

/** How much of a frame's time the NPU took: the bar is the mean, the tick the longest, the track the whole frame's time. */
final class BarView extends View {
    private double ms, longest, budget;
    private int color = Ui.GOOD;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);

    BarView(Context c) {
        super(c);
    }

    void set(double ms, double longest, double budget, int color) {
        this.ms = ms;
        this.longest = longest;
        this.budget = budget;
        this.color = color;
        invalidate();
    }

    @Override
    protected void onMeasure(int w, int h) {
        setMeasuredDimension(MeasureSpec.getSize(w), Ui.dp(getContext(), 14));
    }

    @Override
    protected void onDraw(Canvas canvas) {
        float w = getWidth(), h = getHeight(), r = h / 2;
        paint.setColor(Ui.LINE);
        canvas.drawRoundRect(0, 0, w, h, r, r, paint);
        if (budget <= 0) {
            return;
        }
        paint.setColor(color);
        canvas.drawRoundRect(0, 0, (float) Math.min(1, ms / budget) * w, h, r, r, paint);
        paint.setColor(Ui.TEXT);
        float x = (float) Math.min(1, longest / budget) * w;
        canvas.drawRect(x - Ui.dp(getContext(), 1.5f), 0, x + Ui.dp(getContext(), 1.5f), h, paint);
    }
}
