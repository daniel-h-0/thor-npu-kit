package thornpu.app;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.pdf.PdfRenderer;
import android.os.ParcelFileDescriptor;
import android.view.View;
import android.view.ViewParent;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;

/**
 * Settings' Licences screen, from the APK alone (assets/licenses: the list tools/licences.py wrote for this build, NOTICE.txt and the licence
 * texts): every part of the app with its licence, holder, source and changes, and each text, opened here. A PDF is shown a page at a time.
 */
final class LicencesView extends LinearLayout {
    private static final int LINES = 120;   // lines of a text to one view: no single huge text view
    private final Runnable back;
    private final LinearLayout list, reader;
    private PdfRenderer pdf;
    private ParcelFileDescriptor pdfFile;
    private File pdfCopy;
    private Bitmap shown;
    private ImageView pageView;
    private TextView pageLabel;
    private Button prev, next;
    private int page;

    /** back: what Back does (Settings shows itself again). */
    LicencesView(Context c, Runnable back) {
        super(c);
        setOrientation(VERTICAL);
        this.back = back;
        list = Ui.column(c);
        reader = Ui.column(c);
        reader.setVisibility(GONE);
        addView(list);
        addView(reader);
        fillList();
    }

    private String asset(String name) throws IOException {
        try (InputStream in = getContext().getAssets().open(Licences.FOLDER + name)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] b = new byte[65536];
            int n;
            while ((n = in.read(b)) > 0) {
                out.write(b, 0, n);
            }
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        }
    }

    private LinearLayout head(String title, String backLabel, View.OnClickListener click) {
        Context c = getContext();
        LinearLayout row = Ui.row(c);
        row.setPadding(0, Ui.dp(c, 12), 0, 0);
        row.addView(Ui.text(c, title, 17, Ui.TEXT, true), Ui.weight(1));
        row.addView(Ui.secondary(c, backLabel, click));
        return row;
    }

    private void fillList() {
        Context c = getContext();
        list.addView(head("Licences", "Back", v -> back.run()));
        Licences l;
        try {
            l = Licences.parse(asset("index"));
        } catch (IOException | RuntimeException e) {
            list.addView(Ui.text(c, "The app's list of its parts could not be read (" + e.getMessage() + ").", 13, Ui.BAD, false), Ui.wide(c, 12));
            return;
        }
        LinearLayout top = Ui.card(c, null);
        top.addView(Ui.text(c, "Thor NPU Kit " + l.kit.get("version") + " is made of " + l.parts.size() + " parts. Each one's licence text "
                + "opens here, from the app itself: nothing goes online.", 14, Ui.TEXT, false));
        TextView source = Ui.text(c, "Source. " + l.kit.get("source"), 13, Ui.DIM, false);
        source.setPadding(0, Ui.dp(c, 8), 0, 0);
        top.addView(source);
        if (l.kit.get("permission") != null) {
            TextView permission = Ui.text(c, l.kit.get("permission"), 13, Ui.DIM, false);
            permission.setPadding(0, Ui.dp(c, 8), 0, 0);
            top.addView(permission);
        }
        if (l.kit.get("note") != null) {
            TextView note = Ui.text(c, "Built with. " + l.kit.get("note"), 12, Ui.DIM, false);
            note.setPadding(0, Ui.dp(c, 8), 0, 0);
            top.addView(note);
        }
        LinearLayout row = Ui.row(c);
        row.setPadding(0, Ui.dp(c, 8), 0, 0);
        row.addView(Ui.secondary(c, Licences.NOTICE, v -> open(Licences.NOTICE)));
        top.addView(row);
        list.addView(top);
        int k = 0;
        for (Licences.Part p : l.parts) {
            LinearLayout card = Ui.card(c, ++k + ". " + p.name);
            card.addView(Ui.text(c, p.declared() ? p.licence : "Licence not yet declared", 14, p.declared() ? Ui.TEXT : Ui.WARN, true));
            card.addView(line(c, "Holder", p.holder));
            card.addView(line(c, "Files", p.files));
            card.addView(line(c, "Source", p.source));
            card.addView(line(c, "Changes", p.changes));
            if (p.note != null) {
                card.addView(line(c, "Note", p.note));
            }
            if (!p.texts.isEmpty()) {
                LinearLayout texts = Ui.row(c);
                texts.setPadding(0, Ui.dp(c, 8), 0, 0);
                for (String t : p.texts) {
                    texts.addView(Ui.secondary(c, t, v -> open(t)), Ui.gapRight(c, 8));
                }
                card.addView(texts);
            }
            list.addView(card);
        }
    }

    private static TextView line(Context c, String label, String value) {
        TextView t = Ui.text(c, label + ": " + value, 13, Ui.DIM, false);
        t.setPadding(0, Ui.dp(c, 4), 0, 0);
        return t;
    }

    /** One text, in place of the list. */
    private void open(String name) {
        Context c = getContext();
        list.setVisibility(GONE);
        reader.removeAllViews();
        reader.setVisibility(VISIBLE);
        reader.addView(head(name, "Back to the list", v -> close()));
        try {
            if (name.endsWith(".pdf")) {
                openPdf(name);
            } else {
                String[] lines = asset(name).split("\n", -1);
                for (int i = 0; i < lines.length; i += LINES) {
                    StringBuilder s = new StringBuilder();
                    for (int j = i; j < Math.min(lines.length, i + LINES); j++) {
                        s.append(j > i ? "\n" : "").append(lines[j]);
                    }
                    TextView t = Ui.mono(c, s);
                    t.setTextIsSelectable(false);
                    t.setTextColor(Ui.TEXT);
                    reader.addView(t, Ui.wide(c, i == 0 ? 12 : 0));
                }
            }
        } catch (IOException | RuntimeException e) {
            reader.addView(Ui.text(c, name + " could not be opened (" + e.getMessage() + ").", 13, Ui.BAD, false), Ui.wide(c, 12));
        }
        toTop();
    }

    private void openPdf(String name) throws IOException {
        Context c = getContext();
        pdfCopy = new File(c.getCacheDir(), "licence-" + name);   // (PdfRenderer reads a file it can seek in, not a compressed asset)
        try (InputStream in = c.getAssets().open(Licences.FOLDER + name); OutputStream out = new FileOutputStream(pdfCopy)) {
            byte[] b = new byte[65536];
            int n;
            while ((n = in.read(b)) > 0) {
                out.write(b, 0, n);
            }
        }
        pdfFile = ParcelFileDescriptor.open(pdfCopy, ParcelFileDescriptor.MODE_READ_ONLY);
        pdf = new PdfRenderer(pdfFile);
        LinearLayout bar = Ui.row(c);
        bar.setPadding(0, Ui.dp(c, 12), 0, 0);
        prev = Ui.secondary(c, "Previous page", v -> showPage(page - 1));
        next = Ui.secondary(c, "Next page", v -> showPage(page + 1));
        pageLabel = Ui.text(c, "", 13, Ui.DIM, false);
        bar.addView(prev, Ui.gapRight(c, 8));
        bar.addView(next, Ui.gapRight(c, 12));
        bar.addView(pageLabel, Ui.weight(1));
        reader.addView(bar);
        pageView = new ImageView(c);
        pageView.setAdjustViewBounds(true);
        pageView.setScaleType(ImageView.ScaleType.FIT_CENTER);
        reader.addView(pageView, Ui.wide(c, 8));
        showPage(0);
    }

    /** One page at a time, on white (a page's bitmap starts out transparent, which the dark background would show through). */
    private void showPage(int k) {
        if (pdf == null || k < 0 || k >= pdf.getPageCount()) {
            return;
        }
        page = k;
        try (PdfRenderer.Page p = pdf.openPage(k)) {
            int w = Math.min(1600, getResources().getDisplayMetrics().widthPixels);
            int h = Math.max(1, Math.round((float) w * p.getHeight() / p.getWidth()));
            Bitmap b = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
            b.eraseColor(Color.WHITE);
            p.render(b, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
            pageView.setImageBitmap(b);
            if (shown != null) {
                shown.recycle();
            }
            shown = b;
        }
        pageLabel.setText("Page " + (k + 1) + " of " + pdf.getPageCount());
        prev.setEnabled(k > 0);
        next.setEnabled(k + 1 < pdf.getPageCount());
        toTop();
    }

    private void closePdf() {
        try {
            if (pdf != null) {
                pdf.close();
            }
            if (pdfFile != null) {
                pdfFile.close();
            }
        } catch (IOException | RuntimeException e) {
            // (closing is all that is left to do with it)
        }
        pdf = null;
        pdfFile = null;
        if (pageView != null) {
            pageView.setImageDrawable(null);
        }
        if (shown != null) {
            shown.recycle();
            shown = null;
        }
        if (pdfCopy != null && !pdfCopy.delete()) {
            pdfCopy.deleteOnExit();
        }
        pdfCopy = null;
    }

    /** Back from a text to the list. */
    private void close() {
        closePdf();
        reader.removeAllViews();
        reader.setVisibility(GONE);
        list.setVisibility(VISIBLE);
        toTop();
    }

    /** The list again (Settings opens this screen with it). */
    void reset() {
        close();
    }

    private void toTop() {
        ViewParent p = getParent();
        while (p != null && !(p instanceof ScrollView)) {
            p = p.getParent();
        }
        if (p != null) {
            final ScrollView s = (ScrollView) p;
            s.post(() -> s.scrollTo(0, 0));
        }
    }

    @Override
    protected void onDetachedFromWindow() {
        closePdf();
        super.onDetachedFromWindow();
    }
}
