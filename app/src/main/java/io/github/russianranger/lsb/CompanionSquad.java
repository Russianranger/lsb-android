package io.github.russianranger.lsb;

import android.content.Context;
import android.view.Gravity;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.function.Consumer;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import static io.github.russianranger.lsb.CompanionStyle.*;

/** Touch-only squad controls. The game window keeps the keyboard and controller. */
final class CompanionSquad extends CompanionPage {
    private final Runnable poll = () -> request("list", new JSONObject(), true, null);
    private final JSONObject[] slots = new JSONObject[7];
    private JSONObject roster;
    private String session = "";
    private boolean running, busy, refreshing;
    private int generation, slot;
    private Runnable queued;
    private String draftName = "", draftJob = "";
    private int draftLevel;

    CompanionSquad(Context context, Host host) { super(context, host); }

    @Override public void start() {
        if (running) return;
        running = true;
        request("list", new JSONObject(), false, null);
    }

    @Override public void stop() {
        running = busy = refreshing = false;
        generation++;
        clearRoster();
        reset("");
    }

    private void clearRoster() {
        roster = null;
        session = draftName = draftJob = "";
        slot = 0;
        queued = null;
        Arrays.fill(slots, null);
        removeCallbacks(poll);
    }

    @Override void reset(String caption) {
        removeCallbacks(poll);
        super.reset(caption);
    }

    private void unavailable(String reason) {
        clearRoster();
        reset("Squadmates");
        addButton(header, "Refresh", this::refresh, false);
        message(reason);
        if (running) postDelayed(poll, 5000);
    }

    private void refresh() {
        request("list", new JSONObject(), false, null);
    }

    JSONObject roster() { return roster; }
    JSONObject mate(int index) { return slots[index]; }

    /** Read one page of details. The roster that comes with it keeps the party state current. */
    void read(String action, JSONObject args, Consumer<JSONObject> then) { request(action, args, false, then); }

    /** Change something on the exact roster that is shown. The server checks the revision again. */
    void change(String action, JSONObject args, Consumer<JSONObject> then) {
        try { request(action, args.put("revision", roster.getString("revision")), false, then); }
        catch (JSONException invalid) { unavailable("Refresh the roster before giving an order."); }
    }

    private void request(String action, JSONObject args, boolean background, Consumer<JSONObject> then) {
        if (!running || busy) return;
        removeCallbacks(poll);
        if (!host.connected()) {
            unavailable("Sign into a managed Solo World with the Squadmates menu to load your roster.");
            return;
        }
        busy = true;
        refreshing = background;
        if (!background) message(action.equals("list") ? "Loading roster…" : then == null ? "Waiting for the server…" : "Loading…");
        int current = generation;
        host.request(action, session, args, (reply, error) -> {
            if (!running || current != generation) return;
            busy = refreshing = false;
            if (reply == null) {
                unavailable(error == null ? "Unable to load squadmates. Tap Refresh to retry." : error);
                return;
            }
            String token = reply.optString("context");
            String info = reply.optString("message");
            JSONObject next = reply.optJSONObject("roster");
            if (next == null || token.isEmpty()) {
                unavailable(info.isEmpty() ? "Enter the world to load your squadmates." : info);
                return;
            }
            try {
                SquadmatesDialog.validate(next);
            } catch (Exception invalid) {
                unavailable("Incomplete squad roster. Tap Refresh to retry.");
                return;
            }
            boolean same = roster != null && token.equals(session)
                && roster.optString("revision").equals(next.optString("revision"));
            if (then != null && roster != null && token.equals(session)) {
                adopt(token, next);
                then.accept(reply);
                return;
            }
            Runnable pending = queued;
            queued = null;
            if (background && same && pending != null) {
                pending.run();
                return;
            }
            if ("new".equals(action) && same && !reply.optBoolean("ok")) {
                message(info);
                return;
            }
            boolean update = !background || !same || !next.toString().equals(roster.toString());
            if (update) {
                int y = scroll.getScrollY();
                if (!same && (background || !reply.optBoolean("ok") || !token.equals(session))) slot = 0;
                adopt(token, next);
                if (slot == 0) showRoster(); else details(slot);
                if (same && background) {
                    int visible = page;
                    scroll.post(() -> { if (page == visible) scroll.scrollTo(0, y); });
                }
            }
            if (pending != null) message("Your squad changed. Choose again from the refreshed roster.");
            else if (!background || !info.isEmpty()) message(info);
            removeCallbacks(poll);
            postDelayed(poll, 5000);
        });
    }

