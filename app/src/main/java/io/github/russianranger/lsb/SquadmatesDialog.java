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
import java.util.function.Consumer;
import java.util.function.IntConsumer;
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

    private void request(String action, JSONObject args, boolean background) { request(action, args, background, null); }

    /** then receives the whole answer after the roster was taken over, for example a party preview. */
    private void request(String action, JSONObject args, boolean background, Consumer<JSONObject> then) {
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
                ui.post(() -> {
                    finish(result, null, background);
                    if (then != null && dialog.isShowing() && roster != null) then.accept(result);
                });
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
                    || !nextContext.equals(context) || !sameVisibleLevels(next, roster)
                    || !String.valueOf(next.optJSONArray("presets")).equals(String.valueOf(roster.optJSONArray("presets")));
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
        if (client.features().optInt("presets") > 0) renderParties();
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

    // Parties. The same saved presets and the same checks as on the lower screen.

    private void renderParties() {
        LinearLayout row = new LinearLayout(activity);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setMinimumHeight(dp(48));
        TextView description = new TextView(activity);
        int saved = CompanionPage.list(roster, "presets").length();
        description.setText(saved == 0 ? "Parties · None saved" : "Parties · " + saved + " saved");
        row.addView(description, new LinearLayout.LayoutParams(0, -2, 1));
        Button open = new Button(activity);
        open.setText("Parties…");
        open.setAllCaps(false);
        open.setContentDescription("Parties");
        open.setOnClickListener(v -> afterBackgroundRefresh(this::parties));
        row.addView(open);
        rows.addView(row);
    }

    private boolean anyCalled() {
        JSONArray slots = CompanionPage.list(roster, "slots");
        for (int i = 0; i < slots.length(); i++) {
            String state = CompanionPage.entry(slots, i).optString("state");
            if ("active".equals(state) || "pending".equals(state)) return true;
        }
        return false;
    }

    /** One list at a time. It takes the controller focus and gives it back when it closes. */
    private void menu(String title, List<String> labels, IntConsumer chosen) {
        if (busy || roster == null || form != null) return;
        ui.removeCallbacks(poll);
        AlertDialog list = new AlertDialog.Builder(activity).setTitle(title).setNegativeButton("Back", null)
            .setItems(labels.toArray(new String[0]), (d, index) -> {
                form = null;
                d.dismiss();
                chosen.accept(index);
            }).create();
        form = list;
        list.setOnDismissListener(d -> { if (form == list) form = null; scheduleRefresh(); });
        list.show();
    }

    private void ask(String title, String text, String label, Runnable action) {
        if (busy || roster == null || form != null) return;
        ui.removeCallbacks(poll);
        AlertDialog question = new AlertDialog.Builder(activity).setTitle(title).setMessage(text).setNegativeButton("Cancel", null)
            .setPositiveButton(label, (d, which) -> {
                form = null;
                d.dismiss();
                action.run();
            }).create();
        form = question;
        question.setOnDismissListener(d -> { if (form == question) form = null; scheduleRefresh(); });
        question.show();
        question.getButton(DialogInterface.BUTTON_POSITIVE).setAllCaps(false);
    }

    private JSONObject party(int number) {
        try { return new JSONObject().put("preset", number).put("revision", roster.getString("revision")); }
        catch (JSONException invalid) { throw new IllegalStateException(invalid); }
    }

    private JSONObject with(JSONObject args, String key, Object value) {
        try { return args.put(key, value); }
        catch (JSONException invalid) { throw new IllegalStateException(invalid); }
    }

    private void parties() {
        List<String> labels = new ArrayList<>();
        List<Runnable> actions = new ArrayList<>();
        JSONArray presets = CompanionPage.list(roster, "presets");
        for (int i = 0; i < presets.length(); i++) {
            JSONObject preset = CompanionPage.entry(presets, i);
            int number = preset.optInt("preset");
            labels.add(number + " · " + preset.optString("name") + "\n" + CompanionParties.members(preset));
            actions.add(() -> party(preset, number));
        }
        if (anyCalled()) {
            labels.add("Save current party…");
            actions.add(this::chooseParty);
            labels.add("Dismiss party");
            actions.add(() -> request("dismiss_all", with(new JSONObject(), "revision", roster.optString("revision")), false));
        }
        if (labels.isEmpty()) {
            status.setText("Summon the mates you want together, then save them here as a party.");
            status.setVisibility(View.VISIBLE);
            return;
        }
        menu("Parties", labels, index -> actions.get(index).run());
    }

    private void party(JSONObject preset, int number) {
        String name = preset.optString("name");
        List<String> labels = new ArrayList<>();
        List<Runnable> actions = new ArrayList<>();
        labels.add("Summon party");
        actions.add(() -> checkParty(number));
        if (CompanionPage.list(preset, "members").length() > 0) {
            labels.add("Edit order");
            actions.add(() -> members(preset, number));
        }
        labels.add("Rename");
        actions.add(() -> nameParty(number, name, false));
        if (anyCalled()) {
            labels.add("Replace with current party");
            actions.add(() -> ask("Replace party", "Replace " + name + " with the mates you have called now?", "Replace", () -> saveParty(number, name)));
        }
        labels.add("Delete preset");
        actions.add(() -> ask("Delete party", "Delete " + name + "? Your squadmates stay on the roster.", "Delete", () -> request("preset_delete", party(number), false)));
        menu(name, labels, index -> actions.get(index).run());
    }

    private void checkParty(int number) {
        try { request("preset_check", new JSONObject().put("preset", number), false, reply -> {
            JSONObject data = reply.optJSONObject("data");
            if (data == null || !reply.optBoolean("ok")) return;
            if (!data.optString("blocked").isEmpty()) {
                status.setText(data.optString("blocked"));
                status.setVisibility(View.VISIBLE);
                return;
            }
            List<String> missing = CompanionParties.lines(data, "missing"), leaving = CompanionParties.lines(data, "leaving");
            Runnable summon = () -> request("preset_call", with(party(number), "partial", !missing.isEmpty()), false);
            if (missing.isEmpty() && leaving.isEmpty()) { summon.run(); return; }
            StringBuilder text = new StringBuilder();
            for (String line : missing) text.append(line).append('\n');
            if (!leaving.isEmpty()) text.append("Leaving first: ").append(android.text.TextUtils.join(", ", leaving));
            if (missing.size() == CompanionPage.list(data, "members").length()) {
                status.setText("None of these mates is available.\n" + text);
                status.setVisibility(View.VISIBLE);
            } else ask(missing.isEmpty() ? "Summon party" : "Some mates are unavailable", text.toString().trim(), missing.isEmpty() ? "Summon" : "Summon the others", summon);
        }); } catch (JSONException invalid) { throw new IllegalStateException(invalid); }
    }

    private void members(JSONObject preset, int number) {
        JSONArray members = CompanionPage.list(preset, "members");
        List<String> labels = new ArrayList<>();
        for (int i = 0; i < members.length(); i++) {
            JSONObject mate = CompanionPage.entry(members, i);
            labels.add((i + 1) + " · " + mate.optString("name") + " " + mate.optString("job") + (mate.optBoolean("gear", true) ? "" : " · no outfits") + (mate.optBoolean("rules", true) ? "" : " · no rules"));
        }
        menu("Order of " + preset.optString("name"), labels, at -> {
            JSONObject mate = CompanionPage.entry(members, at);
            List<String> steps = new ArrayList<>(), edits = new ArrayList<>();
            if (at > 0) { steps.add("Move up"); edits.add("up"); }
            if (at < members.length() - 1) { steps.add("Move down"); edits.add("down"); }
            steps.add(mate.optBoolean("gear", true) ? "Call without saved outfits" : "Call with saved outfits"); edits.add("gear");
            steps.add(mate.optBoolean("rules", true) ? "Call without advanced rules" : "Call with advanced rules"); edits.add("rules");
            if (members.length() > 1) { steps.add("Remove from this party"); edits.add("remove"); }
            menu(mate.optString("name"), steps, step -> request("preset_order", with(with(party(number), "index", at + 1), "edit", edits.get(step)), false, reply -> {
                JSONObject fresh = CompanionParties.find(roster, number);
                if (reply.optBoolean("ok") && fresh != null) members(fresh, number);
            }));
        });
    }

    private void chooseParty() {
        List<String> labels = new ArrayList<>();
        for (int number = 1; number <= CompanionParties.LIMIT; number++) {
            JSONObject preset = CompanionParties.find(roster, number);
            labels.add(number + " · " + (preset == null ? "Empty" : preset.optString("name")));
        }
        menu("Save current party as", labels, at -> {
            JSONObject preset = CompanionParties.find(roster, at + 1);
            if (preset == null) nameParty(at + 1, "Party " + (at + 1), true);
            else ask("Replace party", "Replace " + preset.optString("name") + " with the mates you have called now?", "Replace", () -> saveParty(at + 1, preset.optString("name")));
        });
    }

    private void saveParty(int number, String name) { request("preset_save", with(with(party(number), "name", name), "confirm", true), false); }

    private void nameParty(int number, String start, boolean saving) {
        if (busy || roster == null || form != null) return;
        ui.removeCallbacks(poll);
        EditText name = new EditText(activity);
        name.setSingleLine(true);
        name.setText(start);
        name.setSelectAllOnFocus(true);
        name.setContentDescription("Party name");
        name.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        name.setFilters(new InputFilter[]{new InputFilter.LengthFilter(20)});
        AlertDialog editor = new AlertDialog.Builder(activity).setTitle(saving ? "Name this party" : "Rename party").setView(name)
            .setNegativeButton("Cancel", null).setPositiveButton("Save", null).create();
        form = editor;
        editor.setOnDismissListener(d -> { if (form == editor) form = null; scheduleRefresh(); });
        editor.show();
        editor.getButton(DialogInterface.BUTTON_POSITIVE).setAllCaps(false);
        editor.getButton(DialogInterface.BUTTON_POSITIVE).setOnClickListener(v -> {
            String value = name.getText().toString().trim();
            if (value.isEmpty()) { name.setError("Use 1–20 characters."); return; }
            form = null;
            editor.dismiss();
            if (saving) saveParty(number, value);
            else request("preset_rename", with(party(number), "name", value), false);
        });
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
