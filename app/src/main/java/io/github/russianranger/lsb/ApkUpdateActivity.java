package io.github.russianranger.lsb;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Bundle;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.IOException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Local launcher version check, opened from Build's update preview. */
public final class ApkUpdateActivity extends Activity {
    private static final int PICK = 1;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private TextView result;
    private Button choose;
    private Uri checking;
    private String summary = "";

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        ScrollView scroll = new ScrollView(this);
        scroll.setFitsSystemWindows(true);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(LauncherChrome.INK);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        int pad = Math.round(18 * getResources().getDisplayMetrics().density);
        page.setPadding(pad, pad, pad, pad);
        scroll.addView(page);
        TextView title = new TextView(this);
        title.setText("Compare launcher APK");
        title.setTextSize(23);
        title.setTextColor(LauncherChrome.GOLD);
        title.setTypeface(Typeface.SERIF, Typeface.BOLD);
        page.addView(title);
        result = new TextView(this);
        result.setPadding(0, pad, 0, pad);
        result.setTextColor(LauncherChrome.TEXT);
        result.setTextSize(16);
        result.setAccessibilityLiveRegion(TextView.ACCESSIBILITY_LIVE_REGION_POLITE);
        page.addView(result);
        choose = new Button(this);
        choose.setAllCaps(false);
        choose.setText("Choose APK");
        choose.setOnClickListener(v -> pick());
        page.addView(choose);
        Button back = new Button(this);
        back.setAllCaps(false);
        back.setText("Back to Build");
        back.setOnClickListener(v -> finish());
        page.addView(back);
        setContentView(scroll);

        if (state != null) {
            summary = state.getString("summary", "");
            checking = state.getParcelable("checking");
        }
        result.setText(summary.isEmpty() ? "Choose a launcher APK to compare with this installation." : summary);
        if (checking != null) inspect(checking);
        else if (state == null) pick();
    }

    private void pick() {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT)
                .addCategory(Intent.CATEGORY_OPENABLE)
                .setType("application/vnd.android.package-archive")
                .putExtra(Intent.EXTRA_LOCAL_ONLY, true);
        try {
            startActivityForResult(intent, PICK);
        } catch (ActivityNotFoundException error) {
            result.setText("A document picker is needed to choose a local APK.");
        }
    }

    @Override protected void onActivityResult(int request, int code, Intent data) {
        super.onActivityResult(request, code, data);
        if (request != PICK) return;
        Uri uri = data == null ? null : data.getData();
        if (code == RESULT_OK && uri != null) inspect(uri);
        else if (summary.isEmpty()) finish();
    }

    private void inspect(Uri document) {
        checking = document;
        choose.setEnabled(false);
        result.setText("Reading launcher version and signing details…");
        Context app = getApplicationContext();
        worker.execute(() -> {
            String report;
            try {
                report = LauncherApkPreview.inspect(app, document);
            } catch (IOException | SecurityException error) {
                report = "Could not inspect the selected APK. " + (error.getMessage() == null ? "" : error.getMessage());
            }
            String completed = report;
            runOnUiThread(() -> {
                if (isDestroyed() || isFinishing()) return;
                checking = null;
                summary = completed;
                result.setText(summary);
                choose.setEnabled(true);
            });
        });
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putString("summary", summary);
        state.putParcelable("checking", checking);
    }

    @Override protected void onDestroy() {
        worker.shutdownNow();
        super.onDestroy();
    }
}