    private void adopt(String token, JSONObject next) {
        session = token;
        roster = next;
        Arrays.fill(slots, null);
        JSONArray list = next.optJSONArray("slots");
        for (int i = 0; i < list.length(); i++) {
            JSONObject item = list.optJSONObject(i);
            slots[item.optInt("slot")] = item;
        }
        if (slots[slot] == null) slot = 0;
    }

    /** A list refresh can overlap a tap. Run it once only if the roster and character still match. */
    @Override void tapped(Runnable action) {
        if (!running) return;
        if (!busy) action.run();
        else if (refreshing && queued == null && roster != null) queued = action;
    }

    private void send(String action, int number, String field, String value) {
        try {
            JSONObject args = new JSONObject().put("revision", roster.getString("revision"));
            if (number > 0) args.put("slot", number);
            if (field != null) args.put(field, value);
            if ("new".equals(action)) args.put("job", draftJob).put("level", draftLevel);
            request(action, args, false, null);
        } catch (JSONException invalid) {
            unavailable("Refresh the roster before giving an order.");
        }
    }

    private void send(String action, int number) { send(action, number, null, null); }

    private boolean advanced() { return roster.optBoolean("extended") && host.extended(); }

    private static boolean called(String state) {
        return state.equals("active") || state.equals("pending");
    }

    private static String status(JSONObject mate) {
        if (mate.optInt("fallen") > 0) return "Waiting for Raise " + clock(mate.optInt("fallen"));
        switch (mate.optString("state")) {
            case "active": return "In party";
            case "pending": return "Rejoining";
            case "leaving": return "Leaving";
            case "away":
                JSONObject task = mate.optJSONObject("venture");
                if (task == null) return "Away";
                return task.optInt("seconds") == 0 ? "Ready to claim" : time(task.optInt("seconds")) + " left";
            default: return "Available";
        }
    }

    void showRoster() {
        slot = 0;
        draftName = draftJob = "";
        JSONArray mates = roster.optJSONArray("slots");
        reset(roster.optJSONObject("character").optString("name") + "  ·  " + mates.length() + "/6");
        if (mates.length() < 6) addButton(header, "Create", this::create, false).setContentDescription("Create squadmate");
        boolean active = false;
        for (int i = 1; i <= 6; i++) {
            if (slots[i] != null && called(slots[i].optString("state"))) active = true;
        }
        if (active && advanced()) addButton(header, "Dismiss all", () -> confirm("Dismiss all",
            "Dismiss all called squadmates? They stay on your roster.", () -> send("dismiss_all", 0)), false);
        if (host.supports("presets")) addButton(header, "Parties", () -> new CompanionParties(this).show(), false);
        addButton(header, "Refresh", this::refresh, false);
        android.content.res.Configuration screen = getResources().getConfiguration();
        boolean wide = screen.screenWidthDp / Math.max(1f, screen.fontScale) >= 470;
        LinearLayout line = null;
        JSONObject calling = roster.optJSONObject("calling");
        if (calling != null) note("Calling " + calling.optString("name") + "  ·  " + calling.optInt("done") + " of " + calling.optInt("total"), BLUE);
        for (int i = 1; i <= 6; i++) {
            if (!wide || (i & 1) == 1) line = row();
            final int index = i;
            JSONObject mate = slots[i];
            LinearLayout cell = new LinearLayout(context);
            cell.setGravity(Gravity.CENTER_VERTICAL);
            cell.setBackground(tile(context, mate != null && called(mate.optString("state"))));
            LayoutParams pos = new LayoutParams(0, -1, 1);
            int gap = dp(context, 2);
            pos.setMargins(gap, gap, gap, gap);
            line.addView(cell, pos);
            if (mate == null) {
                TextView empty = text(context, "Slot " + i + "  ·  Empty", 14, MUTED);
                empty.setGravity(Gravity.CENTER);
                cell.addView(empty, new LayoutParams(0, dp(context, 54), 1));
            } else {
                String label = i + "  " + mate.optString("name") + "  ›\n" + mate.optString("mainJob")
                    + " Lv. " + mate.optInt("level") + " · " + status(mate);
                Button manage = addButton(cell, label, () -> details(index), true);
                manage.setContentDescription("Manage " + mate.optString("name"));
                manage.setTextSize(14);
                manage.setMinHeight(dp(context, wide ? 60 : 48));
                partyAction(cell, index, false);
            }
        }
        if (!advanced()) note("For jobs, equipment and ventures, deploy the updated Solo World build.", MUTED);
        postDelayed(poll, 5000);
    }

