package thornpu.probe;

import android.app.Activity;
import android.graphics.Typeface;
import android.os.Bundle;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** One screen, one button: the probe's question, asked when the owner taps. */
public final class ProbeActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(48, 48, 48, 48);

        TextView about = new TextView(this);
        about.setTextSize(18);
        about.setText("Asks the Thor's own root service (the one behind Thor settings > Run script as Root) to run"
                + " one fixed command, " + Probe.COMMAND + ", and shows what came back. It changes nothing.");
        Button ask = new Button(this);
        ask.setText("Ask");
        TextView answer = new TextView(this);
        answer.setTypeface(Typeface.MONOSPACE);
        answer.setTextIsSelectable(true);
        answer.setPadding(0, 32, 0, 0);

        ask.setOnClickListener(v -> {
            ask.setEnabled(false);
            answer.setText("asking...");
            new Thread(() -> {
                String text = Probe.run(ProbeActivity.this);
                runOnUiThread(() -> {
                    answer.setText(text);
                    ask.setEnabled(true);
                });
            }).start();
        });

        page.addView(about);
        page.addView(ask);
        page.addView(answer);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(page);
        setContentView(scroll);
    }
}
