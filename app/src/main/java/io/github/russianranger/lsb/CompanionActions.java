package io.github.russianranger.lsb;

import android.content.Context;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.function.BooleanSupplier;
import static io.github.russianranger.lsb.CompanionStyle.*;

/** Fixed FFXI shortcuts. No arbitrary text, stored macros or repeated actions. */
final class CompanionActions extends LinearLayout implements CompanionPanel {
    private final Host host;
    private final Keys input;
    private final TextView status;
    private final LinearLayout grid;
    private boolean active;
    private int columns;

    CompanionActions(Context c, Host host, Keys input) {
        super(c);
        this.host = host;
        this.input = input;
        setOrientation(VERTICAL);
        status = text(c, "Finish chat before using the game shortcuts.", 14, MUTED);
        status.setPadding(dp(c, 5), dp(c, 4), 0, dp(c, 4));
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        addView(status);
        ScrollView scroll = new ScrollView(c);
        grid = new LinearLayout(c);
        grid.setOrientation(VERTICAL);
        scroll.addView(grid);
        addView(scroll, new LayoutParams(-1, 0, 1));
    }

    @Override public void start() { active = true; }
    @Override public void stop() { active = false; }

    @Override protected void onMeasure(int width, int height) {
        float scale = Math.max(1f, getResources().getConfiguration().fontScale);
        int cells = Math.max(2, Math.min(4, (int)(MeasureSpec.getSize(width) / (dp(getContext(), 106) * scale))));
        if (cells != columns) {
            columns = cells;
            grid.removeAllViews();
            section("Commands",
                shortcut("Attack", 'a'), shortcut("Check", 'c'), shortcut("Rest", 'h'), shortcut("Items", 'i'),
                shortcut("Magic", 'm'), shortcut("Abilities", 'j'), shortcut("Weapon skills", 'w'), shortcut("Pet", 'b'),
                shortcut("Equipment", 'e'), command("Map", "/map"), command("Fish", "/fish"), command("Sit", "/sit"));
            section("Target",
                key("Self", 0xffbe), key("Party 2", 0xffbf), key("Party 3", 0xffc0), key("Party 4", 0xffc1),
                key("Party 5", 0xffc2), key("Party 6", 0xffc3), key("Nearest NPC", 0xffc5), key("Nearest player", 0xffc6));
            section("Menu", key("Confirm", 0xff0d), key("Back", 0xff1b));
        }
        super.onMeasure(width, height);
    }

    private void section(String heading, Button... controls) {
        Context c = getContext();
        grid.addView(title(c, heading));
        int count = Math.min(columns, controls.length);
        for (int index = 0; index < controls.length; index += count) {
            LinearLayout row = new LinearLayout(c);
            row.setBaselineAligned(false);
            for (int col = 0; col < count; col++) {
                LayoutParams cell = new LayoutParams(0, -1, 1);
                if (col > 0) cell.leftMargin = dp(c, 4);
                cell.bottomMargin = dp(c, 4);
                row.addView(index + col < controls.length ? controls[index + col] : new View(c), cell);
            }
            grid.addView(row);
        }
    }

    private Button touch(String label, BooleanSupplier send) {
        return button(getContext(), label, () -> {
            if (!active) return;
            boolean sent = send.getAsBoolean();
            status.setTextColor(sent ? BLUE : ALERT);
            status.setText(sent ? label + "  ·  Sent to FFXI" : "Return to the game and finish the previous action first.");
        });
    }

    private Button shortcut(String label, char letter) { return touch(label, () -> input.shortcut(letter)); }
    private Button command(String label, String command) { return touch(label, () -> host.command(command)); }
    private Button key(String label, int sym) { return touch(label, () -> input.key(sym)); }
}
