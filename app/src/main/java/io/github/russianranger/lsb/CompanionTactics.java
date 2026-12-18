package io.github.russianranger.lsb;

import android.widget.Button;
import android.widget.LinearLayout;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;
import java.util.function.IntConsumer;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import static io.github.russianranger.lsb.CompanionStyle.*;

/** Orders, behaviour and rules of one mate. Every word and number offered here comes from the running map. */
final class CompanionTactics {
    private final CompanionSquad ui;
    private final int slot;
    private JSONObject words;

    CompanionTactics(CompanionSquad ui, int slot) { this.ui = ui; this.slot = slot; }

    private static JSONObject put(JSONObject target, String key, Object value) {
        try { return target.put(key, value); }
        catch (JSONException impossible) { throw new IllegalStateException(impossible); }
    }

    private static JSONObject copy(JSONObject source) {
        try { return new JSONObject(source.toString()); }
        catch (JSONException impossible) { throw new IllegalStateException(impossible); }
    }

    private void open(String page, Consumer<JSONObject> draw) {
        ui.read("tactics", put(ui.at(slot), "page", page), reply -> {
            JSONObject data = reply.optJSONObject("data");
            if (data == null || !reply.optBoolean("ok")) {
                ui.details(slot);
                ui.message(reply.optString("message"));
            } else draw.accept(data);
        });
    }

    private void heading(JSONObject data, String caption) {
        ui.reset(data.optString("name") + "  ·  " + caption);
        ui.addButton(ui.header, "Back", () -> ui.details(slot), false);
    }

    private static int index(JSONArray list, String key, Object value) {
        for (int i = 0; i < list.length(); i++) if (String.valueOf(value).equals(CompanionPage.entry(list, i).optString(key))) return i;
        return -1;
    }

    private static String title(JSONArray list, Object id) {
        int at = index(list, "id", id);
        return at < 0 ? "?" : CompanionPage.entry(list, at).optString("title");
    }

    private static List<String> titles(JSONArray list) {
        List<String> titles = new ArrayList<>();
        for (int i = 0; i < list.length(); i++) titles.add(CompanionPage.capital(CompanionPage.entry(list, i).optString("title")));
        return titles;
    }

    // Behaviour

    void behaviour() { open("behaviour", this::drawBehaviour); }

    private void drawBehaviour(JSONObject data) {
        heading(data, "Behaviour");
        JSONArray settings = CompanionPage.list(data, "settings");
        for (int i = 0; i < settings.length(); i++) {
            JSONObject setting = CompanionPage.entry(settings, i);
            JSONArray choices = CompanionPage.list(setting, "choices");
            String name = setting.optString("title");
            boolean changed = setting.optInt("value") != 0;
            ui.option(name + "  ·  " + title(choices, setting.optInt("value")), () -> ui.pick(name, titles(choices), () -> drawBehaviour(data), at -> {
                int value = CompanionPage.entry(choices, at).optInt("id");
                ui.change("behave", put(put(ui.at(slot), "setting", setting.optString("id")), "value", value), reply -> {
                    if (reply.optBoolean("ok")) put(setting, "value", value);
                    drawBehaviour(data);
                    ui.message(reply.optString("message"));
                });
            })).setTextColor(changed ? GOLD : TEXT);
        }
        ui.note("A mate without any change here keeps the behaviour of its role.", MUTED);
    }

    // One-shot orders

    void orders() { open("orders", data -> drawOrders(data, "")); }

    private void drawOrders(JSONObject data, String message) {
        heading(data, "Orders");
        ui.addButton(ui.header, "Refresh", this::orders, false);
        ui.note("TP " + data.optInt("tp") + "   ·   MP " + data.optInt("mp") + (data.optBoolean("resting") ? "   ·   Resting" : ""), GOLD);
        if (!data.optString("result").isEmpty()) ui.note("Last order: " + data.optString("result"), BLUE);
        orderList(CompanionPage.list(data, "skills"), "Weapon skills", "ws");
        orderList(CompanionPage.list(data, "abilities"), "Job abilities", "ability");
        for (String[] group : new String[][]{{"heal", "Cure"}, {"raise", "Raise"}, {"remove", "Remove ailments"}, {"support", "Support"}, {"weaken", "Weaken"}, {"nuke", "Damage"}}) {
            JSONArray spells = CompanionPage.list(data, "spells"), part = new JSONArray();
            for (int i = 0; i < spells.length(); i++) if (group[0].equals(CompanionPage.entry(spells, i).optString("group"))) part.put(CompanionPage.entry(spells, i));
            orderList(part, group[1], "spell");
        }
        ui.message(message);
    }

