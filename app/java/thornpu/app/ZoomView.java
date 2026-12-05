package thornpu.app;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.view.GestureDetector;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.View;

/**
 * One picture, to look at closely: pinch to zoom, drag to move, double-tap to zoom in or back out. Switching the picture keeps the zoom and the place,
 * so the real frames and the NPU's frame can be compared at exactly the same spot. Zoomed in, pixels are drawn as pixels.
 */
final class ZoomView extends View {
    private Bitmap bitmap;
    private final Matrix matrix = new Matrix();
    private final float[] values = new float[9];
    private float fit = 1;
    private boolean placed;
    private final Paint smooth = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final Paint sharp = new Paint();
    private final ScaleGestureDetector scale;
    private final GestureDetector gesture;

    ZoomView(Context c) {
        super(c);
        scale = new ScaleGestureDetector(c, new ScaleGestureDetector.SimpleOnScaleGestureListener() {
            @Override
            public boolean onScale(ScaleGestureDetector d) {
                zoomBy(d.getScaleFactor(), d.getFocusX(), d.getFocusY());
                return true;
            }
        });
        gesture = new GestureDetector(c, new GestureDetector.SimpleOnGestureListener() {
            @Override
            public boolean onScroll(MotionEvent a, MotionEvent b, float dx, float dy) {
                matrix.postTranslate(-dx, -dy);
                keepInside();
                invalidate();
                return true;
            }

            @Override
            public boolean onDoubleTap(MotionEvent e) {
                if (current() > fit * 1.5f) {
                    reset();
                } else {
                    zoomBy(4, e.getX(), e.getY());
                }
                return true;
            }
        });
    }

    void setBitmap(Bitmap b) {
        bitmap = b;
        if (!placed) {
            reset();
        }
        invalidate();
    }

    private float current() {
        matrix.getValues(values);
        return values[Matrix.MSCALE_X];
    }

    private void zoomBy(float f, float x, float y) {
        float s = current();
        float to = Math.max(fit, Math.min(fit * 16, s * f));
        matrix.postScale(to / s, to / s, x, y);
        keepInside();
        invalidate();
    }

    private void reset() {
        if (bitmap == null || getWidth() == 0) {
            return;
        }
        fit = Math.min((float) getWidth() / bitmap.getWidth(), (float) getHeight() / bitmap.getHeight());
        matrix.setScale(fit, fit);
        matrix.postTranslate((getWidth() - bitmap.getWidth() * fit) / 2, (getHeight() - bitmap.getHeight() * fit) / 2);
        placed = true;
        invalidate();
    }

    /** Keeps the picture from being dragged away: centred while smaller than the view, its edges outside the view's while larger. */
    private void keepInside() {
        if (bitmap == null) {
            return;
        }
        matrix.getValues(values);
        float s = values[Matrix.MSCALE_X], w = bitmap.getWidth() * s, h = bitmap.getHeight() * s;
        float x = values[Matrix.MTRANS_X], y = values[Matrix.MTRANS_Y];
        float nx = w <= getWidth() ? (getWidth() - w) / 2 : Math.min(0, Math.max(getWidth() - w, x));
        float ny = h <= getHeight() ? (getHeight() - h) / 2 : Math.min(0, Math.max(getHeight() - h, y));
        matrix.postTranslate(nx - x, ny - y);
    }

    @Override
    protected void onSizeChanged(int w, int h, int ow, int oh) {
        super.onSizeChanged(w, h, ow, oh);
        placed = false;
        reset();
    }

    @Override
    public boolean onTouchEvent(MotionEvent e) {
        scale.onTouchEvent(e);
        gesture.onTouchEvent(e);
        return true;
    }

    @Override
    protected void onDraw(Canvas canvas) {
        canvas.drawColor(0xFF000000);
        if (bitmap != null) {
            canvas.drawBitmap(bitmap, matrix, current() >= 2 ? sharp : smooth);
        }
    }
}
