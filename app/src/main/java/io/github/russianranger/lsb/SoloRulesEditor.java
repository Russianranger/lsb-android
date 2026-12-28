package io.github.russianranger.lsb;

import android.widget.LinearLayout;
import android.widget.TextView;
import io.github.russianranger.lsb.core.FilesEx;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Rules of the deployed solo world. They are saved in that world's own database, so they follow its copies,
 * backups and rollbacks. This screen only leaves a request for the server supervisor and shows what it applied.
 */
final class SoloRulesEditor {
    static final int FORMAT = 7;
    private static final String CATALOGUE = "server/solo_world/modules/handheld_solo/rules.json";
    private static final String PENDING = "solo-rules-pending.json", APPLIED = "solo-rules.json";

    private SoloRulesEditor() { }

    /** The same list that the server reads. Never a second copy of titles, values or defaults. */
    static JSONArray catalogue(MainActivity a) {
        try (InputStream in = a.getAssets().open(CATALOGUE)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] part = new byte[8192];
            for (int n; (n = in.read(part)) > 0; ) out.write(part, 0, n);
            JSONObject file = new JSONObject(out.toString("UTF-8"));
            return file.optInt("format") == 1 ? file.getJSONArray("rules") : new JSONArray();
        } catch (Exception missing) { return new JSONArray(); }
    }

    /** What the active world uses, then what was requested and not applied yet. */
    static final class World {
        final File state;
        final String generation;
        final int format;
        final JSONObject applied, pending;
        final String message;

        World(File state, JSONObject deployment) {
            this.state = state;
            generation = deployment.optString("generation");
            JSONObject build = deployment.optJSONObject("build");
            format = build == null ? 0 : build.optInt("solo_world");
            JSONObject current = read(new File(state, APPLIED)), wanted = read(new File(state, PENDING));
            boolean ours = generation.equals(current.optString("generation"));
            applied = ours && current.optJSONObject("values") != null ? current.optJSONObject("values") : new JSONObject();
            message = ours ? current.optString("message") : "";
            pending = generation.equals(wanted.optString("generation")) && wanted.optJSONObject("values") != null ? wanted.optJSONObject("values") : new JSONObject();
        }

        private static JSONObject read(File file) {
            try { return file.isFile() ? new JSONObject(FilesEx.read(file, 16384)) : new JSONObject(); }
            catch (Exception damaged) { return new JSONObject(); }
        }

        boolean ready() { return format >= FORMAT && !generation.isEmpty(); }

        int value(JSONObject rule) throws JSONException {
            String id = rule.getString("id");
            return pending.has(id) ? pending.optInt(id) : applied.has(id) ? applied.optInt(id) : rule.getInt("default");
        }

        /** Requests add up until the supervisor takes them, so two quick changes cannot lose each other. */
        void request(String id, int value) throws IOException {
            try {
                JSONObject values = new World(state, new JSONObject().put("generation", generation)).pending.put(id, value);
                byte[] text = new JSONObject().put("generation", generation).put("values", values).toString().getBytes(StandardCharsets.UTF_8);
                File temporary = File.createTempFile("solo-rules-", ".new", state);
                try {
                    Files.write(temporary.toPath(), text);
                    Files.move(temporary.toPath(), new File(state, PENDING).toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
                } finally { temporary.delete(); }
                pending.put(id, value);
            } catch (JSONException invalid) { throw new IOException(invalid); }
        }
    }

    private static World world(MainActivity a) {
        ServerRuntime server = ServerRuntime.get(a);
        try { return new World(server.state, server.deployment()); }
        catch (Exception unavailable) { return new World(server.state, new JSONObject()); }
    }

    private static String effect(String code) {
        switch (code) {
            case "now": return "Takes effect at once.";
            case "next": return "Takes effect from the next defeat.";
            case "recall": return "Takes effect when you next call a mate.";
            case "market": return "Takes effect with the next market delivery.";
            default: return "Takes effect at the next server start.";
        }
    }

    static LauncherSettings.Group rules(MainActivity a) {
        JSONArray rules = catalogue(a);
        List<LauncherSettings.Entry> entries = new ArrayList<>();
        for (int i = 0; i < rules.length(); i++) {
            JSONObject rule = rules.optJSONObject(i);
            entries.add(new LauncherSettings.Entry(rule.optString("id"), rule.optString("title"), "solo world rule " + rule.optString("group") + " " + rule.optString("help")));
        }
        return new LauncherSettings.Group("solo-rules", "Solo rules", () -> {
            World world = world(a);
            if (world.format == 0) return "Needs a deployed solo world";
            if (!world.ready()) return "Needs a new build of your world";
            int changed = 0;
            try {
                for (int i = 0; i < rules.length(); i++) if (world.value(rules.getJSONObject(i)) != rules.getJSONObject(i).getInt("default")) changed++;
            } catch (JSONException damaged) { return "Rules unavailable"; }
            return changed == 0 ? "World defaults" : changed + (changed == 1 ? " rule changed" : " rules changed");
        }, entries, body -> form(a, rules, body));
    }

    static void form(MainActivity a, JSONArray rules, LinearLayout body) {
        World world = world(a);
        if (rules.length() == 0) { SettingsRows.hint(body, "This launcher has no rule list."); return; }
        if (world.format == 0) {
            SettingsRows.hint(body, "These rules belong to a Handheld solo world. Build and deploy one on the Server page first.");
            return;
        }
        if (!world.ready()) {
            SettingsRows.hint(body, "Your deployed world was built by an earlier launcher and keeps working as it is. To change these rules, run steps 2 to 4 on the "
                + "Server page again and keep your current player data.");
            return;
        }
        SettingsRows.hint(body, "Saved with the active world. A backup, copy or rollback brings its own rules along.");
        String group = "";
        try {
            for (int i = 0; i < rules.length(); i++) {
                JSONObject rule = rules.getJSONObject(i);
                if (!group.equals(rule.optString("group"))) {
                    group = rule.optString("group");
                    SettingsRows.section(body, group);
                }
                String id = rule.getString("id"), hint = rule.optString("help") + " " + effect(rule.optString("effect"));
                int value = world.value(rule);
                TextView[] status = new TextView[1];
                if ("switch".equals(rule.optString("type"))) {
                    SettingsRows.toggle(body, id, rule.getString("title"), hint, value == 1, true, on -> change(a, world, id, on ? 1 : 0, status[0]));
                } else {
                    JSONArray choices = rule.getJSONArray("choices");
                    String[] labels = new String[choices.length()];
                    int selected = 0;
                    for (int j = 0; j < labels.length; j++) {
                        labels[j] = choices.getJSONArray(j).getString(1);
                        if (choices.getJSONArray(j).getInt(0) == value) selected = j;
                    }
                    SettingsRows.choice(body, id, rule.getString("title"), hint, labels, selected, true,
                        index -> change(a, world, id, choices.optJSONArray(index).optInt(0), status[0]));
                }
                status[0] = SettingsRows.label(body, world.pending.has(id) ? "Saved. Waiting for the server." : "");
                status[0].setVisibility(status[0].length() == 0 ? android.view.View.GONE : android.view.View.VISIBLE);
            }
            if (!world.message.isEmpty()) SettingsRows.hint(body, "Last change: " + world.message);
        } catch (JSONException damaged) { SettingsRows.hint(body, "The rule list could not be read."); }
    }

    private static void change(MainActivity a, World world, String id, int value, TextView status) {
        try {
            world.request(id, value);
            boolean running = ServerRuntime.get(a).alive();
            say(status, running ? "Saving to the running world…" : "Saved. Applies when the server starts.");
            if (running) status.postDelayed(() -> confirm(a, id, value, status, 8), 1000);
            LauncherSettings.refreshSummaries(status);
        } catch (IOException failed) { say(status, "Could not save this rule. " + failed.getMessage()); }
    }

    private static void say(TextView status, String text) {
        status.setText(text);
        status.setVisibility(android.view.View.VISIBLE);
    }

    /** The supervisor answers through the applied snapshot. Success is only shown once it is there. */
    private static void confirm(MainActivity a, String id, int value, TextView status, int tries) {
        if (!status.isAttachedToWindow()) return;
        World now = world(a);
        if (!now.pending.has(id)) {
            say(status, now.applied.optInt(id, Integer.MIN_VALUE) == value ? "Saved in this world." : now.message.isEmpty() ? "The world kept its previous value." : now.message);
            LauncherSettings.refreshSummaries(status);
        } else if (tries > 0) status.postDelayed(() -> confirm(a, id, value, status, tries - 1), 1000);
        else say(status, "Saved. The server has not picked it up yet.");
    }
}
