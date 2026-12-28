package io.github.russianranger.lsb;

import android.content.Context;
import android.graphics.Typeface;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import java.text.NumberFormat;
import java.util.Locale;

import static io.github.russianranger.lsb.CompanionStyle.*;

/** Live carried items. All item use and movement remain in FFXI's normal item window. */
final class CompanionInventory extends LinearLayout implements CompanionPanel {
    private final Host host;
    private final Keys input;
    private final TextView summary;
    private final Button refresh;
    private final ScrollView scroll;
    private final LinearLayout items;
    private final LinearLayout filters;
    private final String[] categories = {"All", "Equipped", "Stacks"};
    private final Runnable poll = this::load;
    private int filter;
    private int columns;
    private boolean running, waiting;
    private JSONObject inventory;

    CompanionInventory(Context c, Host host, Keys input) {
        super(c);
        this.host = host;
        this.input = input;
        setOrientation(VERTICAL);
        LinearLayout header = new LinearLayout(c);
        header.setGravity(Gravity.CENTER_VERTICAL);
        summary = text(c, "Reading inventory…", 15, GOLD);
        summary.setPadding(dp(c, 5), 0, dp(c, 5), 0);
        header.addView(summary, new LayoutParams(0, -2, 1));
        refresh = button(c, "Refresh", this::load);
        header.addView(refresh);
        addView(header);
        filters = new LinearLayout(c);
        filters.setBaselineAligned(false);
        for (int i = 0; i < categories.length; i++) {
            int index = i;
            Button button = button(c, categories[i], () -> {
                filter = index;
                render();
                scrollToTop();
            });
            addCell(filters, button, i);
        }
        addCell(filters, button(c, "FFXI items", this::openItems), categories.length);
        addView(filters);
        scroll = new ScrollView(c);
        items = new LinearLayout(c);
        items.setOrientation(VERTICAL);
        scroll.addView(items);
        addView(scroll, new LayoutParams(-1, 0, 1));
    }

    private void openItems() {
        if (!input.shortcut('i')) summary.setText("Return to the game, close any menu and try again.");
    }

    private void scrollToTop() { scroll.scrollTo(0, 0); }

    private void addCell(LinearLayout parent, View view, int column) {
        LayoutParams layout = new LayoutParams(0, -1, 1);
        layout.topMargin = dp(getContext(), 4);
        if (column > 0) layout.leftMargin = dp(getContext(), 4);
        parent.addView(view, layout);
    }

    @Override public void start() {
        running = true;
        load();
    }

    @Override public void stop() {
        running = waiting = false;
        removeCallbacks(poll);
        inventory = null;
        items.removeAllViews();
        summary.setText("");
    }

    private void unavailable(String hint) {
        inventory = null;
        filters.setVisibility(GONE);
        summary.setText("Inventory");
        items.removeAllViews();
        TextView message = text(getContext(), hint, 16, MUTED);
        int pad = dp(getContext(), 12);
        message.setPadding(pad, pad, pad, pad);
        items.addView(message);
        items.addView(button(getContext(), "Open items in FFXI", this::openItems));
        scrollToTop();
    }

    private void load() {
        if (!running || waiting) return;
        removeCallbacks(poll);
        if (host.supports("storage")) { host.reopen(); return; }
        if (!host.extended()) {
            boolean connected = host.connected();
            unavailable(connected
                ? "For a live bag here, build and deploy your solo server with this launcher. In step 3, keep your current player data."
                : "Sign in to a managed solo world for live bag contents. You can open the item menu on the game screen now.");
            if (!connected) postDelayed(poll, 5000);
            return;
        }
        waiting = true;
        refresh.setEnabled(false);
        host.request("inventory", "", new JSONObject(), (reply, error) -> {
            if (!running) return;
            waiting = false;
            refresh.setEnabled(true);
            if (reply == null || !reply.optBoolean("ok")) {
                unavailable(reply == null ? error : reply.optString("message", "Enter the world to view your inventory."));
            } else {
                try {
                    JSONObject next = reply.getJSONObject("inventory");
                    validate(next);
                    if (inventory == null || !next.toString().equals(inventory.toString())) {
                        if (inventory == null || !next.getString("character").equals(inventory.getString("character"))) {
                            filter = 0;
                            scrollToTop();
                        }
                        inventory = next;
                        render();
                    }
                } catch (JSONException invalid) {
                    unavailable("Incomplete bag data. Refresh to try again.");
                }
            }
            postDelayed(poll, 5000);
        });
    }

