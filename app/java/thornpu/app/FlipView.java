package thornpu.app;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.view.View;

/**
 * The self-test's three pictures played as a flip-book: the real frame, the frame the NPU made, the next real frame, and back. With the NPU's frame
 * left out, each real frame is simply held twice as long, so both ways take the same time and only the picture in between differs.
 * A playback of pictures the NPU made during the test, not a live view.
 */
final class FlipView extends View {
    static final String[] NAME = {"real frame", "made by the NPU", "next real frame"};
    private static final int[] WITH = {0, 1, 2, 1};
    private static final int[] WITHOUT = {0, 0, 2, 2};
    private Bitmap[] pics;
    private boolean withNpu = true, playing = true;
    private int perSecond = 4, tick;
    private final Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final Paint label = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint box = new Paint();
    private final Runnable next = new Runnable() {
        @Override
        public void run() {
            tick++;
            invalidate();
            schedule();
        }
    };

    FlipView(Context c) {
        super(c);
        label.setTextSize(Ui.dp(c, 14));
        label.setColor(Ui.TEXT);
        label.setFakeBoldText(true);
        box.setColor(0xB0000000);
        setFocusable(true);
    }

    void set(Bitmap[] pictures) {
        pics = pictures;
        tick = 0;
        invalidate();
        schedule();
    }

    boolean withNpu() {
        return withNpu;
    }

    void setWithNpu(boolean w) {
        withNpu = w;
        invalidate();
    }

    boolean playing() {
        return playing;
    }

    void setPlaying(boolean p) {
        playing = p;
        schedule();
    }

    int perSecond() {
        return perSecond;
    }

    void setPerSecond(int n) {
        perSecond = n;
        schedule();
    }

    /** Which of the three pictures shows now (0, 1, 2). */
    int current() {
        return (withNpu ? WITH : WITHOUT)[tick % 4];
    }

    /** One step on, by hand (while paused). */
    void step() {
        tick++;
        invalidate();
    }

    private void schedule() {
        removeCallbacks(next);
        if (playing && pics != null && isAttachedToWindow() && getWindowVisibility() == VISIBLE) {
            postDelayed(next, 1000 / perSecond);
        }
    }

    /** No ticking while the app is out of sight. */
    @Override
    protected void onWindowVisibilityChanged(int visibility) {
        super.onWindowVisibilityChanged(visibility);
        schedule();
    }

    @Override
    protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        schedule();
    }

    @Override
    protected void onDetachedFromWindow() {
        removeCallbacks(next);
        super.onDetachedFromWindow();
    }

    @Override
    protected void onMeasure(int w, int h) {
        int width = MeasureSpec.getSize(w);
        setMeasuredDimension(width, width * 9 / 16);
    }

    @Override
    protected void onDraw(Canvas canvas) {
        canvas.drawColor(0xFF000000);
        if (pics == null) {
            return;
        }
        int k = current();
        Bitmap b = pics[k];
        canvas.drawBitmap(b, new Rect(0, 0, b.getWidth(), b.getHeight()), new RectF(0, 0, getWidth(), getHeight()), paint);
        String s = NAME[k];
        float pad = Ui.dp(getContext(), 8);
        float tw = label.measureText(s);
        float th = label.getTextSize();
        canvas.drawRect(pad, pad, pad * 3 + tw, pad * 3 + th, box);
        label.setColor(k == 1 ? Ui.INFO : Ui.TEXT);
        canvas.drawText(s, pad * 2, pad * 2 + th * 0.85f, label);
    }
}
