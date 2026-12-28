package io.github.russianranger.lsb;

import android.content.Context;
import android.view.Gravity;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.text.NumberFormat;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import static io.github.russianranger.lsb.CompanionStyle.*;

/** Every container the character can open here. The map moves the real items and answers with what changed. */
final class CompanionStorage extends CompanionPage {
    private static final String[] FILTERS = {"All", "Gear", "Stacks", "Equipped"};
    private final Keys input;
    private final Runnable retry = () -> load("");
    private boolean running, waiting;
    private JSONObject storage, box;
    private String session = "", search = "";
    private int shown, filter;

    CompanionStorage(Context context, Host host, Keys input) {
        super(context, host);
        this.input = input;
    }

    @Override public void start() {
        running = true;
        load("");
    }

    @Override public void stop() {
        running = waiting = false;
        storage = box = null;
        session = search = "";
        shown = filter = 0;
        removeCallbacks(retry);
        reset("");
    }

    @Override void tapped(Runnable action) { if (running && !waiting) action.run(); }

    private void unavailable(String reason) {
        storage = box = null;
        session = "";
        reset("Inventory");
        addButton(header, "Refresh", () -> load(""), false);
        message(reason);
        addButton(row(), "Open items in FFXI", this::openItems, true);
        postDelayed(retry, 5000);
    }

    private void openItems() {
        if (!input.shortcut('i')) message("Return to the game, close any menu and try again.");
    }

    private static JSONObject args(String key, Object value) {
        try { return new JSONObject().put(key, value); }
        catch (JSONException impossible) { throw new IllegalStateException(impossible); }
    }

    /** Containers change only when the player acts, so this page never polls while it is showing items. */
    private void load(String note) {
        if (!running || waiting) return;
        removeCallbacks(retry);
        if (!host.supports("storage")) { unavailable("Sign in to a managed Solo World to see your items."); return; }
        waiting = true;
        message("Reading your items…");
        JSONObject args = search.isEmpty() ? args("from", shown) : args("name", search);
        host.request("storage", "", args, (reply, error) -> {
            if (!running) return;
            waiting = false;
            JSONObject next = reply == null ? null : reply.optJSONObject("storage");
            if (reply == null || !reply.optBoolean("ok") || next == null) {
                unavailable(reply == null ? error : reply.optString("message", "Enter the world to see your items."));
                return;
            }
            if (storage != null && !next.optString("character").equals(storage.optString("character"))) {
                // Another character signed in. Its first container is its own bag.
                storage = null;
                boolean again = shown != 0 || !search.isEmpty();
                shown = 0;
                search = "";
                if (again) { load(""); return; }
            }
            session = reply.optString("context");
            storage = next;
            box = next.optJSONObject("container");
            draw(note);
        });
    }

    private JSONObject place(int id) {
        JSONArray places = list(storage, "containers");
        for (int i = 0; i < places.length(); i++) if (entry(places, i).optInt("id", -1) == id) return entry(places, i);
        return new JSONObject();
    }

    private static int free(JSONObject place) { return place.optInt("capacity") - place.optInt("used"); }

