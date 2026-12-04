package io.github.russianranger.lsb;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.os.Handler;
import android.os.Looper;
import android.text.InputFilter;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** A native dialog backed by the currently logged-in Solo World map character. */
final class SquadmatesDialog {
    private final Activity activity;
    private final SquadMenuClient client;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final TextView status;
    private final LinearLayout rows;
    private final AlertDialog dialog;
    private AlertDialog form;
    private JSONObject roster;
    private String context = "";
    private boolean busy;
    private boolean refreshing;
    private Runnable afterRefresh;
    private final Runnable poll = () -> request("list", new JSONObject(), true);

    SquadmatesDialog(Activity activity, SquadMenuClient client) {
        this.activity = activity;
        this.client = client;
        LinearLayout content = column();
        int padding = dp(16);
        content.setPadding(padding, 0, padding, 0);
        status = new TextView(activity);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        content.addView(status);
        rows = column();
        ScrollView scroll = new ScrollView(activity);
        scroll.addView(rows);
        content.addView(scroll, new LinearLayout.LayoutParams(-1, -2, 1));
        dialog = new AlertDialog.Builder(activity).setTitle("Squadmates").setView(content)
            .setPositiveButton("Create squadmate", null).setNeutralButton("Refresh", null).setNegativeButton("Close", null).create();
    }

    void show() {
        dialog.setOnDismissListener(d -> {
            ui.removeCallbacks(poll);
            if (form != null) form.dismiss();
            // A published mutation still receives its acknowledgement before another window can issue a request.
            worker.shutdown();
        });
        dialog.show();
        dialog.getButton(DialogInterface.BUTTON_NEUTRAL).setOnClickListener(v -> request("list", new JSONObject(), false));
        dialog.getButton(DialogInterface.BUTTON_POSITIVE).setAllCaps(false);
        dialog.getButton(DialogInterface.BUTTON_POSITIVE).setOnClickListener(v -> afterBackgroundRefresh(this::create));
        request("list", new JSONObject(), false);
    }

    void close() { dialog.dismiss(); }

    private LinearLayout column() {
        LinearLayout value = new LinearLayout(activity);
        value.setOrientation(LinearLayout.VERTICAL);
        return value;
    }

    private int dp(int value) { return Math.round(value * activity.getResources().getDisplayMetrics().density); }

    private void afterBackgroundRefresh(Runnable action) {
        if (!busy) { action.run(); return; }
        if (!refreshing || afterRefresh != null) return;
        String displayedContext = context, revision = roster.optString("revision");
        afterRefresh = () -> {
            if (roster != null && context.equals(displayedContext) && revision.equals(roster.optString("revision"))) action.run();
            else if (roster != null) { status.setText("Your squad changed. Choose again from the refreshed roster."); status.setVisibility(View.VISIBLE); }
        };
    }

    private void controls() {
        // Keep D-pad focus and allow a tap during the periodic status check.
        if (refreshing) return;
        dialog.getButton(DialogInterface.BUTTON_NEUTRAL).setEnabled(!busy);
        dialog.getButton(DialogInterface.BUTTON_POSITIVE).setEnabled(!busy && roster != null && roster.optJSONArray("slots").length() < 6);
        for (int i = 0; i < rows.getChildCount(); i++) {
            LinearLayout row = (LinearLayout) rows.getChildAt(i);
            if (row.getChildCount() == 2) row.getChildAt(1).setEnabled(!busy);
        }
    }

    private void scheduleRefresh() {
        ui.removeCallbacks(poll);
        if (dialog.isShowing() && form == null && roster != null && !busy) ui.postDelayed(poll, 5000);
    }

    private void request(String action, JSONObject args, boolean background) {
        if (busy || !dialog.isShowing() || form != null) return;
        ui.removeCallbacks(poll);
        busy = true;
        refreshing = background;
        final String sentContext = context;
        if (!background) {
            status.setText("list".equals(action) ? "Loading roster…" : "Waiting for the server…");
            status.setVisibility(View.VISIBLE);
        }
        controls();
        worker.execute(() -> {
            try {
                JSONObject result = client.request(action, sentContext, args);
                ui.post(() -> finish(result, null, background));
            } catch (Exception error) {
                String message = error.getMessage();
                ui.post(() -> finish(null, message == null ? "Could not read the squad server response. Refresh to try again." : message, background));
            }
        });
    }