    private void partyAction(LinearLayout parent, int index, boolean expand) {
        JSONObject mate = slots[index];
        String state = mate.optString("state");
        if (mate.optInt("fallen") > 0 && !called(state)) {
            addButton(parent, "Raise", () -> change("raise", at(index), reply -> {
                if (slot > 0) details(slot); else showRoster();
                message(reply.optString("message"));
            }), expand).setContentDescription("Raise " + mate.optString("name"));
        } else if (state.equals("ready") || called(state)) {
            boolean summon = state.equals("ready");
            String label = summon ? "Summon" : "Dismiss";
            addButton(parent, label, () -> send(summon ? "call" : "dismiss", index), expand)
                .setContentDescription(label + " " + mate.optString("name") + " " + mate.optString("mainJob"));
        } else if (state.equals("away") && advanced() && mate.optJSONObject("venture") != null
                && mate.optJSONObject("venture").optInt("seconds", -1) == 0) {
            addButton(parent, "Claim", () -> send("venture_claim", index), expand)
                .setContentDescription("Claim venture for " + mate.optString("name"));
        }
    }

    JSONObject at(int index) {
        try { return new JSONObject().put("slot", index); }
        catch (JSONException impossible) { throw new IllegalStateException(impossible); }
    }

    void details(int index) {
        slot = index;
        JSONObject mate = slots[index];
        String name = mate.optString("name"), main = mate.optString("mainJob"), sub = mate.optString("subJob");
        String role = mate.optString("role", "auto");
        String jobLabel = main + (sub.isEmpty() ? "" : "/" + sub);
        reset(name + "  ·  " + jobLabel + " Lv. " + mate.optInt("level"));
        addButton(header, "Roster", this::showRoster, false);
        addButton(header, "Refresh", this::refresh, false);
        LinearLayout actions = row();
        partyAction(actions, index, true);
        int needed = mate.optInt("needed");
        note(status(mate) + "   ·   " + role + "   ·   " + mate.optInt("xp") + (needed > 0 ? "/" + needed : "") + " XP", GOLD);
        if (host.supports("tactics")) {
            LinearLayout plans = row();
            addButton(plans, "Orders", () -> new CompanionTactics(this, index).orders(), true);
            addButton(plans, "Behaviour", () -> new CompanionTactics(this, index).behaviour(), true);
            addButton(plans, "Rules", () -> new CompanionTactics(this, index).rules(), true);
            if (host.supports("outfits")) addButton(plans, "Outfits", () -> new CompanionOutfits(this, index).show("combat"), true);
        }
        if (advanced()) {
            JSONObject venture = mate.optJSONObject("venture");
            if (venture != null) note(venture.optString("task") + "  ·  " + venture.optString("rewards"), BLUE);
            if ("ready".equals(mate.optString("state"))) {
                addButton(actions, "Start venture", this::ventures, true);
                LinearLayout jobs = row();
                addButton(jobs, "Main job · " + main, () -> choose("Main job", allowedJobs(null),
                    choice -> send("job", index, "job", choice)), true);
                addButton(jobs, "Subjob · " + (sub.isEmpty() ? "none" : sub), () -> choose("Subjob", allowedJobs(main),
                    choice -> send("sub", index, "job", choice)), true);
                addButton(jobs, "Role · " + role, () -> choose("Role", Arrays.asList("auto", "tank", "damage", "healer", "support"),
                    choice -> send("role", index, "role", choice)), true);
                LinearLayout gear = row();
                addButton(gear, "Copy my gear", () -> confirm("Copy my gear",
                    "Replace " + name + "’s " + main + " outfit with eligible base items from your worn gear?", () -> send("equip", index)), true);
                addButton(gear, "Use template gear", () -> confirm("Use template gear",
                    "Clear " + name + "’s saved " + main + " outfit? Other jobs keep their gear.", () -> send("unequip", index)), true);
            } else if (venture == null) note("Dismiss this squadmate to change jobs, role or equipment.", MUTED);
            note("Trained jobs  ·  " + mate.optString("levels"), TEXT);
            note("Equipment  ·  " + mate.optString("gear"), TEXT);
            if ("ready".equals(mate.optString("state"))) {
                addButton(row(), "Release " + name + "…", () -> confirm("Release " + name,
                    "Permanently remove " + name + " from slot " + index + "? All of this squadmate’s progress will be lost.",
                    () -> send("release", index, "name", name)), true).setTextColor(ALERT);
            }
        } else note("Deploy the updated Solo World build to manage this squadmate’s profile and ventures.", MUTED);
        postDelayed(poll, 5000);
    }

