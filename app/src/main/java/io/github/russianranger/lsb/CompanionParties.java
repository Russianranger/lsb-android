package io.github.russianranger.lsb;

import android.widget.LinearLayout;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import static io.github.russianranger.lsb.CompanionStyle.*;

/** Up to five named parties. The map checks every mate again before anybody is dismissed or called. */
final class CompanionParties {
    static final int LIMIT = 5;
    private final CompanionSquad ui;

    CompanionParties(CompanionSquad ui) { this.ui = ui; }

    /** The saved party with this number, or null. */
    static JSONObject find(JSONObject roster, int number) {
        JSONArray presets = CompanionPage.list(roster, "presets");
        for (int i = 0; i < presets.length(); i++) {
            JSONObject preset = presets.optJSONObject(i);
            if (preset != null && preset.optInt("preset") == number) return preset;
        }
        return null;
    }

    static String members(JSONObject preset) {
        StringBuilder names = new StringBuilder();
        JSONArray members = CompanionPage.list(preset, "members");
        for (int i = 0; i < members.length(); i++) {
            JSONObject mate = CompanionPage.entry(members, i);
            names.append(i == 0 ? "" : " · ").append(mate.optString("name")).append(' ').append(mate.optString("job"));
        }
        return names.length() == 0 ? "No saved mates are left" : names.toString();
    }

    static List<String> lines(JSONObject source, String key) {
        List<String> lines = new ArrayList<>();
        JSONArray values = CompanionPage.list(source, key);
        for (int i = 0; i < values.length(); i++) if (!values.optString(i).isEmpty()) lines.add(values.optString(i));
        return lines;
    }

    private JSONObject args(int number) {
        try { return new JSONObject().put("preset", number); }
        catch (JSONException impossible) { throw new IllegalStateException(impossible); }
    }

    private JSONObject args(int number, String key, Object value) {
        try { return args(number).put(key, value); }
        catch (JSONException impossible) { throw new IllegalStateException(impossible); }
    }

    private boolean anyCalled() {
        for (int i = 1; i <= 6; i++) {
            JSONObject mate = ui.mate(i);
            if (mate != null && ("active".equals(mate.optString("state")) || "pending".equals(mate.optString("state")))) return true;
        }
        return false;
    }

    void show() { show(""); }

    private void show(String message) {
        ui.reset("Parties");
        if (anyCalled()) {
            ui.addButton(ui.header, "Save party", () -> chooseSlot(), false);
            ui.addButton(ui.header, "Dismiss", () -> ui.confirm("Dismiss party", "Dismiss all called squadmates? They stay on your roster.",
                this::show, () -> ui.change("dismiss_all", new JSONObject(), reply -> show(reply.optString("message")))), false)
                .setContentDescription("Dismiss party");
        }
        ui.addButton(ui.header, "Roster", ui::showRoster, false);
        JSONObject calling = ui.roster().optJSONObject("calling");
        if (calling != null) ui.note("Calling " + calling.optString("name") + "  ·  " + calling.optInt("done") + " of " + calling.optInt("total"), BLUE);
        boolean any = false;
        for (int number = 1; number <= LIMIT; number++) {
            JSONObject preset = find(ui.roster(), number);
            if (preset == null) continue;
            any = true;
            final int shown = number;
            LinearLayout line = ui.row();
            ui.addButton(line, number + "  " + preset.optString("name") + "  ›\n" + members(preset), () -> details(shown, ""), true)
                .setContentDescription("Manage party " + preset.optString("name"));
            ui.addButton(line, "Summon", () -> check(shown), false).setContentDescription("Summon party " + preset.optString("name"));
        }
        if (!any) ui.note(anyCalled() ? "Save the mates you have called now. You can keep five parties."
            : "Call the mates you want together, then save them here as a party.", MUTED);
        ui.message(message);
    }

    /** Ask the map what would happen. Only an exact, complete party is called without another question. */
    private void check(int number) {
        ui.read("preset_check", args(number), reply -> {
            JSONObject data = reply.optJSONObject("data");
            if (!reply.optBoolean("ok") || data == null) { show(reply.optString("message")); return; }
            String blocked = data.optString("blocked");
            if (!blocked.isEmpty()) { show(blocked); return; }
            List<String> missing = lines(data, "missing"), leaving = lines(data, "leaving");
            int total = CompanionPage.list(data, "members").length();
            if (missing.isEmpty() && leaving.isEmpty()) { summon(number, false); return; }
            ui.reset(data.optString("name"));
            if (!missing.isEmpty()) {
                ui.note("Not available now", GOLD);
                for (String line : missing) ui.note(line, TEXT);
            }
            if (!leaving.isEmpty()) ui.note("Leaving first  ·  " + android.text.TextUtils.join(", ", leaving), TEXT);
            LinearLayout buttons = ui.row();
            ui.addButton(buttons, "Cancel", this::show, true);
            if (missing.size() < total) {
                ui.addButton(buttons, missing.isEmpty() ? "Summon party" : "Summon the others", () -> summon(number, !missing.isEmpty()), true).setTextColor(GOLD);
            }
        });
    }

    private void summon(int number, boolean partial) {
        ui.change("preset_call", args(number, "partial", partial), reply -> show(reply.optString("message")));
    }