    private void unavailable(String message) {
        context = "";
        roster = null;
        rows.removeAllViews();
        dialog.setTitle("Squadmates");
        status.setText(message);
    }

    private void finish(JSONObject result, String error, boolean background) {
        if (!dialog.isShowing()) return;
        busy = false;
        refreshing = false;
        if (result == null) unavailable(error);
        else try {
            String message = result.getString("message");
            JSONObject next = result.optJSONObject("roster");
            String nextContext = result.getString("context");
            if (next == null || nextContext.isEmpty()) {
                unavailable(message.isEmpty() ? "No active character. Enter the world and refresh." : message);
            } else {
                validate(next);
                boolean changed = roster == null || !next.getString("revision").equals(roster.getString("revision"))
                    || !nextContext.equals(context) || !sameVisibleLevels(next, roster);
                context = nextContext;
                roster = next;
                if (changed) render();
                if (!background || !message.isEmpty()) status.setText(message);
            }
        } catch (Exception invalid) { unavailable("The server sent an incomplete roster. Refresh to try again."); }
        status.setVisibility(status.length() == 0 ? View.GONE : View.VISIBLE);
        controls();
        Runnable selected = afterRefresh;
        afterRefresh = null;
        if (selected != null) selected.run();
        scheduleRefresh();
    }

    private static boolean sameVisibleLevels(JSONObject left, JSONObject right) throws JSONException {
        JSONArray a = left.getJSONArray("slots"), b = right.getJSONArray("slots");
        if (a.length() != b.length()) return false;
        for (int i = 0; i < a.length(); i++) if (a.getJSONObject(i).getInt("level") != b.getJSONObject(i).getInt("level")) return false;
        return true;
    }

    static void validate(JSONObject roster) throws Exception {
        JSONObject character = roster.getJSONObject("character");
        if (character.getLong("id") <= 0 || character.getString("name").isEmpty() || roster.getString("revision").isEmpty()) throw new IOException("Missing character");
        JSONArray jobs = roster.getJSONArray("jobs"), slots = roster.getJSONArray("slots");
        int max = roster.getInt("maxStartLevel");
        if (jobs.length() < 1 || jobs.length() > 20 || max < 1 || max > 12 || slots.length() > 6) throw new IOException("Invalid roster bounds");
        for (int i = 0; i < jobs.length(); i++) if (!jobs.getString(i).matches("[A-Z]{3}")) throw new IOException("Invalid job");
        boolean[] seen = new boolean[7];
        for (int i = 0; i < slots.length(); i++) {
            JSONObject mate = slots.getJSONObject(i);
            int slot = mate.getInt("slot");
            if (slot < 1 || slot > 6 || seen[slot] || mate.getString("name").isEmpty() || mate.getString("mainJob").isEmpty() || mate.getInt("level") < 1) throw new IOException("Invalid slot");
            seen[slot] = true;
            stateLabel(mate.getString("state"));
        }
    }

    private static String stateLabel(String state) throws IOException {
        switch (state) {
            case "active": return "In party";
            case "ready": return "Available";
            case "away": return "Away on a venture";
            case "pending": return "Waiting to rejoin";
            case "leaving": return "Leaving party";
            default: throw new IOException("Unknown squad state");
        }
    }

