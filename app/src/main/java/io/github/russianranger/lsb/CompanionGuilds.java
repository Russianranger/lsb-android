package io.github.russianranger.lsb;

import android.content.Context;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.text.NumberFormat;
import java.util.Locale;
import org.json.JSONArray;
import org.json.JSONObject;
import static io.github.russianranger.lsb.CompanionStyle.*;

/** What the guilds want today. Signing, trading and shopping stay with the representatives in the game. */
final class CompanionGuilds extends CompanionPage {
    private boolean running, waiting;
    private JSONObject data;
    private int open = -1;
    private final Runnable retry = this::load;

    CompanionGuilds(Context context, Host host) { super(context, host); }

    @Override public void start() {
        running = true;
        load();
    }

    @Override public void stop() {
        running = waiting = false;
        data = null;
        open = -1;
        removeCallbacks(retry);
        reset("");
    }

    @Override void tapped(Runnable action) { if (running && !waiting) action.run(); }

    private void unavailable(String reason, boolean again) {
        data = null;
        reset("Guilds");
        addButton(header, "Refresh", this::load, false);
        message(reason);
        if (again) postDelayed(retry, 5000);
    }

    /** Read on demand. Opening or refreshing this page never delivers stock or resets a tally. */
    private void load() {
        if (!running || waiting) return;
        removeCallbacks(retry);
        if (!host.connected()) { unavailable("Sign in to a managed Solo World to see your guild contracts.", true); return; }
        if (!host.supports("guilds")) {
            unavailable("This world was built by an earlier launcher. Build and deploy it again, keeping your current player data, to see your guilds here.", false);
            return;
        }
        waiting = true;
        message("Reading the guilds…");
        host.request("guilds", "", new JSONObject(), (reply, error) -> {
            if (!running) return;
            waiting = false;
            JSONObject next = reply == null ? null : reply.optJSONObject("data");
            if (reply == null || !reply.optBoolean("ok") || next == null) {
                unavailable(reply == null ? error : reply.optString("message", "Enter the world to see your guilds."), true);
                return;
            }
            data = next;
            draw();
        });
    }

    private static String number(long value) { return NumberFormat.getIntegerInstance(Locale.US).format(value); }

    private void draw() {
        reset(data.optString("character"));
        addButton(header, "Refresh", this::load, false);
        note("Guild Points reset in " + time(data.optInt("pointsReset")) + "   ·   New shop stock in " + time(data.optInt("delivery"))
            + "   ·   " + data.optString("day") + " " + data.optInt("hour") + ":" + String.format(Locale.ROOT, "%02d", data.optInt("minute")), BLUE);
        JSONArray ventures = list(data, "ventures");
        if (ventures.length() > 0) {
            StringBuilder line = new StringBuilder("Ventures  ·  ");
            for (int i = 0; i < ventures.length(); i++) {
                JSONObject venture = entry(ventures, i);
                line.append(i == 0 ? "" : "   ").append(venture.optString("name")).append(' ')
                    .append(venture.optInt("seconds") == 0 ? "is back" : "in " + time(venture.optInt("seconds")));
            }
            note(line.toString(), GOLD);
        }
        JSONArray guilds = list(data, "guilds");
        int count = Math.min(2, columns(230));
        LinearLayout line = null;
        for (int i = 0; i < guilds.length(); i++) {
            JSONObject guild = entry(guilds, i);
            final int index = i;
            if (i % count == 0) line = row();
            android.widget.Button tile = addButton(line, summary(guild), () -> { open = open == index ? -1 : index; draw(); }, true);
            tile.setTextSize(13);
            tile.setBackground(CompanionStyle.tile(context, open == index));
            tile.setTextColor("none".equals(guild.optString("contract")) ? MUTED : guild.optInt("remaining") > 0 ? TEXT : BLUE);
            if (open >= 0 && (i % count == count - 1 || i == guilds.length() - 1) && open <= i && open > i - count) details(entry(guilds, open));
        }
        while (line != null && line.getChildCount() < count) line.addView(new android.view.View(context), new LayoutParams(0, 1, 1));
    }

    private static String summary(JSONObject guild) {
        String head = guild.optString("name") + "  ·  " + guild.optString("rankName") + " " + guild.optString("skill");
        if ("none".equals(guild.optString("contract"))) return head + "\nNo contract";
        if (guild.optBoolean("waiting")) return head + "\nNew contract, trades start tomorrow";
        if (guild.optInt("remaining") == 0) return head + "\nDone for today";
        return head + "\n" + capital(guild.optString("itemName")) + "  ×" + guild.optInt("held") + "  ·  " + number(guild.optInt("remaining")) + " left";
    }

    private void details(JSONObject guild) {
        StringBuilder text = new StringBuilder();
        String contract = guild.optString("contract");
        if ("none".equals(contract)) {
            text.append(guild.optBoolean("canSign") ? "You can sign a contract with this guild's representative."
                : "Contracts open at Novice. Take the rank tests of this guild first.");
        } else {
            text.append("primary".equals(contract) ? "First contract" : "Additional contract").append("   ·   ").append(number(guild.optLong("points"))).append(" points");
            if (guild.optBoolean("waiting")) text.append("\nYou changed guilds today. Trades start after the next reset.");
            else text.append("\nToday's item: ").append(capital(guild.optString("itemName"))).append(", you hold ").append(guild.optInt("held"))
                .append(" in all storage\nStill accepted today: ").append(number(guild.optInt("remaining"))).append(" points");
        }
        JSONObject shop = guild.optJSONObject("shop");
        if (shop != null) {
            text.append("\nShop: ").append(shop.optString("name")).append(", ").append(shop.optString("place")).append(", ")
                .append(shop.optInt("opens")).append(":00–").append(shop.optInt("closes")).append(":00")
                .append(shop.optBoolean("open") ? ", closes in " : ", opens in ").append(time(shop.optInt("changes")));
            if (!shop.optString("holiday").isEmpty()) text.append(", closed on ").append(shop.optString("holiday"));
        }
        TextView view = note(text.toString(), TEXT);
        view.setBackground(CompanionStyle.tile(context, true));
        int pad = dp(context, 10);
        view.setPadding(pad, pad, pad, pad);
    }
}