    private void goBack() {
        if (slot > 0) details(slot); else showRoster();
    }

    private void confirm(String label, String description, Runnable action) { confirm(label, description, this::goBack, action); }

    private void choose(String caption, List<String> choices, Consumer<String> selected) {
        pick(caption, choices, slot > 0 ? this::goBack : this::editName, index -> selected.accept(choices.get(index)));
    }

    private void ventures() {
        reset("Start a venture");
        addButton(header, "Cancel", this::goBack, false);
        JSONArray tasks = roster.optJSONArray("tasks");
        if (tasks == null || tasks.length() == 0) note("No ventures are available.", MUTED);
        else for (int i = 0; i < tasks.length(); i++) {
            JSONObject entry = tasks.optJSONObject(i);
            if (entry == null) continue;
            String task = entry.optString("task");
            String duration = time(entry.optInt("seconds"));
            String rewards = entry.optString("rewards");
            addButton(row(), task + "  ·  " + duration + "\n" + rewards, () -> confirm("Send " + slots[slot].optString("name"),
                task + "  ·  " + duration + " away\n" + rewards, () -> send("venture_start", slot, "task", task)), true);
        }
    }

    private List<String> allowedJobs(String exclude) {
        List<String> choices = new ArrayList<>();
        if (exclude != null) choices.add("none");
        JSONArray jobs = roster.optJSONArray("jobs");
        for (int i = 0; i < jobs.length(); i++) {
            String job = jobs.optString(i);
            if (!job.equals(exclude)) choices.add(job);
        }
        return choices;
    }

    private void create() {
        draftName = "";
        draftJob = roster.optJSONArray("jobs").optString(0);
        draftLevel = 1;
        editName();
    }

    private void editName() {
        reset("Create squadmate");
        addButton(header, "Cancel", this::showRoster, false);
        addButton(header, "Create", () -> {
            if (draftName.length() < 3) { message("Choose a name with 3–15 letters."); return; }
            send("new", 0, "name", draftName);
        }, false).setContentDescription("Save squadmate");
        LinearLayout form = row();
        TextView name = text(context, draftName.isEmpty() ? "Name (3–15 letters)" : draftName, 16, GOLD);
        name.setGravity(Gravity.CENTER);
        name.setBackground(tile(context, true));
        form.addView(name, new LayoutParams(0, dp(context, 46), 1.5f));
        addButton(form, "Job · " + draftJob, () -> choose("Main job", allowedJobs(null), value -> {
            draftJob = value;
            editName();
        }), true);
        addButton(form, "Lv. " + draftLevel, () -> {
            List<String> levels = new ArrayList<>();
            for (int i = 1; i <= roster.optInt("maxStartLevel"); i++) levels.add(Integer.toString(i));
            choose("Starting level", levels, value -> {
                draftLevel = Integer.parseInt(value);
                editName();
            });
        }, true);
        keyboard(draftName, 15, false, value -> {
            draftName = value;
            name.setText(draftName.isEmpty() ? "Name (3–15 letters)" : draftName);
            message("");
        });
    }
}