    private void render() throws Exception {
        dialog.setTitle("Squadmates · " + roster.getJSONObject("character").getString("name"));
        rows.removeAllViews();
        JSONObject[] occupied = new JSONObject[7];
        JSONArray slots = roster.getJSONArray("slots");
        for (int i = 0; i < slots.length(); i++) { JSONObject mate = slots.getJSONObject(i); occupied[mate.getInt("slot")] = mate; }
        for (int i = 1; i <= 6; i++) {
            int slot = i;
            LinearLayout row = new LinearLayout(activity);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setMinimumHeight(dp(48));
            TextView description = new TextView(activity);
            row.addView(description, new LinearLayout.LayoutParams(0, -2, 1));
            rows.addView(row);
            JSONObject mate = occupied[i];
            if (mate == null) { description.setText("Slot " + slot + " · Empty"); continue; }
            String name = mate.getString("name"), state = mate.getString("state");
            description.setText("Slot " + slot + " · " + name + "\n" + mate.getString("mainJob") + " Lv. " + mate.getInt("level") + " · " + stateLabel(state));
            boolean summon = "ready".equals(state);
            if (summon || "active".equals(state) || "pending".equals(state)) {
                Button action = new Button(activity);
                String label = (summon ? "Summon " : "Dismiss ") + name + " " + mate.getString("mainJob");
                action.setText(label);
                action.setAllCaps(false);
                action.setContentDescription(label);
                action.setMaxWidth(dp(174));
                action.setOnClickListener(v -> afterBackgroundRefresh(() -> {
                    try { request(summon ? "call" : "dismiss", new JSONObject().put("slot", slot).put("revision", roster.getString("revision")), false); }
                    catch (JSONException error) { unavailable("Refresh the roster before changing your party."); controls(); }
                }));
                row.addView(action);
            }
        }
    }

    private Spinner choose(LinearLayout parent, String label, List<String> choices) {
        TextView field = new TextView(activity);
        field.setText(label);
        parent.addView(field);
        Spinner spinner = new Spinner(activity);
        spinner.setContentDescription(label);
        ArrayAdapter<String> adapter = new ArrayAdapter<>(activity, android.R.layout.simple_spinner_item, choices);
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        spinner.setAdapter(adapter);
        parent.addView(spinner);
        return spinner;
    }

    private void create() {
        if (busy || roster == null || form != null) return;
        ui.removeCallbacks(poll);
        String revision = roster.optString("revision");
        LinearLayout fields = column();
        fields.setPadding(dp(16), 0, dp(16), 0);
        EditText name = new EditText(activity);
        name.setSingleLine(true);
        name.setHint("Name (3–15 letters)");
        name.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        name.setFilters(new InputFilter[]{new InputFilter.LengthFilter(15)});
        fields.addView(name);
        JSONArray allowed = roster.optJSONArray("jobs");
        List<String> jobs = new ArrayList<>();
        for (int i = 0; i < allowed.length(); i++) jobs.add(allowed.optString(i));
        Spinner job = choose(fields, "Main job", jobs);
        List<String> levels = new ArrayList<>();
        for (int i = 1; i <= roster.optInt("maxStartLevel"); i++) levels.add(Integer.toString(i));
        Spinner level = choose(fields, "Starting level", levels);
        ScrollView scroll = new ScrollView(activity);
        scroll.addView(fields);
        AlertDialog editor = new AlertDialog.Builder(activity).setTitle("Create squadmate").setView(scroll)
            .setNegativeButton("Cancel", null).setPositiveButton("Create", null).create();
        form = editor;
        editor.setOnDismissListener(d -> { form = null; scheduleRefresh(); });
        editor.show();
        editor.getButton(DialogInterface.BUTTON_POSITIVE).setAllCaps(false);
        editor.getButton(DialogInterface.BUTTON_POSITIVE).setOnClickListener(v -> {
            String value = name.getText().toString().trim();
            if (!value.matches("[A-Za-z]{3,15}")) { name.setError("Use 3–15 letters A–Z."); name.requestFocus(); return; }
            try {
                JSONObject args = new JSONObject().put("name", value).put("job", job.getSelectedItem().toString())
                    .put("level", level.getSelectedItemPosition() + 1).put("revision", revision);
                form = null;
                editor.dismiss();
                request("new", args, false);
            } catch (JSONException error) { name.setError("Choose a valid job and starting level."); }
        });
    }
}
