package io.github.russianranger.lsb;

import android.text.TextUtils;
import android.widget.Button;
import android.widget.LinearLayout;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import static io.github.russianranger.lsb.CompanionStyle.*;

/** Outfits copy base items the character owns. The originals never leave their owner. */
final class CompanionOutfits {
    private final CompanionSquad ui;
    private final int slot;

    CompanionOutfits(CompanionSquad ui, int slot) { this.ui = ui; this.slot = slot; }

    private JSONObject args(String set) {
        try { return ui.at(slot).put("set", set); }
        catch (JSONException impossible) { throw new IllegalStateException(impossible); }
    }

    void show(String set) { ui.read("outfit", args(set), reply -> draw(reply, set)); }

    private void draw(JSONObject reply, String set) {
        JSONObject data = reply.optJSONObject("data");
        if (data == null || !data.has("pieces")) {
            if (!reply.optBoolean("ok") && data == null && !reply.optString("message").isEmpty()) {
                ui.details(slot);
                ui.message(reply.optString("message"));
            } else show(set);
            return;
        }
        ui.reset(data.optString("name") + "  ·  " + data.optString("job") + " " + data.optInt("level"));
        ui.addButton(ui.header, "Back", () -> ui.details(slot), false);
        LinearLayout tabs = ui.row();
        JSONArray sets = CompanionPage.list(data, "sets");
        for (int i = 0; i < sets.length(); i++) {
            JSONObject entry = CompanionPage.entry(sets, i);
            boolean shown = set.equals(entry.optString("id"));
            Button tab = ui.addButton(tabs, entry.optString("title") + "\n" + entry.optInt("count"), () -> show(entry.optString("id")), true);
            tab.setTextSize(13);
            tab.setContentDescription(entry.optString("title") + " outfit, " + entry.optInt("count") + " items");
            tab.setBackground(tile(ui.context, shown));
            tab.setTextColor(shown ? GOLD : TEXT);
        }
        ui.note("combat".equals(set) ? "Worn in every fight, and whenever no other outfit applies. Ranked for " + data.optString("style") + "."
            : "Replaces only the pieces set here. Ranked for " + data.optString("style") + ".", MUTED);
        LinearLayout tools = ui.row();
        boolean better = false;
        JSONArray pieces = CompanionPage.list(data, "pieces");
        for (int i = 0; i < pieces.length(); i++) better |= CompanionPage.entry(pieces, i).optInt("best") > 0;
        Button best = ui.addButton(tools, "Use suggestions", () -> ui.confirm("Use suggestions",
            "Fill this outfit with the suggested items you own? Every other outfit stays as it is.", () -> show(set), () -> edit(set, "best", 0, 0)), true);
        best.setEnabled(better);
        ui.addButton(tools, "Copy my gear", () -> ui.confirm("Copy my gear", "Replace this outfit with the eligible items you are wearing?",
            () -> show(set), () -> edit(set, "worn", 0, 0)), true).setContentDescription("Copy my worn gear");
        ui.addButton(tools, "Clear", () -> ui.confirm("Clear outfit", "Remove every item from this outfit?",
            () -> show(set), () -> edit(set, "clear", 0, 0)), true);
        for (int i = 0; i < pieces.length(); i++) {
            JSONObject piece = CompanionPage.entry(pieces, i);
            int equip = piece.optInt("equip"), item = piece.optInt("item");
            String name = item > 0 ? CompanionPage.capital(piece.optString("name")) : "combat".equals(set) ? "Template" : "Same as combat";
            String hint = !piece.optString("problem").isEmpty() ? "\n" + piece.optString("problem")
                : piece.optInt("best") > 0 ? "\nSuggested: " + CompanionPage.capital(piece.optString("bestName")) + "  ·  "
                + TextUtils.join(", ", CompanionParties.lines(piece, "reasons")) : "";
            ui.option(piece.optString("title") + "  ·  " + name + hint, () -> candidates(set, equip))
                .setTextColor(piece.optString("problem").isEmpty() ? TEXT : ALERT);
        }
        ui.message(reply.optString("message"));
    }

    private void candidates(String set, int equip) {
        try {
            ui.read("outfit", args(set).put("equip", equip), reply -> {
                JSONObject data = reply.optJSONObject("data");
                if (data == null || !reply.optBoolean("ok")) { show(set); return; }
                ui.reset(data.optString("piece") + "  ·  " + data.optString("title"));
                ui.addButton(ui.header, "Back", () -> show(set), false);
                int worn = data.optInt("item");
                if (worn > 0) ui.option("combat".equals(set) ? "Remove this item" : "Use the combat piece", () -> edit(set, "piece", equip, 0));
                JSONArray items = CompanionPage.list(data, "candidates");
                for (int i = 0; i < items.length(); i++) {
                    JSONObject item = CompanionPage.entry(items, i);
                    List<String> reasons = CompanionParties.lines(item, "reasons");
                    String problem = item.optString("problem");
                    int id = item.optInt("item");
                    Button choice = ui.option((id == worn ? "✓  " : "") + CompanionPage.capital(item.optString("name")) + "  ·  Lv. " + item.optInt("level")
                        + "  ·  score " + item.optString("score") + "\n" + (problem.isEmpty() ? reasons.isEmpty() ? "No bonus for this style" : TextUtils.join(", ", reasons) : problem),
                        () -> edit(set, "piece", equip, id));
                    choice.setEnabled(problem.isEmpty());
                }
                if (items.length() == 0) ui.note("You own nothing this job can wear here at level " + data.optInt("level") + ".", MUTED);
            });
        } catch (JSONException impossible) { throw new IllegalStateException(impossible); }
    }

    private void edit(String set, String edit, int equip, int item) {
        try {
            JSONObject args = args(set).put("edit", edit);
            if ("piece".equals(edit)) args.put("equip", equip).put("item", item);
            ui.change("outfit_edit", args, reply -> {
                if (reply.optJSONObject("data") != null) draw(reply, set);
                else {
                    String problem = reply.optString("message");
                    ui.reset("Outfit not changed");
                    ui.note(problem, TEXT);
                    ui.addButton(ui.row(), "Back to the outfit", () -> show(set), true);
                }
            });
        } catch (JSONException impossible) { throw new IllegalStateException(impossible); }
    }
}