    private void draw(String note) {
        if (storage == null) return;
        boolean searching = !search.isEmpty();
        reset(storage.optString("character") + "  ·  " + NumberFormat.getIntegerInstance(Locale.US).format(storage.optLong("gil")) + " gil");
        addButton(header, "Refresh", () -> load(""), false);
        LinearLayout tools = row();
        JSONObject here = place(shown);
        addButton(tools, (searching ? "Everywhere" : here.optString("name") + "  " + here.optInt("used") + "/" + here.optInt("capacity")) + "  ▾", this::choosePlace, true)
            .setContentDescription("Container, " + (searching ? "all open containers" : here.optString("name")));
        addButton(tools, searching ? "“" + search + "”" : "Search", this::search, true).setContentDescription("Search items");
        addButton(tools, "FFXI items", this::openItems, true);
        if (!searching) {
            LinearLayout filters = row();
            for (int i = 0; i < FILTERS.length; i++) {
                final int index = i;
                Button choice = addButton(filters, FILTERS[i], () -> { filter = index; draw(""); }, true);
                choice.setSelected(filter == i);
                choice.setBackground(tile(context, filter == i));
                choice.setTextColor(filter == i ? GOLD : TEXT);
            }
        }
        JSONArray items = searching ? list(storage, "results") : list(box, "items");
        if (!searching && box != null && !box.optBoolean("open")) note(box.optString("reason") + ".", MUTED);
        int count = Math.min(3, columns(205)), drawn = 0;
        LinearLayout line = null;
        for (int i = 0; i < items.length(); i++) {
            JSONObject item = entry(items, i);
            boolean worn = item.optBoolean("equipped");
            int quantity = item.optInt("quantity");
            if (!searching && (filter == 1 && !item.optBoolean("gear") || filter == 2 && quantity == 1 || filter == 3 && !worn)) continue;
            if (drawn++ % count == 0) line = row();
            String detail = searching ? item.optString("place") : "";
            for (String extra : new String[]{item.optString("held"), item.optString("note")}) {
                if (!extra.isEmpty()) detail += (detail.isEmpty() ? "" : ", ") + extra;
            }
            String name = capital(item.optString("name"));
            Button button = addButton(line, name + (quantity > 1 ? "  ×" + quantity : "") + (detail.isEmpty() ? "" : "\n" + detail), () -> open(item), true);
            button.setGravity(Gravity.CENTER_VERTICAL | Gravity.START);
            button.setTextSize(14);
            button.setTextColor(item.optString("held").isEmpty() ? TEXT : BLUE);
            button.setContentDescription("Slot " + item.optInt("slot") + ", " + name + ", quantity " + quantity + (detail.isEmpty() ? "" : ", " + detail));
        }
        while (line != null && line.getChildCount() < count) line.addView(new android.view.View(context), new LayoutParams(0, 1, 1));
        if (drawn == 0) note(searching ? "Nothing with that name in an open container." : items.length() == 0 ? "This container is empty." : "No item here fits this filter.", MUTED);
        message(note);
    }

    private void choosePlace() {
        reset("Containers");
        addButton(header, "Cancel", () -> draw(""), false);
        JSONArray places = list(storage, "containers");
        int count = Math.max(2, Math.min(3, columns(150)));
        LinearLayout line = null;
        for (int i = 0; i < places.length(); i++) {
            JSONObject place = entry(places, i);
            if (i % count == 0) line = row();
            boolean open = place.optBoolean("open");
            Button button = addButton(line, place.optString("name") + "\n" + (open ? place.optInt("used") + " / " + place.optInt("capacity") : place.optString("reason")), () -> {
                shown = place.optInt("id");
                search = "";
                filter = 0;
                load("");
            }, true);
            button.setTextSize(14);
            button.setEnabled(open);
        }
        while (line != null && line.getChildCount() < count) line.addView(new android.view.View(context), new LayoutParams(0, 1, 1));
    }

    private void search() {
        String[] value = {search};
        reset("Search open containers");
        addButton(header, "Cancel", () -> draw(""), false);
        addButton(header, "Search", () -> { search = value[0].trim(); load(""); }, false).setContentDescription("Start search");
        TextView field = text(context, search.isEmpty() ? "Part of a name" : search, 16, GOLD);
        field.setGravity(Gravity.CENTER);
        field.setBackground(tile(context, true));
        row().addView(field, new LayoutParams(0, dp(context, 42), 1));
        keyboard(search, 24, true, text -> {
            value[0] = text;
            field.setText(text.isEmpty() ? "Part of a name" : text);
        });
    }

