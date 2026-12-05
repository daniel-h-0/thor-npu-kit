package thornpu.app;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.View;
import java.util.List;

/**
 * The tensor unit's faulty places, drawn: each output channel of the test's three layers as a block of 8x8 lanes (the unit computes in 8x8 blocks),
 * sixteen channels to a row. A lane that gave wrong values is red. The first row of each layer is channels 1 to 16, the width up to which the unit
 * was exact; the second row is channels 17 to 32.
 */
final class SiliconView extends View {
    private static final int PER_ROW = 16;
    private int channels, layers = 3;
    private List<Report.Place> places;
    private final Paint fill = new Paint();
    private final Paint text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private int cell, label, head;

    SiliconView(Context c) {
        super(c);
        text.setColor(Ui.DIM);
        text.setTextSize(Ui.dp(c, 12));
    }

    void set(Report.TensorRun run) {
        channels = run.channels;
        places = run.places;
        int top = 0;
        for (Report.Place p : places) {
            top = Math.max(top, p.layer);
        }
        layers = Math.max(3, top);
        requestLayout();
        invalidate();
    }

    private int rows() {
        return (channels + PER_ROW - 1) / PER_ROW;
    }

    @Override
    protected void onMeasure(int w, int h) {
        int width = MeasureSpec.getSize(w);
        label = Ui.dp(getContext(), 52);
        head = Ui.dp(getContext(), 22);
        cell = Math.max(2, (width - label) / (PER_ROW * 10));   // a block is 8 cells and a gap of 2
        int block = cell * 10;
        setMeasuredDimension(width, layers * (head + rows() * block) + Ui.dp(getContext(), 4));
    }

    private boolean faulty(int layer, int ch, int x, int y) {
        for (Report.Place p : places) {
            if (p.layer == layer && p.channel == ch && p.column == x && p.row == y) {
                return true;
            }
        }
        return false;
    }

    @Override
    protected void onDraw(Canvas canvas) {
        if (places == null || channels == 0) {
            return;
        }
        int block = cell * 10, y0 = 0;
        for (int l = 1; l <= layers; l++) {
            text.setColor(Ui.TEXT);
            canvas.drawText("Layer " + l, 0, y0 + head * 0.7f, text);
            y0 += head;
            for (int r = 0; r < rows(); r++) {
                text.setColor(Ui.DIM);
                int first = r * PER_ROW + 1, last = Math.min(channels, (r + 1) * PER_ROW);
                canvas.drawText(first + "-" + last, 0, y0 + cell * 5, text);
                for (int k = 0; k < PER_ROW; k++) {
                    int ch = r * PER_ROW + k;
                    if (ch >= channels) {
                        break;
                    }
                    int bx = label + k * block;
                    for (int x = 0; x < 8; x++) {
                        for (int y = 0; y < 8; y++) {
                            boolean bad = faulty(l, ch, x, y);
                            fill.setColor(bad ? Ui.BAD : (ch < PER_ROW ? 0xFF2E5A3E : 0xFF353A43));
                            int px = bx + x * cell, py = y0 + y * cell;
                            canvas.drawRect(px, py, px + cell - (cell > 3 ? 1 : 0), py + cell - (cell > 3 ? 1 : 0), fill);
                        }
                    }
                }
                y0 += block;
            }
        }
    }
}
