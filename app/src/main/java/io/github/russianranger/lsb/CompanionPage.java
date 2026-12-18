package io.github.russianranger.lsb;

import android.content.Context;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.List;
import java.util.Locale;
import java.util.function.Consumer;
import org.json.JSONArray;
import org.json.JSONObject;
import static io.github.russianranger.lsb.CompanionStyle.*;

/** A heading, one line of feedback and a scrolling body. No child window ever takes focus from the game. */
abstract class CompanionPage extends LinearLayout implements CompanionPanel {
    final Context context;
    final Host host;
    final LinearLayout header, body;
    final ScrollView scroll;
    final TextView feedback;
    int page;

    CompanionPage(Context context, Host host) {
        super(context);
        this.context = context;
        this.host = host;
        setOrientation(VERTICAL);
        header = new LinearLayout(context);
        header.setGravity(Gravity.CENTER_VERTICAL);
        addView(header, new LayoutParams(-1, -2));
        feedback = text(context, "", 14, GOLD);
        feedback.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        addView(feedback, new LayoutParams(-1, -2));
        scroll = new ScrollView(context);
        body = new LinearLayout(context);
        body.setOrientation(VERTICAL);
        scroll.addView(body);
        addView(scroll, new LayoutParams(-1, 0, 1));
    }

    /** A tap may only act while its own page is still shown and no other request is waiting. */
    abstract void tapped(Runnable action);

    final void message(String value) {
        feedback.setText(value);
        feedback.setTextColor(GOLD);
        feedback.setVisibility(value.isEmpty() ? GONE : VISIBLE);
    }

    void reset(String caption) {
        page++;
        header.removeAllViews();
        body.removeAllViews();
        scroll.scrollTo(0, 0);
        message("");
        if (!caption.isEmpty()) header.addView(title(context, caption), new LayoutParams(0, -2, 1));
    }

    final LinearLayout row() {
        LinearLayout line = new LinearLayout(context);
        line.setGravity(Gravity.CENTER_VERTICAL);
        line.setBaselineAligned(false);
        body.addView(line, new LayoutParams(-1, -2));
        return line;
    }

    final TextView note(String value, int color) {
        TextView text = text(context, value, 15, color);
        int padding = dp(context, 6);
        text.setPadding(padding, padding, padding, padding);
        body.addView(text, new LayoutParams(-1, -2));
        return text;
    }

    final Button addButton(LinearLayout parent, String label, Runnable action, boolean expand) {
        int shown = page;
        Button control = button(context, label, () -> { if (page == shown) tapped(action); });
        LayoutParams bounds = expand ? new LayoutParams(0, -1, 1) : new LayoutParams(-2, -2);
        bounds.setMargins(dp(context, 2), dp(context, 2), dp(context, 2), dp(context, 2));
        parent.addView(control, bounds);
        return control;
    }

    /** One full-width row that opens something. Long names wrap instead of shrinking. */
    final Button option(String label, Runnable action) {
        Button control = addButton(row(), label, action, true);
        control.setGravity(Gravity.CENTER_VERTICAL | Gravity.START);
        control.setPadding(dp(context, 10), dp(context, 6), dp(context, 10), dp(context, 6));
        return control;
    }

    final void confirm(String label, String description, Runnable back, Runnable action) {
        reset("Confirm");
        note(description, TEXT);
        LinearLayout buttons = row();
        addButton(buttons, "Cancel", back, true);
        addButton(buttons, label, action, true).setTextColor(GOLD);
    }

    final int columns(int width) {
        float scale = Math.max(1f, getResources().getConfiguration().fontScale);
        return Math.max(1, Math.min(5, (int) (getResources().getConfiguration().screenWidthDp / (width * scale))));
    }

    final void pick(String caption, List<String> choices, Runnable back, Consumer<Integer> selected) {
        reset(caption);
        addButton(header, "Cancel", back, false);
        int longest = 0;
        for (String choice : choices) longest = Math.max(longest, choice.length());
        int count = columns(longest > 24 ? 240 : longest > 12 ? 150 : 96);
        LinearLayout line = null;
        for (int i = 0; i < choices.size(); i++) {
            final int index = i;
            if (i % count == 0) line = row();
            addButton(line, choices.get(i), () -> selected.accept(index), true);
        }
        while (line != null && line.getChildCount() < count) line.addView(new View(context), new LayoutParams(0, 1, 1));
    }

    /** Letters on the panel itself, because a system keyboard would cover and pause the game. */
    final void keyboard(String start, int limit, boolean digits, Consumer<String> changed) {
        String[] value = {start};
        String[] rows = digits ? new String[]{"1234567890", "QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM"} : new String[]{"QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM"};
        for (String letters : rows) {
            LinearLayout line = row();
            for (char letter : letters.toCharArray()) {
                String key = Character.toString(letter);
                Button button = addButton(line, key, () -> {
                    if (value[0].length() >= limit) return;
                    boolean upper = value[0].isEmpty() || value[0].endsWith(" ");
                    value[0] += upper ? key : key.toLowerCase(Locale.ROOT);
                    changed.accept(value[0]);
                }, true);
                button.setPadding(0, 0, 0, 0);
                button.setMinHeight(dp(context, 42));
            }
            if (!letters.startsWith("Z")) continue;
            if (digits) addButton(line, "Space", () -> {
                if (value[0].isEmpty() || value[0].endsWith(" ") || value[0].length() >= limit) return;
                value[0] += " ";
                changed.accept(value[0]);
            }, true).setPadding(0, 0, 0, 0);
            addButton(line, "⌫", () -> {
                if (!value[0].isEmpty()) value[0] = value[0].substring(0, value[0].length() - 1);
                changed.accept(value[0]);
            }, true).setContentDescription("Backspace");
        }
    }

    static JSONArray list(JSONObject source, String key) {
        JSONArray value = source == null ? null : source.optJSONArray(key);
        return value == null ? new JSONArray() : value;
    }

    static JSONObject entry(JSONArray list, int index) {
        JSONObject value = list.optJSONObject(index);
        return value == null ? new JSONObject() : value;
    }

    /** Rounded up, so a shown minute is never shorter than the real wait. */
    static String time(int seconds) {
        int minutes = (seconds + 59) / 60;
        if (minutes < 60) return minutes + " min";
        return minutes / 60 + " h" + (minutes % 60 == 0 ? "" : " " + minutes % 60 + " min");
    }

    static String clock(int seconds) { return seconds / 60 + ":" + String.format(Locale.ROOT, "%02d", seconds % 60); }

    static String capital(String value) {
        return value.isEmpty() ? value : Character.toUpperCase(value.charAt(0)) + value.substring(1);
    }
}