    private void orderList(JSONArray list, String caption, String kind) {
        if (list.length() == 0) return;
        ui.note(caption, MUTED);
        int count = Math.max(2, ui.columns(130));
        LinearLayout line = null;
        for (int i = 0; i < list.length(); i++) {
            JSONObject entry = CompanionPage.entry(list, i);
            if (i % count == 0) line = ui.row();
            String wait = entry.optString("wait");
            String name = CompanionPage.capital(entry.optString("title"));
            Button button = ui.addButton(line, name + (entry.optInt("mp") > 0 ? "  " + entry.optInt("mp") + " MP" : "") + (wait.isEmpty() ? "" : "\n" + reason(wait)),
                () -> ui.change("order", put(put(ui.at(slot), "kind", kind), "id", entry.optInt("id")), reply -> open("orders", data -> drawOrders(data, reply.optString("message")))), true);
            button.setTextSize(13);
            button.setContentDescription("Order " + name);
            button.setTextColor(wait.isEmpty() ? TEXT : MUTED);
        }
        while (line.getChildCount() < count) line.addView(new android.view.View(ui.context), new LinearLayout.LayoutParams(0, 1, 1));
    }

    private static String reason(String code) {
        switch (code) {
            case "mp": return "needs MP";
            case "tp": return "needs TP";
            case "silenced": return "silenced";
            case "amnesia": return "amnesia";
            case "helpless": return "cannot act";
            case "unknown": return "not at this level";
            default: return code;
        }
    }

    // Advanced rules

    void rules() { open("rules", data -> drawRules(data, "")); }

    /** The editor lists stay the same while this page is open, so they are read once. */
    private void withWords(Runnable next) {
        if (words != null) { next.run(); return; }
        open("vocabulary", data -> { words = data; next.run(); });
    }

    private void drawRules(JSONObject data, String message) {
        if (words == null) { withWords(() -> drawRules(data, message)); return; }
        heading(data, "Rules for " + data.optString("job"));
        JSONArray rules = CompanionPage.list(data, "rules");
        if (!data.optString("note").isEmpty()) ui.note(data.optString("note"), ALERT);
        for (int i = 0; i < rules.length(); i++) {
            JSONObject rule = CompanionPage.entry(rules, i);
            final int number = i + 1;
            boolean on = rule.optBoolean("enabled", true);
            Button row = ui.option(number + "  " + describe(rule) + (on ? "" : "  (off)"), () -> ruleMenu(data, number));
            row.setContentDescription("Rule " + number + ", " + describe(rule));
            row.setTextColor(!rule.optString("problem").isEmpty() ? ALERT : on ? TEXT : MUTED);
        }
        if (rules.length() == 0) ui.note("No rules for this job. The role decides on its own. Start from a ready-made profile or add one rule.", MUTED);
        LinearLayout actions = ui.row();
        ui.addButton(actions, "Add rule", () -> edit(data, 0, blank()), true).setEnabled(rules.length() < data.optInt("limit", 16));
        ui.addButton(actions, "Ready-made profile", () -> {
            JSONArray starters = CompanionPage.list(data, "starters");
            ui.pick("Ready-made profile", titles(starters), () -> drawRules(data, ""), at -> {
                JSONObject starter = CompanionPage.entry(starters, at);
                Runnable use = () -> change(put(put(ui.at(slot), "edit", "starter"), "name", starter.optString("id")));
                if (rules.length() == 0) use.run();
                else ui.confirm("Replace rules", "Replace all " + rules.length() + " rules for this job with the " + starter.optString("title") + " profile?", () -> drawRules(data, ""), use);
            });
        }, true);
        ui.addButton(actions, "Clear", () -> ui.confirm("Clear rules", "Remove every rule for this job? Behaviour and outfits stay.",
            () -> drawRules(data, ""), () -> change(put(ui.at(slot), "edit", "clear"))), true).setEnabled(rules.length() > 0);
        if (!data.optString("used").isEmpty()) ui.note("Last used  ·  " + data.optString("used"), BLUE);
        if (!data.optString("rejected").isEmpty()) ui.note("Last held back  ·  " + data.optString("rejected"), MUTED);
        ui.note("The first rule that fits and can be used wins. When none can, the role carries on.", MUTED);
        ui.message(message);
    }