    private void chooseSlot() {
        List<String> choices = new ArrayList<>();
        for (int number = 1; number <= LIMIT; number++) {
            JSONObject preset = find(ui.roster(), number);
            choices.add(number + "  ·  " + (preset == null ? "Empty" : preset.optString("name")));
        }
        ui.pick("Save party as", choices, this::show, index -> {
            JSONObject preset = find(ui.roster(), index + 1);
            if (preset == null) name(index + 1, "Party " + (index + 1), true);
            else ui.confirm("Replace party", "Replace " + preset.optString("name") + " with the mates you have called now?",
                this::show, () -> save(index + 1, preset.optString("name")));
        });
    }

    private void save(int number, String name) {
        try { ui.change("preset_save", args(number, "name", name).put("confirm", true), reply -> show(reply.optString("message"))); }
        catch (JSONException impossible) { throw new IllegalStateException(impossible); }
    }

    private void name(int number, String start, boolean saving) {
        String[] value = {start};
        ui.reset(saving ? "Name this party" : "Rename party");
        ui.addButton(ui.header, "Cancel", saving ? this::show : () -> details(number, ""), false);
        ui.addButton(ui.header, "Save", () -> {
            String chosen = value[0].trim();
            if (chosen.isEmpty()) { ui.message("Choose a name with 1–20 characters."); return; }
            if (saving) save(number, chosen);
            else ui.change("preset_rename", args(number, "name", chosen), reply -> details(number, reply.optString("message")));
        }, false).setContentDescription("Save party name");
        TextView field = text(ui.context, start, 16, GOLD);
        field.setGravity(android.view.Gravity.CENTER);
        field.setBackground(tile(ui.context, true));
        ui.row().addView(field, new LinearLayout.LayoutParams(0, dp(ui.context, 44), 1));
        ui.keyboard(start, 20, true, text -> {
            value[0] = text;
            field.setText(text.isEmpty() ? "Party name" : text);
            ui.message("");
        });
    }

    private void details(int number, String message) {
        JSONObject preset = find(ui.roster(), number);
        if (preset == null) { show(message); return; }
        String name = preset.optString("name");
        ui.reset(name);
        ui.addButton(ui.header, "Summon", () -> check(number), false).setContentDescription("Summon party " + name);
        ui.addButton(ui.header, "Parties", this::show, false);
        JSONArray members = CompanionPage.list(preset, "members");
        for (int i = 0; i < members.length(); i++) {
            JSONObject mate = CompanionPage.entry(members, i);
            final int index = i + 1;
            String sub = mate.optString("sub"), who = mate.optString("name");
            LinearLayout line = ui.row();
            TextView label = text(ui.context, index + "  " + who + "\n" + mate.optString("job") + (sub.isEmpty() ? "" : "/" + sub) + " · " + mate.optString("role"), 14, TEXT);
            label.setPadding(dp(ui.context, 6), 0, 0, 0);
            line.addView(label, new LinearLayout.LayoutParams(0, -2, 1.6f));
            move(line, number, index, "up", "↑", "Move " + who + " up", i > 0);
            move(line, number, index, "down", "↓", "Move " + who + " down", i < members.length() - 1);
            toggle(line, number, index, "gear", "Outfits", mate.optBoolean("gear", true), who);
            toggle(line, number, index, "rules", "Rules", mate.optBoolean("rules", true), who);
            move(line, number, index, "remove", "✕", "Remove " + who + " from this party", members.length() > 1);
        }
        ui.note("The order decides who joins first and which job an artifact quest looks at after your own.", MUTED);
        LinearLayout actions = ui.row();
        if (anyCalled()) ui.addButton(actions, "Replace…", () -> ui.confirm("Replace party",
            "Replace " + name + " with the mates you have called now?", () -> details(number, ""), () -> save(number, name)), true);
        ui.addButton(actions, "Rename", () -> name(number, name, false), true);
        ui.addButton(actions, "Delete…", () -> ui.confirm("Delete party", "Delete " + name + "? Your squadmates stay on the roster.",
            () -> details(number, ""), () -> ui.change("preset_delete", args(number), reply -> show(reply.optString("message")))), true).setTextColor(ALERT);
        ui.message(message);
    }

    private void move(LinearLayout line, int number, int index, String edit, String symbol, String description, boolean possible) {
        android.widget.Button button = ui.addButton(line, symbol, () -> edit(number, index, edit), true);
        button.setContentDescription(description);
        button.setEnabled(possible);
    }

    private void toggle(LinearLayout line, int number, int index, String edit, String label, boolean on, String who) {
        android.widget.Button button = ui.addButton(line, label + (on ? "\non" : "\noff"), () -> edit(number, index, edit), true);
        button.setTextSize(12);
        button.setContentDescription(label + " for " + who + (on ? " on" : " off"));
        button.setTextColor(on ? GOLD : MUTED);
    }

    private void edit(int number, int index, String edit) {
        try { ui.change("preset_order", args(number, "index", index).put("edit", edit), reply -> details(number, reply.optBoolean("ok") ? "" : reply.optString("message"))); }
        catch (JSONException impossible) { throw new IllegalStateException(impossible); }
    }
}
