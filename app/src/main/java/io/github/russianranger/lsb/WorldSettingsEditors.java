package io.github.russianranger.lsb;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.widget.*;
import io.github.russianranger.lsb.core.ClientInspector;
import io.github.russianranger.lsb.core.ClientStore;
import io.github.russianranger.lsb.core.FilesEx;
import io.github.russianranger.lsb.core.LaunchConfig;
import org.json.JSONObject;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.function.Consumer;

import static io.github.russianranger.lsb.SettingsRows.*;

final class WorldSettingsEditors {
    private static final String LOOPBACK = "127.0.0.1";
    private static final String[] REGIONS = {"US", "EU", "JP"};
    private static final int[] CHECKPOINT_COUNTS = {2, 3, 5, 10};

    private WorldSettingsEditors() { }

    private static LauncherSettings.Entry entry(String id, String title, String aliases) {
        return new LauncherSettings.Entry(id, title, aliases);
    }

    // Drafts only contain the fields with explicit Save controls. Each group is
    // tied to the saved settings it was editing, including after a session restore.
    private static Bundle draft(MainActivity activity, String group, String source) {
        Bundle draft = activity.settingsDraft(group);
        if (!source.equals(draft.getString("source"))) {
            draft.clear();
            draft.putString("source", source);
        }
        return draft;
    }

    private static void remember(Bundle draft, String key, String value, String saved) {
        if (value.equals(saved)) draft.remove(key);
        else draft.putString(key, value);
    }

    private static void remember(Bundle draft, String key, int value, int saved) {
        if (value == saved) draft.remove(key);
        else draft.putInt(key, value);
    }

    private static void remember(Bundle draft, String key, boolean value, boolean saved) {
        if (value == saved) draft.remove(key);
        else draft.putBoolean(key, value);
    }