    private static JSONObject blank() {
        JSONObject rule = new JSONObject();
        for (String key : new String[]{"cond2", "gear"}) put(rule, key, "");
        for (String key : new String[]{"arg1", "arg2", "choice", "cooldown"}) put(rule, key, 0);
        return put(put(put(put(rule, "enabled", true), "target", "party"), "cond1", "hp_below"), "action", "cure");
    }

    private void change(JSONObject args) {
        ui.change("rule_edit", args, reply -> {
            JSONObject data = reply.optJSONObject("data");
            if (data != null && reply.optBoolean("ok")) drawRules(data, reply.optString("message"));
            else open("rules", fresh -> drawRules(fresh, reply.optString("message")));
        });
    }

    private void ruleMenu(JSONObject data, int number) {
        JSONArray rules = CompanionPage.list(data, "rules");
        JSONObject rule = CompanionPage.entry(rules, number - 1);
        ui.reset("Rule " + number);
        ui.addButton(ui.header, "Back", () -> drawRules(data, ""), false);
        ui.note(describe(rule), TEXT);
        if (!rule.optString("problem").isEmpty()) ui.note(rule.optString("problem"), ALERT);
        LinearLayout first = ui.row(), second = ui.row();
        ui.addButton(first, "Edit", () -> edit(data, number, copy(rule)), true);
        ui.addButton(first, rule.optBoolean("enabled", true) ? "Turn off" : "Turn on", () -> step(number, "toggle"), true);
        ui.addButton(first, "Duplicate", () -> step(number, "copy"), true).setEnabled(rules.length() < data.optInt("limit", 16));
        ui.addButton(second, "Move up", () -> step(number, "up"), true).setEnabled(number > 1);
        ui.addButton(second, "Move down", () -> step(number, "down"), true).setEnabled(number < rules.length());
        ui.addButton(second, "Delete", () -> ui.confirm("Delete rule", "Delete this rule?\n" + describe(rule), () -> ruleMenu(data, number), () -> step(number, "delete")), true).setTextColor(ALERT);
    }

    private void step(int number, String edit) { change(put(put(ui.at(slot), "index", number), "edit", edit)); }

    private JSONObject find(String list, String id) {
        JSONArray values = CompanionPage.list(words, list);
        return CompanionPage.entry(values, Math.max(0, index(values, "id", id)));
    }

    private static String side(String target) { return "enemy".equals(target) ? "enemy" : "fallen".equals(target) ? "fallen" : "ally"; }

    private String condition(JSONObject rule, String n) {
        JSONObject entry = find("conditions", rule.optString("cond" + n));
        int value = rule.optInt("arg" + n);
        switch (entry.optString("kind")) {
            case "percent": return entry.optString("title") + " " + value + "%";
            case "tp": return entry.optString("title") + " " + value;
            case "status": return entry.optString("title") + " " + title(CompanionPage.list(words, "statuses"), value);
            case "element": return entry.optString("title") + " " + title(CompanionPage.list(words, "elements"), value);
            default: return entry.optString("title");
        }
    }

    private String choice(JSONObject rule) {
        String kind = find("deeds", rule.optString("action")).optString("kind");
        if (kind.isEmpty()) return "";
        if (rule.optInt("choice") == 0) return "any known";
        String name = title(CompanionPage.list(words, kind), rule.optInt("choice"));
        return "?".equals(name) ? "a saved choice" : CompanionPage.capital(name);
    }