    private void open(JSONObject item) {
        int from = item.optInt("container", shown), quantity = item.optInt("quantity");
        reset(capital(item.optString("name")) + (quantity > 1 ? "  ×" + quantity : ""));
        addButton(header, "Back", () -> draw(""), false);
        String detail = place(from).optString("name") + ", slot " + item.optInt("slot");
        if (!item.optString("note").isEmpty()) detail += "   ·   " + item.optString("note");
        note(detail, MUTED);
        if (!item.optString("held").isEmpty()) {
            note(item.optString("held") + ". Free it in the game before moving it.", TEXT);
            return;
        }
        note("Move to", GOLD);
        List<String> closed = new ArrayList<>();
        JSONArray places = list(storage, "containers");
        int count = Math.max(2, Math.min(4, columns(130))), drawn = 0;
        LinearLayout line = null;
        for (int i = 0; i < places.length(); i++) {
            JSONObject place = entry(places, i);
            if (place.optInt("id") == from || place.optBoolean("gearOnly") && !item.optBoolean("gear")) continue;
            if (!place.optBoolean("open")) { closed.add(place.optString("name")); continue; }
            if (drawn++ % count == 0) line = row();
            Button button = addButton(line, place.optString("name") + "\n" + (free(place) > 0 ? free(place) + " free" : "full"), () -> amount(item, from, place, quantity), true);
            button.setContentDescription("Move to " + place.optString("name") + ", " + free(place) + " free slots");
            button.setTextColor(free(place) > 0 ? TEXT : MUTED);
        }
        while (line != null && line.getChildCount() < count) line.addView(new android.view.View(context), new LayoutParams(0, 1, 1));
        if (drawn == 0) note("No other container is open here.", TEXT);
        if (!closed.isEmpty()) note("Closed here: " + android.text.TextUtils.join(", ", closed), MUTED);
    }

    private void amount(JSONObject item, int from, JSONObject place, int amount) {
        int quantity = item.optInt("quantity");
        String name = capital(item.optString("name"));
        reset(name + "  →  " + place.optString("name"));
        addButton(header, "Back", () -> open(item), false);
        if (quantity > 1) {
            TextView value = text(context, amount + " of " + quantity, 20, GOLD);
            value.setGravity(Gravity.CENTER);
            row().addView(value, new LayoutParams(0, dp(context, 40), 1));
            LinearLayout steps = row(), jumps = row();
            for (int step : new int[]{-10, -1, 1, 10}) {
                int next = Math.max(1, Math.min(quantity, amount + step));
                Button button = addButton(steps, step > 0 ? "+" + step : "−" + -step, () -> amount(item, from, place, next), true);
                button.setContentDescription((step > 0 ? "Add " : "Remove ") + Math.abs(step));
                button.setEnabled(next != amount);
            }
            addButton(jumps, "One", () -> amount(item, from, place, 1), true);
            addButton(jumps, "Half", () -> amount(item, from, place, Math.max(1, quantity / 2)), true);
            addButton(jumps, "Full stack", () -> amount(item, from, place, quantity), true);
        } else note("Move this item to " + place.optString("name") + "?", TEXT);
        addButton(row(), quantity > 1 ? "Move " + amount : "Move", () -> move(item, from, place.optInt("id"), amount), true).setTextColor(GOLD);
    }

    private void move(JSONObject item, int from, int to, int amount) {
        JSONObject args;
        try {
            args = new JSONObject().put("from", from).put("slot", item.getInt("slot")).put("item", item.getInt("id"))
                .put("stamp", item.getString("stamp")).put("quantity", amount).put("to", to);
        } catch (JSONException invalid) { load("This item could not be identified. Choose it again."); return; }
        waiting = true;
        message("Moving in the game…");
        host.request("storage_move", session, args, (reply, error) -> {
            if (!running) return;
            waiting = false;
            // Without an answer the move may still have happened. Read the real containers before anything else.
            if (reply == null) { load(error); return; }
            JSONArray changed = reply.optJSONArray("changed");
            if (changed == null || !search.isEmpty()) { load(reply.optString("message")); return; }
            JSONArray places = list(storage, "containers");
            for (int i = 0; i < changed.length(); i++) {
                JSONObject fresh = entry(changed, i);
                for (int j = 0; j < places.length(); j++) if (entry(places, j).optInt("id") == fresh.optInt("id")) {
                    try { places.put(j, fresh); } catch (JSONException impossible) { throw new IllegalStateException(impossible); }
                }
                if (fresh.optInt("id") == shown) box = fresh;
            }
            draw(reply.optString("message"));
            feedback.setTextColor(reply.optBoolean("ok") ? GOLD : ALERT);
        });
    }
}