    private static void watch(EditText field, Consumer<String> changed) {
        field.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence text, int start, int count, int after) { }
            @Override public void onTextChanged(CharSequence text, int start, int before, int count) {
                changed.accept(text.toString());
            }
            @Override public void afterTextChanged(Editable text) { }
        });
    }

    static LauncherSettings.Group connection(MainActivity a) {
        return new LauncherSettings.Group("connection-login", "Connection & login", () -> {
            try {
                LaunchConfig config = MainActivity.store(a).config();
                return (SetupGuide.local(a) ? "On this device · " + LOOPBACK : config.host) + " · " + config.region;
            } catch (Exception e) {
                return "Connection details unavailable";
            }
        }, Arrays.asList(
            entry("mode", "Server location", "local managed external remote connection path"),
            entry("host", "Server address", "IP hostname host network target"),
            entry("region", "Client region", "US EU JP North America Europe Japan"),
            entry("pol_core", "PlayOnline version", "folder polcore.dll polcoreeu.dll patch cache"),
            entry("saved_login", "Saved quick login", "credentials account password remember forget")
        ), body -> connectionForm(a, body));
    }

    private static boolean connectionEditable(MainActivity a) {
        return !WorkService.busy && !ClientRuntime.get(a).alive() && !ServerRuntime.get(a).alive();
    }

    private static void connectionForm(MainActivity a, LinearLayout body) {
        try {
            ClientStore store = MainActivity.store(a);
            LaunchConfig old = store.config();
            boolean local = SetupGuide.local(a);
            Bundle draft = draft(a, "connection-login", Arrays.asList(old.host, old.region, old.polCore, String.valueOf(local)).toString());
            boolean selectedLocal = draft.getBoolean("local", local);
            boolean editable = connectionEditable(a);
            if (!editable) hint(body, "Stop the client and server and finish the active operation to change the connection.");
            EditText host = new EditText(a);
            Spinner mode = choice(body, "mode", "Server location", "",
                new String[]{"External server", "On this device"}, selectedLocal ? 1 : 0, editable,
                position -> {
                    remember(draft, "local", position == 1, local);
                    host.setText(position == 1 ? LOOPBACK : draft.getString("host", old.host));
                    host.setEnabled(editable && position == 0);
                });
            label(body, "Server address");
            host.setTag("host");
            host.setContentDescription("Server address");
            host.setSingleLine();
            host.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
            host.setText(selectedLocal ? LOOPBACK : draft.getString("host", old.host));
            host.setEnabled(editable && !selectedLocal);
            watch(host, value -> {
                if (mode.getSelectedItemPosition() == 0) remember(draft, "host", value, old.host);
            });
            body.addView(host);
            hint(body, "The server on this device always uses " + LOOPBACK + ".");
            Spinner region = choice(body, "region", "Client region", "", REGIONS,
                Arrays.asList(REGIONS).indexOf(draft.getString("region", old.region)), editable,
                index -> remember(draft, "region", REGIONS[index], old.region));
            List<String> paths = new ArrayList<>(store.playOnlineChoices());
            if (!paths.contains(old.polCore)) paths.add(0, old.polCore);
            String[] labels = new String[paths.size()];
            for (int i = 0; i < paths.size(); i++) {
                String path = paths.get(i);
                labels[i] = path.isEmpty() ? "Automatic" : (ClientInspector.isPatchCache(path)
                    ? "Patch cache · " : "") + path;
            }
            String draftedCore = draft.getString("pol_core", old.polCore);
            int selectedCore = paths.indexOf(paths.contains(draftedCore) ? draftedCore : old.polCore);
            Spinner core = choice(body, "pol_core", "PlayOnline version",
                "Choose the installed client folder outside patchfiles. US and JP share polcore.dll.",
                labels, selectedCore, editable && paths.size() > 1, index -> {
                    String path = paths.get(index);
                    remember(draft, "pol_core", path, old.polCore);
                    if (path.isEmpty()) return;
                    if (new File(path).getName().equalsIgnoreCase("polcoreeu.dll")) region.setSelection(1);
                    else if (region.getSelectedItemPosition() == 1) region.setSelection(0);
                });
            action(body, "save_connection", "Save connection", editable, () -> {
                try {
                    if (!connectionEditable(a)) throw new IOException("Stop the client and server before changing the connection.");
                    boolean managed = mode.getSelectedItemPosition() == 1;
                    String address = managed ? LOOPBACK : host.getText().toString().trim();
                    LaunchConfig next = new LaunchConfig(address, REGIONS[region.getSelectedItemPosition()],
                        paths.get(core.getSelectedItemPosition()));
                    if (ClientInspector.isPatchCache(next.polCore))
                        throw new IOException("Select a PlayOnline client folder outside patchfiles.");
                    if (!old.host.equals(next.host) || !old.region.equals(next.region) || !old.polCore.equals(next.polCore))
                        FilesEx.delete(new File(a.getFilesDir(), "repair-preview.txt"));
                    store.saveConfig(next);
                    SharedPreferences setup = a.getSharedPreferences("setup", 0);
                    String newMode = managed ? "local" : "external";
                    SharedPreferences.Editor progress = setup.edit().putBoolean("connection_confirmed", true);
                    if (!newMode.equals(setup.getString("mode", ""))) {
                        RuntimePresets.initializeNewSetup(a);
                        progress.putString("mode", newMode).remove("restore_pending");
                    }
                    progress.apply();
                    draft.clear();
                    rebuildConnection(a, body);
                    notice(a, "Connection saved");
                } catch (Exception e) {
                    notice(a, e.getMessage());
                }
            });

            String loginHost = local ? LOOPBACK : old.host;
            section(body, "Saved quick login");
            String empty = "No saved login for " + loginHost + ". You can remember your account and password on Play.";
            TextView account = label(body, "");
            Button forget = action(body, "saved_login", "Forget saved login", false, () -> {
                try {
                    // A draft address never gains access to the saved connection's credentials.
                    if (SavedLogin.matches(a, loginHost)) SavedLogin.forget(a);
                    account.setText(empty);
                    body.findViewWithTag("saved_login").setEnabled(false);
                    notice(a, "Saved login removed");
                } catch (Exception e) {
                    notice(a, e.getMessage());
                }
            });
            Runnable refreshLogin = () -> {
                String selectedHost = mode.getSelectedItemPosition() == 1 ? LOOPBACK : host.getText().toString().trim();
                boolean sameHost = loginHost.equalsIgnoreCase(selectedHost);
                boolean saved = sameHost && SavedLogin.matches(a, loginHost);
                forget.setEnabled(saved && !WorkService.busy);
                if (!sameHost) account.setText("Save the connection to manage quick login for this address.");
                else account.setText(saved ? SavedLogin.account(a, loginHost) + " · " + loginHost : empty);
            };
            watch(host, value -> refreshLogin.run());
            refreshLogin.run();
        } catch (Exception e) {
            hint(body, "Could not read the connection. " + e.getMessage());
        }
    }

    private static void rebuildConnection(MainActivity a, LinearLayout body) {
        body.removeAllViews();
        connectionForm(a, body);
        LauncherSettings.refreshSummaries(body);
    }

    static LauncherSettings.Group server(MainActivity a) {
        SharedPreferences prefs = a.getSharedPreferences("server", 0);
        return new LauncherSettings.Group("server", "Server", () ->
            (prefs.getBoolean("proot_acceleration", true) ? "Acceleration on" : "Compatibility mode")
            + " · " + prefs.getInt("checkpoint_keep", 5) + " checkpoints",
            Arrays.asList(entry("proot_acceleration", "Server runtime acceleration", "syscall filtering compatibility boot startup"),
                entry("game_first", "Give the game priority", "FPS stutter processor cores priority performance"),
                entry("checkpoint_keep", "Checkpoint retention", "keep limit database recovery backups generations")),
            body -> {
                ServerRuntime runtime = ServerRuntime.get(a);
                boolean editable = !runtime.alive() && !WorkService.busy;
                toggle(body, "proot_acceleration", "Server runtime acceleration",
                    editable ? "Use syscall filtering at server startup when supported."
                        : "Stop the server and finish the active operation to change acceleration.",
                    prefs.getBoolean("proot_acceleration", true), editable, on -> {
                        if (!runtime.alive() && !WorkService.busy) prefs.edit().putBoolean("proot_acceleration", on).apply();
                    });
                toggle(body, "game_first", "Give the game priority",
                    editable ? "Once the server is ready, it runs at lower priority and leaves the three fastest cores to the game."
                        : "Stop the server and finish the active operation to change this.",
                    prefs.getBoolean("game_first", true), editable, on -> {
                        if (!runtime.alive() && !WorkService.busy) prefs.edit().putBoolean("game_first", on).apply();
                    });
                File receipt = new File(runtime.logs, "proot-acceleration.json");
                if (receipt.isFile()) {
                    try {
                        JSONObject result = new JSONObject(FilesEx.read(receipt, 65536));
                        hint(body, "Last server start · " + ("syscall_filter".equals(result.optString("mode"))
                            ? "Acceleration confirmed" : "Compatibility mode"));
                    } catch (Exception ignored) { }
                }
                int selected = 2;
                for (int i = 0; i < CHECKPOINT_COUNTS.length; i++)
                    if (CHECKPOINT_COUNTS[i] == prefs.getInt("checkpoint_keep", 5)) selected = i;
                choice(body, "checkpoint_keep", "Checkpoint retention", "Older checkpoints are pruned after the next successful checkpoint.",
                    new String[]{"Keep 2", "Keep 3", "Keep 5", "Keep 10"}, selected, !WorkService.busy,
                    position -> prefs.edit().putInt("checkpoint_keep", CHECKPOINT_COUNTS[position]).apply());
            });
    }

    static LauncherSettings.Group build(MainActivity a) {
        SharedPreferences prefs = a.getSharedPreferences("server", 0);
        return new LauncherSettings.Group("build-defaults", "Build defaults", () ->
            prefs.getInt("jobs", 2) + " build workers · " + (prefs.getBoolean("solo_world", false) ? "Handheld solo" : "Standard world"),
            Arrays.asList(entry("jobs", "Build workers", "compile parallel jobs threads j2"),
                entry("solo_world", "Handheld solo features", "squadmates fishing crafting caskets auction house"),
                entry("local_zones", "Run zones in one local map process", "single zone process staging server map"),
                entry("database", "Default database name", "fresh imported SQL xidb")),
            body -> {
                boolean editable = !WorkService.busy;
                String[] jobs = new String[16];
                for (int i = 0; i < jobs.length; i++) jobs[i] = String.valueOf(i + 1);
                choice(body, "jobs", "Build workers", "Parallel compiler jobs for the next build. More workers use more memory.",
                    jobs, Math.max(1, Math.min(16, prefs.getInt("jobs", 2))) - 1, editable,
                    index -> prefs.edit().putInt("jobs", index + 1).apply());
                toggle(body, "solo_world", "Build with handheld solo features", "Applies the solo-world integration to the next supported source build.",
                    prefs.getBoolean("solo_world", false), editable, on -> prefs.edit().putBoolean("solo_world", on).apply());
                toggle(body, "local_zones", "Run zones in one local map process", "Used the next time you stage the build and database.",
                    prefs.getBoolean("local_zones", true), editable, on -> prefs.edit().putBoolean("local_zones", on).apply());
                String savedName = prefs.getString("database", "xidb");
                Bundle draft = draft(a, "build-defaults", savedName);
                label(body, "Default database name");
                EditText name = new EditText(a);
                name.setContentDescription("Default database name");
                name.setTag("database");
                name.setSingleLine();
                name.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
                name.setText(draft.getString("database", savedName));
                watch(name, value -> remember(draft, "database", value, prefs.getString("database", "xidb")));
                name.setEnabled(editable);
                body.addView(name);
                hint(body, "Used for fresh databases and imported SQL. Copying player data uses the active database name.");
                action(body, "save_database", "Save database name", editable, () -> {
                    String value = name.getText().toString().trim();
                    if (!value.matches("[A-Za-z][A-Za-z0-9_]{0,47}")) {
                        name.setError("Start with a letter. Use up to 48 letters, digits or underscores.");
                        name.requestFocus();
                        return;
                    }
                    prefs.edit().putString("database", value).apply();
                    draft.clear();
                    draft.putString("source", value);
                    name.setText(value);
                    notice(a, "Database name saved");
                });
            });
    }

    static LauncherSettings.Group controller(MainActivity a) {
        SharedPreferences prefs = a.getSharedPreferences("controller", 0);
        List<LauncherSettings.Entry> entries = new ArrayList<>();
        entries.add(entry("enabled", "Enable native gamepad", "controller joystick DInput"));
        for (int i = 0; i < ControllerInput.NAMES.length; i++) {
            entries.add(entry("button_" + i, ControllerInput.NAMES[i] + " binding", "controller gamepad button mapping"));
        }
        entries.add(entry("swap_sticks", "Swap left and right sticks", "axes analog controller"));
        entries.add(entry("invert_left_y", "Invert left stick Y", "axis vertical controller"));
        entries.add(entry("invert_right_y", "Invert right stick Y", "axis vertical camera controller"));
        entries.add(entry("deadzone", "Stick dead zone", "deadzone analog sensitivity"));
        entries.add(entry("save_mapping", "Save controller mapping", "apply bindings"));
        entries.add(entry("reset_mapping", "Restore default mapping", "reset gamepad controls"));
        entries.add(entry("setup_gamepad", "Open FFXI gamepad setup", "FFXI config calibrate detection"));
        return new LauncherSettings.Group("controller", "Controller", () ->
            (prefs.getBoolean("enabled", true) ? "Native gamepad on" : "Native gamepad off")
                + " · " + prefs.getInt("deadzone", 18) + "% dead zone",
            entries, body -> controllerForm(a, body, prefs));
    }

    private static void controllerForm(MainActivity a, LinearLayout body, SharedPreferences prefs) {
        boolean editable = !WorkService.busy;
        Bundle draft = draft(a, "controller", String.valueOf(prefs.getAll().hashCode()));
        Switch enabled = toggle(body, "enabled", "Enable native gamepad",
            "Save your mapping below, then reopen the client display to apply it.",
            draft.getBoolean("enabled", prefs.getBoolean("enabled", true)), editable,
            on -> remember(draft, "enabled", on, prefs.getBoolean("enabled", true)));
        String[] targets = new String[21];
        targets[0] = "Unmapped";
        for (int i = 1; i <= 16; i++) targets[i] = "Gamepad button " + i;
        System.arraycopy(ControllerInput.NAMES, 12, targets, 17, 4);
        section(body, "Button bindings");
        Spinner[] buttons = new Spinner[ControllerInput.NAMES.length];
        for (int i = 0; i < buttons.length; i++) {
            String key = "button_" + i;
            int fallback = i < 12 ? i + 1 : 17 + i - 12;
            int value = draft.getInt(key, prefs.getInt(key, fallback));
            buttons[i] = choice(body, key, ControllerInput.NAMES[i], "", targets,
                Math.max(0, Math.min(targets.length - 1, value)), editable,
                index -> remember(draft, key, index, prefs.getInt(key, fallback)));
        }
        section(body, "Sticks & dead zone");
        Switch swap = toggle(body, "swap_sticks", "Swap left and right sticks", "",
            draft.getBoolean("swap_sticks", prefs.getBoolean("swap_sticks", false)), editable,
            on -> remember(draft, "swap_sticks", on, prefs.getBoolean("swap_sticks", false)));
        Switch left = toggle(body, "invert_left_y", "Invert left stick Y", "",
            draft.getBoolean("invert_left_y", prefs.getBoolean("invert_left_y", false)), editable,
            on -> remember(draft, "invert_left_y", on, prefs.getBoolean("invert_left_y", false)));
        Switch right = toggle(body, "invert_right_y", "Invert right stick Y", "",
            draft.getBoolean("invert_right_y", prefs.getBoolean("invert_right_y", false)), editable,
            on -> remember(draft, "invert_right_y", on, prefs.getBoolean("invert_right_y", false)));
        int initial = Math.max(0, Math.min(35, draft.getInt("deadzone", prefs.getInt("deadzone", 18))));
        TextView percent = label(body, "Stick dead zone · " + initial + "%");
        SeekBar dead = new SeekBar(a);
        dead.setTag("deadzone");
        dead.setContentDescription("Stick dead zone, " + initial + " percent");
        dead.setMax(35);
        dead.setProgress(initial);
        dead.setEnabled(editable);
        dead.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onProgressChanged(SeekBar control, int progress, boolean fromUser) {
                remember(draft, "deadzone", progress, prefs.getInt("deadzone", 18));
                percent.setText("Stick dead zone · " + progress + "%");
                control.setContentDescription("Stick dead zone, " + progress + " percent");
            }
            @Override public void onStartTrackingTouch(SeekBar control) { }
            @Override public void onStopTrackingTouch(SeekBar control) { }
        });
        body.addView(dead);
        action(body, "save_mapping", "Save controller mapping", editable, () -> {
            SharedPreferences.Editor edit = prefs.edit().putBoolean("enabled", enabled.isChecked())
                .putBoolean("swap_sticks", swap.isChecked()).putBoolean("invert_left_y", left.isChecked())
                .putBoolean("invert_right_y", right.isChecked()).putInt("deadzone", dead.getProgress());
            for (int i = 0; i < buttons.length; i++) edit.putInt("button_" + i, buttons[i].getSelectedItemPosition());
            edit.apply();
            draft.clear();
            draft.putString("source", String.valueOf(prefs.getAll().hashCode()));
            LauncherSettings.refreshSummaries(body);
            notice(a, "Controller mapping saved. Reopen the client display to apply it.");
        });
        action(body, "reset_mapping", "Restore default mapping", editable, () -> {
            SharedPreferences.Editor edit = prefs.edit().remove("enabled").remove("swap_sticks")
                .remove("invert_left_y").remove("invert_right_y").remove("deadzone");
            for (int i = 0; i < buttons.length; i++) edit.remove("button_" + i);
            edit.apply();
            draft.clear();
            body.removeAllViews();
            controllerForm(a, body, prefs);
            LauncherSettings.refreshSummaries(body);
            notice(a, "Default mapping restored. Reopen the client display to apply it.");
        });
        boolean canConfigure = editable && !ClientRuntime.get(a).alive();
        action(body, "setup_gamepad", "Open FFXI gamepad setup", canConfigure, () -> {
            if (!ClientRuntime.get(a).alive() && !WorkService.busy) a.startInitialization("gamepad-config");
        });
        hint(body, canConfigure ? "Assign movement, camera and actions to your gamepad inside FFXI."
            : "Stop the client and finish the active operation to open FFXI gamepad setup.");
    }

    private static void notice(Context context, String message) {
        Toast.makeText(context, message, Toast.LENGTH_LONG).show();
    }
}