    private String describe(JSONObject rule) {
        String chosen = choice(rule);
        return title(CompanionPage.list(words, "targets"), rule.optString("target")) + "  ·  " + condition(rule, "1")
            + (rule.optString("cond2").isEmpty() ? "" : " and " + condition(rule, "2")) + "  →  "
            + title(CompanionPage.list(words, "deeds"), rule.optString("action")) + (chosen.isEmpty() ? "" : " (" + chosen + ")");
    }

    private void edit(JSONObject data, int number, JSONObject rule) {
        withWords(() -> {
            Runnable again = () -> edit(data, number, rule);
            ui.reset(number == 0 ? "New rule" : "Rule " + number);
            ui.addButton(ui.header, "Cancel", () -> drawRules(data, ""), false);
            ui.addButton(ui.header, "Save", () -> {
                JSONObject args = put(put(ui.at(slot), "edit", number == 0 ? "add" : "save"), "rule", clean(rule));
                ui.change("rule_edit", number == 0 ? args : put(args, "index", number), reply -> {
                    JSONObject fresh = reply.optJSONObject("data");
                    if (reply.optBoolean("ok") && fresh != null) drawRules(fresh, reply.optString("message"));
                    else { edit(data, number, rule); ui.message(reply.optString("message")); }
                });
            }, false).setContentDescription("Save rule");
            ui.option("Who  ·  " + title(CompanionPage.list(words, "targets"), rule.optString("target")), () -> {
                JSONArray targets = CompanionPage.list(words, "targets");
                ui.pick("Who", titles(targets), again, at -> { retarget(rule, CompanionPage.entry(targets, at).optString("id")); again.run(); });
            });
            ui.option("When  ·  " + condition(rule, "1"), () -> pickCondition(rule, "1", again));
            ui.option("And  ·  " + (rule.optString("cond2").isEmpty() ? "no second condition" : condition(rule, "2")), () -> pickCondition(rule, "2", again));
            String chosen = choice(rule);
            ui.option("Do  ·  " + title(CompanionPage.list(words, "deeds"), rule.optString("action")) + (chosen.isEmpty() ? "" : "  ·  " + chosen), () -> pickDeed(rule, again));
            LinearLayout extras = ui.row();
            ui.addButton(extras, "At most every\n" + (rule.optInt("cooldown") == 0 ? "time it fits" : rule.optInt("cooldown") + " s"), () -> {
                int[] seconds = {0, 3, 5, 10, 15, 20, 30, 45, 60, 120, 180, 300, 600};
                List<String> labels = new ArrayList<>();
                for (int value : seconds) labels.add(value == 0 ? "Every time" : value < 60 ? value + " s" : value / 60 + " min");
                ui.pick("At most once in", labels, again, at -> { put(rule, "cooldown", seconds[at]); again.run(); });
            }, true);
            ui.addButton(extras, "Outfit\n" + outfit(rule.optString("gear")), () -> {
                String[] ids = {"", "cast", "ws", "idle"};
                List<String> labels = new ArrayList<>();
                for (String id : ids) labels.add(outfit(id));
                ui.pick("Outfit for this action", labels, again, at -> { put(rule, "gear", ids[at]); again.run(); });
            }, true);
            if (CompanionPage.list(words, "skills").length() == 0) ui.note("Call this mate to choose one weapon skill. Until then, “any known” is used.", MUTED);
        });
    }

    private static String outfit(String id) {
        return "cast".equals(id) ? "Casting" : "ws".equals(id) ? "Weapon skills" : "idle".equals(id) ? "Idle" : "as usual";
    }

    /** Only the fields that the map knows travel back. Labels stay here. */
    private static JSONObject clean(JSONObject rule) {
        JSONObject out = new JSONObject();
        for (String key : new String[]{"enabled", "target", "cond1", "arg1", "cond2", "arg2", "action", "choice", "cooldown", "gear"}) put(out, key, rule.opt(key));
        return out;
    }

