package io.github.russianranger.lsb;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.graphics.Typeface;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import io.github.russianranger.lsb.core.SafeZip;
import org.json.JSONObject;

/** Compares the installed launcher's server rules with the user's selected source. */
public final class BuildUpdateActivity extends Activity {
    static final int REQUEST = 27;
    static final String STEP = "preview_next_step";
    private static final String[] STEP_LABELS = {
        "Return to Play", "Open Step 1 · Select source", "Open Step 2 · Build",
        "Open Step 3 · Stage database", "Open Step 4 · Check staging", "Open Step 5 · Deploy"
    };

    private TextView action, route, deployed, selected, patches, workspace, client;
    private Button next, refresh;
    private ProgressBar progress;
    private Check check;
    private int nextStep = -1;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable completion = this::receive;

    /** WorkService holds only this result and application storage while the screen is away. */
    private static final class Check implements WorkService.Job {
        final boolean solo;
        final long afterGeneration;
        final String receiptKey;
        volatile JSONObject result;
        volatile String error;
        Check(boolean solo, String receiptKey) {
            this.solo = solo;
            this.receiptKey = receiptKey;
            afterGeneration = WorkService.generation + 1;
        }
        public String run(Context context, SafeZip.Progress progress) throws Exception {
            try {
                progress.update("Checking selected source and saved build files");
                result = UpdatePreview.read(context, solo);
                return "Server update preview complete";
            } catch (Exception problem) {
                error = problem.getMessage();
                throw problem;
            }
        }
    }

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        check = (Check)getLastNonConfigurationInstance();
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        if (Build.VERSION.SDK_INT >= 35) {
            scroll.setOnApplyWindowInsetsListener((view, insets) -> {
                android.graphics.Insets safe = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                view.setPadding(safe.left, safe.top, safe.right, safe.bottom);
                return insets;
            });
        }
        scroll.setBackgroundColor(0xff111e2c);
        LinearLayout page = column();
        page.setPadding(dp(16),dp(12),dp(16),dp(20));
        scroll.addView(page);
        text(page, "Update preview", 24, LauncherChrome.GOLD).setTypeface(Typeface.SERIF, Typeface.BOLD);
        text(page, "Installed launcher  " + MainActivity.appVersion(this), 14, LauncherChrome.MUTED);
        LinearLayout plan = tile(page);
        action = text(plan, "", 17, LauncherChrome.TEXT);
        action.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setIndeterminate(true);
        plan.addView(progress);
        next = button(plan, "", () -> {
            setResult(RESULT_OK, new Intent().putExtra(STEP, nextStep));
            finish();
        });
        route = text(plan, "", 14, LauncherChrome.MUTED);
        deployed = text(plan, "", 14, LauncherChrome.MUTED);
        selected = text(plan, "", 14, LauncherChrome.TEXT);
        client = text(plan, "", 14, LauncherChrome.MUTED);
        patches = text(plan, "", 14, LauncherChrome.TEXT);
        workspace = text(plan, "", 14, LauncherChrome.TEXT);
        refresh = button(plan, "Check again", () -> refresh(true));
        button(page, "View storage breakdown", () -> startActivity(new Intent(this, BackupBrowserActivity.class)));
        button(page, "Compare a launcher APK", () -> startActivity(new Intent(this, ApkUpdateActivity.class)));
        button(page, "Back to Build", this::finish);
        setContentView(scroll);
    }

    @Override public Object onRetainNonConfigurationInstance() { return check; }
    @Override public void onWindowFocusChanged(boolean focus) {
        super.onWindowFocusChanged(focus);
        if (focus) Fullscreen.apply(this);
    }
    @Override protected void onResume() {
        super.onResume();
        Fullscreen.apply(this);
        refresh(false);
    }
    @Override protected void onPause() {
        handler.removeCallbacks(completion);
        super.onPause();
    }

    private static String receiptKey(JSONObject receipts) {
        // Generation tracks launcher operations. Also detect a stale stage from a live server.
        JSONObject staged = receipts.optJSONObject("staged");
        JSONObject active = receipts.optJSONObject("deployed");
        JSONObject built = receipts.optJSONObject("build");
        return String.valueOf(receipts.optJSONObject("selected_source")) + "|" +
                (built == null ? "" : built.optString("build_id")) + "|" +
                (active == null ? "" : active.optString("generation")) + "|" +
                (staged == null ? "" : staged.optString("generation") + "|" + staged.optString("state") + "|" + staged.optBoolean("stale_database"));
    }

    private void refresh(boolean force) {
        boolean solo = getSharedPreferences("server", MODE_PRIVATE).getBoolean("solo_world", false);
        ServerRuntime runtime = ServerRuntime.get(this);
        boolean inFlight = check != null && WorkService.busy && WorkService.generation == check.afterGeneration - 1;
        setAction(-1, "");
        setChecks("Solo patches · " + (solo ? "Not checked" : "Off for this build"), "Compiled files · Not checked");
        try {
            JSONObject receipts = runtime.buildState();
            JSONObject source = receipts.optJSONObject("selected_source");
            showSources(receipts.optJSONObject("deployed"), source, solo ? "Handheld solo" : "Standard world");
            String key = receiptKey(receipts);
            if (inFlight) {
                waiting();
            } else if (source == null || source.length() == 0) {
                setAction(1, "Fetch or import the server source you want to check.");
            } else if (!runtime.toolsCurrent()) {
                setAction(2, "Install or update server build tools to check the selected source.");
            } else if (WorkService.busy || SessionBackup.active || !SessionBackup.recoveryError.isEmpty()
                    || ClientRuntime.get(this).alive() || (runtime.alive() && !runtime.ready())) {
                setAction(-1, "Check again when the client and maintenance are idle and server startup has finished.");
            } else if (!force && check != null && check.result != null && check.afterGeneration == WorkService.generation
                    && check.solo == solo && check.receiptKey.equals(key)) {
                showResult(check.result);
            } else {
                Check job = new Check(solo, key);
                if (WorkService.submit(getApplicationContext(), "Previewing server update", job)) {
                    check = job;
                    waiting();
                } else {
                    setAction(-1, "Could not start the preview. Check again when the launcher is idle.");
                }
            }
        } catch (Exception problem) {
            setAction(-1, "Could not read the server receipts. " + detail(problem.getMessage()));
        }
    }

    private void waiting() {
        setAction(-1, "Checking the selected server source…");
        progress.setVisibility(View.VISIBLE);
        refresh.setEnabled(false);
        handler.removeCallbacks(completion);
        handler.postDelayed(completion, 250);
    }

    private void receive() {
        if (check == null) return;
        if (WorkService.busy && WorkService.generation == check.afterGeneration - 1) {
            handler.postDelayed(completion, 250);
            return;
        }
        Check job = check;
        if (WorkService.busy || WorkService.generation != job.afterGeneration ||
                job.solo != getSharedPreferences("server", MODE_PRIVATE).getBoolean("solo_world", false)) {
            check = null;
            setAction(-1, "The build selection or operation changed. Check again for a current preview.");
        } else if (job.result == null) {
            setAction(-1, "The server preview did not finish. " + detail(job.error));
        } else {
            showResult(job.result);
        }
    }

    void showResult(JSONObject result) {
        JSONObject source = result.optJSONObject("selected");
        JSONObject patch = result.optJSONObject("patches");
        JSONObject files = result.optJSONObject("workspace");
        showSources(result.optJSONObject("installed"), source, rules(source));
        String patchText = "Status unavailable";
        if (patch != null) {
            patchText = patch.optString("message", "Status unavailable");
            if ("compatible".equals(patch.optString("state"))) {
                patchText = patch.optInt("checked") + " of " + patch.optInt("total") + " compatible";
            }
        }
        setChecks("Solo patches · " + patchText,
                "Compiled files · " + (files == null ? "Status unavailable" : files.optString("message", "Status unavailable")));
        setAction(result.optInt("next_step", -1), result.optString("reason", "Preview unavailable."));
    }

    private void setChecks(String patchText, String workspaceText) {
        patches.setText(patchText);
        workspace.setText(workspaceText);
    }

    private void setAction(int step, String reason) {
        nextStep = step;
        action.setText(reason);
        progress.setVisibility(View.GONE);
        refresh.setEnabled(true);
        boolean available = step >= 0 && step < STEP_LABELS.length;
        next.setVisibility(available ? View.VISIBLE : View.GONE);
        if (available) next.setText(STEP_LABELS[step]);
        String followUp = "";
        if (step == 2 || step == 3) {
            followUp = "To bring an existing character forward, use Keep current player data in Step 3. Check the pair in Step 4 and deploy in Step 5.";
        } else if (step == 4) {
            followUp = "After the check passes, deploy the pair in Step 5.";
        }
        route.setText(followUp);
        route.setVisibility(followUp.isEmpty() ? View.GONE : View.VISIBLE);
    }

    private void showSources(JSONObject current, JSONObject target, String targetRules) {
        JSONObject build = current == null ? null : current.optJSONObject("build");
        JSONObject activeSource = current == null ? null : current.optJSONObject("selected_source");
        if (activeSource == null && build != null) activeSource = build.optJSONObject("selected_source");
        boolean hasDeployment = current != null && current.length() > 0;
        deployed.setText("Deployed server · " + (hasDeployment ? revision(activeSource) + " · " + rules(build == null ? current : build) : "None"));
        selected.setText("Selected server · " + (target == null || target.length() == 0 ? "Choose a source in Step 1" :
                revision(target) + " · " + targetRules));
        String from = current == null ? "" : current.optString("expected_client");
        String to = target == null ? "" : target.optString("expected_client");
        boolean changed = knownClient(from) && knownClient(to) && !from.equals(to);
        client.setText(changed ? "Expected FFXI client · " + from + " → " + to + ". Check your prepared client before connecting."
                : knownClient(to) ? "Expected FFXI client · " + to : "Expected FFXI client · Unverified");
    }

    private static boolean knownClient(String version) { return version.matches("[0-9]{8}_[0-9]+"); }

    private static String rules(JSONObject data) {
        if (data == null || data.isNull("solo_world")) return "World rules unrecorded";
        int format = data.optInt("solo_world", -1);
        if (format == 0) return "Standard world";
        return format > 0 ? "Solo format " + format : "World rules unrecorded";
    }

    private static String revision(JSONObject source) {
        if (source == null) return "Revision unrecorded";
        String commit = source.optString("commit");
        if (commit.matches("[0-9a-fA-F]{40}")) {
            String repo = source.optString("repository");
            return (repo.isEmpty() ? "" : repo + " @ ") + commit.substring(0,12);
        }
        String snapshot = source.optString("snapshot_id");
        return snapshot.isEmpty() ? "Unverified revision" : "Imported snapshot " + snapshot.substring(0,Math.min(12,snapshot.length()));
    }

    private static String detail(String message) { return message == null ? "Try Check again." : message; }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    private LinearLayout column() {
        LinearLayout result = new LinearLayout(this);
        result.setOrientation(LinearLayout.VERTICAL);
        return result;
    }
    private LinearLayout tile(LinearLayout parent) {
        LinearLayout group = column();
        group.setPadding(dp(12),dp(8),dp(12),dp(8));
        group.setBackground(LauncherChrome.surface(this, LauncherChrome.INK, LauncherChrome.BORDER));
        parent.addView(group);
        return group;
    }
    private TextView text(LinearLayout parent, String value, int size, int color) {
        TextView label = new TextView(this);
        label.setText(value);
        label.setTextSize(size);
        label.setPadding(0,dp(4),0,dp(4));
        label.setTextColor(color);
        parent.addView(label);
        return label;
    }
    private Button button(LinearLayout parent, String title, Runnable task) {
        Button choice = new Button(this);
        choice.setText(title);
        choice.setAllCaps(false);
        choice.setMinHeight(dp(44));
        choice.setTextColor(LauncherChrome.TEXT);
        choice.setBackground(LauncherChrome.surface(this,0xff253c49,LauncherChrome.BORDER));
        choice.setOnClickListener(v -> task.run());
        LinearLayout.LayoutParams slot = new LinearLayout.LayoutParams(-1,-2);
        slot.setMargins(0,dp(5),0,dp(1));
        parent.addView(choice, slot);
        return choice;
    }
}