    private static void validate(JSONObject snapshot) throws JSONException {
        int capacity = snapshot.getInt("capacity");
        JSONArray bag = snapshot.getJSONArray("items");
        if (capacity < 1 || capacity > 255 || bag.length() > capacity || snapshot.getLong("gil") < 0
            || snapshot.getString("character").isEmpty()) throw new JSONException("Invalid bag");
        boolean[] slots = new boolean[capacity + 1];
        for (int i = 0; i < bag.length(); i++) {
            JSONObject entry = bag.getJSONObject(i);
            int slot = entry.getInt("slot");
            if (slot < 1 || slot > capacity || slots[slot] || entry.getInt("id") < 1
                || entry.getInt("quantity") < 1 || entry.getString("name").isEmpty()) {
                throw new JSONException("Invalid item");
            }
            slots[slot] = true;
        }
    }

    @Override protected void onMeasure(int widthSpec, int heightSpec) {
        float scale = Math.max(1, getResources().getConfiguration().fontScale);
        int count = Math.max(1, Math.min(3, (int)(MeasureSpec.getSize(widthSpec) / (dp(getContext(), 205) * scale))));
        if (columns != count) {
            columns = count;
            render();
        }
        super.onMeasure(widthSpec, heightSpec);
    }

    private void render() {
        if (inventory == null || columns < 1) return;
        Context c = getContext();
        JSONArray bag = inventory.optJSONArray("items");
        String gil = NumberFormat.getIntegerInstance(Locale.US).format(inventory.optLong("gil"));
        summary.setText(inventory.optString("character") + "   ·   Bag " + bag.length() + " / "
            + inventory.optInt("capacity") + "   ·   " + gil + " gil");
        filters.setVisibility(VISIBLE);
        for (int i = 0; i < categories.length; i++) {
            Button button = (Button) filters.getChildAt(i);
            button.setSelected(i == filter);
            button.setBackground(tile(c, i == filter));
            button.setTextColor(i == filter ? GOLD : TEXT);
        }
        items.removeAllViews();
        LinearLayout row = null;
        int shown = 0;
        for (int i = 0; i < bag.length(); i++) {
            JSONObject item = bag.optJSONObject(i);
            boolean worn = item.optBoolean("equipped");
            int quantity = item.optInt("quantity");
            if ((filter == 1 && !worn) || (filter == 2 && quantity == 1)) continue;
            if (shown % columns == 0) {
                row = new LinearLayout(c);
                row.setBaselineAligned(false);
                row.setGravity(Gravity.CENTER_VERTICAL);
                items.addView(row);
            }
            LinearLayout entry = new LinearLayout(c);
            entry.setBackground(tile(c, false));
            entry.setGravity(Gravity.CENTER_VERTICAL);
            int pad = dp(c, 7);
            entry.setPadding(pad, pad, pad, pad);
            entry.setMinimumHeight(dp(c, 49));
            int slot = item.optInt("slot");
            String name = item.optString("name").replace('_', ' ').trim();
            if (!name.isEmpty()) name = Character.toUpperCase(name.charAt(0)) + name.substring(1);
            entry.addView(text(c, String.valueOf(slot), 13, MUTED), new LayoutParams(dp(c, 24), -2));
            TextView title = text(c, name + (worn ? "\nEquipped" : ""), 15, worn ? BLUE : TEXT);
            entry.addView(title, new LayoutParams(0, -2, 1));
            TextView count = text(c, " ×" + quantity, 14, GOLD);
            count.setTypeface(Typeface.DEFAULT_BOLD);
            entry.addView(count);
            entry.setContentDescription("Slot " + slot + ", " + name + ", quantity " + quantity + (worn ? ", equipped" : ""));
            addCell(row, entry, shown % columns);
            shown++;
        }
        if (shown == 0) {
            String[] empty = {"Your bag is empty.", "No items in this bag are equipped.", "No stacks have more than one item."};
            TextView note = text(c, empty[filter], 16, MUTED);
            note.setPadding(dp(c, 8), dp(c, 14), 0, 0);
            items.addView(note);
        } else {
            while (row.getChildCount() < columns) addCell(row, new View(c), row.getChildCount());
        }
    }
}