    /** A new target keeps every part that still makes sense for it. */
    private void retarget(JSONObject rule, String target) {
        put(rule, "target", target);
        for (String n : new String[]{"1", "2"}) {
            String side = find("conditions", rule.optString("cond" + n)).optString("side");
            if (!rule.optString("cond" + n).isEmpty() && !side.isEmpty() && !side.equals(side(target))) {
                put(put(rule, "cond" + n, "1".equals(n) ? "always" : ""), "arg" + n, 0);
            }
        }
        JSONArray deeds = deeds(target);
        if (index(deeds, "id", rule.optString("action")) < 0) put(put(rule, "action", CompanionPage.entry(deeds, 0).optString("id")), "choice", 0);
    }

    private JSONArray deeds(String target) {
        JSONArray fitting = new JSONArray(), all = CompanionPage.list(words, "deeds");
        for (int i = 0; i < all.length(); i++) {
            JSONObject deed = CompanionPage.entry(all, i);
            String side = deed.optString("side");
            boolean fits = "self".equals(side) ? "self".equals(target) : "fallen".equals(side(target)) ? "fallen".equals(side) : side.isEmpty() || side.equals(side(target));
            if (fits) fitting.put(deed);
        }
        return fitting;
    }

    private void pickCondition(JSONObject rule, String n, Runnable again) {
        JSONArray all = CompanionPage.list(words, "conditions"), fitting = new JSONArray();
        if ("2".equals(n)) fitting.put(put(put(new JSONObject(), "id", ""), "title", "No second condition"));
        for (int i = 0; i < all.length(); i++) {
            JSONObject entry = CompanionPage.entry(all, i);
            if ("2".equals(n) && "always".equals(entry.optString("id"))) continue;
            if (entry.optString("side").isEmpty() || entry.optString("side").equals(side(rule.optString("target")))) fitting.put(entry);
        }
        ui.pick("1".equals(n) ? "When" : "And", titles(fitting), again, at -> {
            JSONObject entry = CompanionPage.entry(fitting, at);
            IntConsumer finish = value -> { put(put(rule, "cond" + n, entry.optString("id")), "arg" + n, value); again.run(); };
            switch (entry.optString("kind")) {
                case "percent": numbers(entry.optString("title"), CompanionPage.list(words, "percents"), "%", again, finish); break;
                case "tp": numbers(entry.optString("title"), CompanionPage.list(words, "tps"), "", again, finish); break;
                case "status": entries(entry.optString("title"), CompanionPage.list(words, "statuses"), again, finish); break;
                case "element": entries(entry.optString("title"), CompanionPage.list(words, "elements"), again, finish); break;
                default: finish.accept(0);
            }
        });
    }

    private void numbers(String caption, JSONArray values, String unit, Runnable back, IntConsumer chosen) {
        List<String> labels = new ArrayList<>();
        for (int i = 0; i < values.length(); i++) labels.add(values.optInt(i) + unit);
        ui.pick(caption, labels, back, at -> chosen.accept(values.optInt(at)));
    }

    private void entries(String caption, JSONArray values, Runnable back, IntConsumer chosen) {
        ui.pick(caption, titles(values), back, at -> chosen.accept(CompanionPage.entry(values, at).optInt("id")));
    }

    private void pickDeed(JSONObject rule, Runnable again) {
        JSONArray deeds = deeds(rule.optString("target"));
        ui.pick("Do", titles(deeds), again, at -> {
            JSONObject deed = CompanionPage.entry(deeds, at);
            String kind = deed.optString("kind");
            IntConsumer finish = value -> { put(put(rule, "action", deed.optString("id")), "choice", value); again.run(); };
            if (kind.isEmpty()) { finish.accept(0); return; }
            JSONArray choices = new JSONArray(), all = CompanionPage.list(words, kind);
            if ("skills".equals(kind)) choices.put(put(put(new JSONObject(), "id", 0), "title", "Any known"));
            for (int i = 0; i < all.length(); i++) choices.put(CompanionPage.entry(all, i));
            if (choices.length() == 0) {
                again.run();
                ui.message("This mate knows nothing of that kind at its level.");
            } else entries(deed.optString("title"), choices, again, finish);
        });
    }
}
