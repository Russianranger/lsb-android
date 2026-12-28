package io.github.russianranger.lsb;

import android.app.AlertDialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.widget.LinearLayout;
import android.widget.Toast;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.function.Consumer;
import java.util.function.Supplier;

/** Builds the search index and the controls that own each client preference together. */
final class ClientSettingsEditors {
    private final MainActivity activity;
    private final SharedPreferences prefs;
    private final List<LauncherSettings.Entry> entries = new ArrayList<>();
    private final List<Consumer<LinearLayout>> rows = new ArrayList<>();
    private static final String[] RESOLUTIONS = {"windowed720", "windowed540", "preserve", "restore"};
    private static final String[] RESOLUTION_LABELS = {"Windowed 1280 × 720", "Windowed 960 × 540", "Keep current resolution", "Restore original resolution"};
    private static final String[] RENDERERS = {"turnip26", "turnip24", "software"};
    private static final String[] RENDERER_LABELS = {"Turnip 26", "Turnip 24", "Software"};
    private static final String[] TRIALS = {"none", "one_compiler", "cached_dynamic", "gpl_fast"};

    private ClientSettingsEditors(MainActivity activity) {
        this.activity = activity;
        this.prefs = activity.getSharedPreferences("runtime", 0);
    }

    private interface Row {
        void build(LinearLayout parent, String id, String title);
    }

    private LauncherSettings.Group group(String id, String title, Supplier<String> summary) {
        return new LauncherSettings.Group(id, title, summary, entries, this::render);
    }

    private void render(LinearLayout parent) {
        for (Consumer<LinearLayout> row : rows) row.accept(parent);
    }

    private void rebuild(LinearLayout parent) {
        parent.removeAllViews();
        render(parent);
        LauncherSettings.refreshSummaries(parent);
    }

    private void add(String id, String title, String aliases, Row row) {
        entries.add(new LauncherSettings.Entry(id, title, aliases));
        rows.add(parent -> row.build(parent, id, title));
    }

    private void section(String title) {
        rows.add(parent -> SettingsRows.section(parent, title));
    }

    private void toggle(String id, String title, String aliases, String key, boolean fallback, String hint) {
        add(id, title, aliases, (p, tag, name) -> SettingsRows.toggle(p, tag, name, hint, prefs.getBoolean(key, fallback),
            true, enabled -> prefs.edit().putBoolean(key, enabled).apply()));
    }

    private void choice(String id, String title, String aliases, String key, String[] values, String[] labels, String hint) {
        add(id, title, aliases, (p, tag, name) -> SettingsRows.choice(p, tag, name, hint, labels,
            index(values, prefs.getString(key, values[0])), true, i -> prefs.edit().putString(key, values[i]).apply()));
    }

    private static int index(String[] values, String value) {
        return Math.max(0, Arrays.asList(values).indexOf(value));
    }

    static LauncherSettings.Group client(MainActivity activity) {
        ClientSettingsEditors e = new ClientSettingsEditors(activity);
        ClientRuntime runtime = ClientRuntime.get(activity);
        e.add("updater-engine", "PlayOnline updater engine", "runtime FEX Box64 follow game file checks", (p, id, title) -> {
            String[] values = {"follow", "box64", "fex"};
            String hint = e.updaterLock();
            if (hint.isEmpty()) hint = "Used for the next PlayOnline update. Box64 is the faster tested option on Thor.";
            if (!runtime.fexInstalled()) hint += " Install FEX in Tools before running PlayOnline with FEX.";
            SettingsRows.choice(p, id, title, hint, new String[]{"Follow gameplay engine", "Box64", "FEX"},
                index(values, e.prefs.getString("updater_engine", "follow")), e.updaterLock().isEmpty(), i -> {
                    try {
                        RuntimePresets.updater(activity, values[i]);
                    } catch (IOException ex) {
                        Toast.makeText(activity, ex.getMessage(), Toast.LENGTH_LONG).show();
                        e.rebuild(p);
                    }
                });
        });
        e.updaterToggle("updater-acceleration", "Updater runtime acceleration", "PlayOnline syscall filtering compatibility",
            "updater_syscall_filter", "Reduces file-check overhead when supported. Applies the next time you open the updater.");
        e.updaterToggle("updater-graphics", "Hardware PlayOnline graphics", "GPU updater compatibility renderer",
            "updater_hardware_graphics", "Uses the GPU for the next PlayOnline session, with a compatibility fallback.");
        e.add("preserve-import", "Preserve settings on client import", "FFXI USER PlayOnline usr retain files ZIP", (p, id, title) -> {
            SharedPreferences preparation = activity.getSharedPreferences("preparation", 0);
            SettingsRows.toggle(p, id, title, "Keeps your current FFXI USER and PlayOnline usr files when importing another client ZIP.",
                preparation.getBoolean("preserve_on_import", true), true,
                value -> preparation.edit().putBoolean("preserve_on_import", value).apply());
        });
        return e.group("client-updates", "Client & updates", () -> RuntimePresets.updaterLabel(activity));
    }

    private String updaterLock() {
        if (ClientRuntime.get(activity).alive()) return "Stop the client or updater to change this setting.";
        if (ServerRuntime.get(activity).alive()) return "Stop the managed server to change this setting.";
        if (WorkService.busy) return "Wait for the current operation to finish.";
        return "";
    }

    private void updaterToggle(String id, String title, String aliases, String key, String hint) {
        add(id, title, aliases, (p, tag, name) -> {
            String lock = updaterLock();
            SettingsRows.toggle(p, tag, name, lock.isEmpty() ? hint : lock, prefs.getBoolean(key, true), lock.isEmpty(),
                enabled -> prefs.edit().putBoolean(key, enabled).apply());
        });
    }

    static LauncherSettings.Group display(MainActivity activity) {
        ClientSettingsEditors e = new ClientSettingsEditors(activity);
        e.choice("resolution", "Game resolution", "display profile windowed 1280x720 960x540 original restore",
            "display_profile", RESOLUTIONS, RESOLUTION_LABELS, "Applied at the next game launch. 960 × 540 reduces rendering load.");
        e.add("fullscreen", "Fullscreen app and game", "immersive Android system bars", (p, id, title) ->
            SettingsRows.toggle(p, id, title, "Hides Android bars immediately. Swipe from an edge to show them.",
                Fullscreen.enabled(activity), true, value -> Fullscreen.set(activity, value)));
        e.add("second-screen", "Second screen companion", "second screen dual display Thor companion squadmates inventory map actions",
            (p, id, title) -> SettingsRows.toggle(p, id, title,
                "Show a touch panel on a second display while FFXI is open. Live map, inventory and squad controls use your managed solo server.",
                CompanionDisplay.enabled(activity), true, enabled -> CompanionDisplay.saveEnabled(activity, enabled)));
        e.choice("frame-rate", "Game frame rate", "FPS 30 60 frame rate unlock steady automatic smooth speed", FrameRateControl.KEY,
            FrameRateControl.CHOICES.toArray(new String[0]), FrameRateControl.LABELS,
            "Applies at the next game launch, and can be changed in the game menu. The new timings hold the frame rate, keep the world at its real speed "
            + "and remove the short stop once a second. 60 FPS creates more heat.");
        e.toggle("quick-visibility", "Quick visibility checks", "FPS speed performance busy town crowd hidden characters occlusion", FrameRateControl.VISIBILITY, true,
            "The game stops waiting for the graphics chip to learn which characters are hidden. This helps most where many characters stand. "
            + "One can appear a few frames late. Needs one of the new frame rates, and can be changed in the game menu.");
        e.toggle("fast-core", "Fastest core for the game", "FPS speed performance processor CPU prime core affinity heat", FrameRateControl.FAST_CORE, true,
            "Keeps the game on the fastest processor core and other work off it. The app lets go of it while Android reports heat. Applies at the next game launch.");
        e.add("refresh-rate", "Display refresh cap", "Hz FPS 30 60 display rate", (p, id, title) ->
            SettingsRows.choice(p, id, title, "Limits display updates for the next session. Only used with the game's own timing; the other frame rates use 60 Hz.",
                new String[]{"30 Hz", "60 Hz"}, e.prefs.getInt("display_fps", 30) == 60 ? 1 : 0, true,
                i -> e.prefs.edit().putInt("display_fps", i == 1 ? 60 : 30).apply()));
        e.toggle("borderless", "Remove game window borders", "window frame borderless", "borderless", true,
            "Removes the Windows frame from windowed FFXI on the next launch.");
        e.toggle("fps-overlay", "Show game FPS", "DXVK overlay HUD frame rate", "dxvk_hud", true, "Displays the DXVK frame counter in game.");
        e.gameplay();
        e.compatibility();
        return e.group("display-performance", "Display & performance", () -> displaySummary(activity));
    }

    static String displaySummary(Context context) {
        SharedPreferences prefs = context.getSharedPreferences("runtime", 0);
        return RESOLUTION_LABELS[index(RESOLUTIONS, prefs.getString("display_profile", RESOLUTIONS[0]))]
            + " · " + (FrameRateControl.chosen(prefs).equals(FrameRateControl.CLIENT) ? prefs.getInt("display_fps", 30) + " Hz"
                : FrameRateControl.shortLabel(FrameRateControl.chosen(prefs))) + " · "
            + RENDERER_LABELS[index(RENDERERS, prefs.getString("renderer", RENDERERS[0]))];
    }

    private void gameplay() {
        ClientRuntime rt = ClientRuntime.get(activity);
        section("Gameplay runtime");
        add("gameplay-preset", "Gameplay preset", "Thor tested Box64 custom profile", (p, id, title) -> {
            SettingsRows.action(p, id, title, !rt.alive(), () ->
                new AlertDialog.Builder(activity).setTitle("Apply gameplay preset")
                    .setItems(new String[]{"Thor tested · FEX and tested graphics", "Box64 · keep current graphics"}, (dialog, i) -> {
                        try {
                            RuntimePresets.gameplay(activity, i == 0 ? "thor" : "box64");
                            rebuild(p);
                        } catch (IOException ex) {
                            Toast.makeText(activity, ex.getMessage(), Toast.LENGTH_LONG).show();
                        }
                    }).setNegativeButton("Cancel", null).show());
            SettingsRows.hint(p, RuntimePresets.gameplayLabel(activity) + ". " + (rt.alive()
                ? "Stop the client to apply a preset." : "The Thor preset selects 720p, 60 Hz and two shader workers."));
        });
        add("fex-engine", "FEX gameplay engine", "Box64 native ARM64 Wine Windows environment", (p, id, title) -> {
            boolean active = prefs.getBoolean("fex", false);
            String hint = rt.alive() ? "Stop the client to switch engines." : rt.fexInstalled()
                ? "Uses native ARM64 Wine for the next game launch. Switch off for Box64."
                : "Install the FEX runtime in Tools to use this engine.";
            SettingsRows.toggle(p, id, title, hint, active, !rt.alive() && (active || rt.fexInstalled()), value -> {
                prefs.edit().putBoolean("fex", value).apply();
                rebuild(p);
            });
        });
        add("fex-x87", "FEX faster x87 arithmetic", "FEX 64-bit precision floating point", (p, id, title) ->
            SettingsRows.toggle(p, id, title, rt.alive() ? "Stop the client to change x87 precision." :
                "Uses 64-bit arithmetic with FEX. Switch off for full 80-bit precision.", prefs.getBoolean("fex_x87", false),
                !rt.alive(), value -> prefs.edit().putBoolean("fex_x87", value).apply()));
        choice("renderer", "Gameplay renderer", "Turnip 26 24 DXVK software GPU driver", "renderer", RENDERERS, RENDERER_LABELS,
            "Selects the graphics driver for the next game launch.");
        toggle("dxvk-version", "Use DXVK 2.7.1", "Vulkan D3D graphics 2.5.3 driver", "dxvk_271", false,
            "Switch off for DXVK 2.5.3. Changes apply at the next launch.");
        toggle("gameplay-acceleration", "Gameplay runtime acceleration", "PRoot runtime syscall filtering Trial F game",
            "proot_acceleration", true, "Uses syscall filtering on the tested FEX, Turnip 26, DXVK 2.7.1 and two-worker profile when the startup check passes.");
    }

    private void compatibility() {
        section("Display transport");
        toggle("native-surface", "Native Surface display", "shared memory Android presentation capture",
            "native_surface", true, "Displays frames through Android shared memory. The fallback display handles unsupported sessions.");
        toggle("capture-overlap", "Overlap capture and presentation", "native surface parallel frames",
            "native_capture_overlap", true, "Requests the next native frame as Android presents the current one.");
        toggle("capture-events", "Wake capture on image changes", "native surface event driven polling",
            "native_capture_events", true, "Captures native frames when the image changes. Switch off for fixed polling.");
        toggle("shm-upload", "Shared-memory Vulkan presentation", "Vulkan upload transfers fallback",
            "shm_upload", true, "Reduces transfer traffic when the startup check succeeds.");
        toggle("compressed-display", "Compress fallback display transfer", "lossless compressed bitmap RFB",
            "compressed_display", true, "Uses lossless compression when the native display is off or unavailable.");
        toggle("fast-display", "Lower fallback display color depth", "16-bit color fast RFB",
            "fast_display", true, "Uses 16-bit color on the fallback path. Reopen the game display to apply.");

        section("Shaders and compatibility trials");
        toggle("shader-workers", "Two shader compiler workers", "DXVK parallel shaders performance",
            "dxvk_two_compilers", false, "Improved world-play smoothness on Thor. Applies at the next launch.");
        choice("performance-trial", "Performance trial", "Baseline A D E one compiler cached geometry buffers fewer optimization jobs GPL",
            "performance_trial", TRIALS, new String[]{"Baseline", "A · One compiler worker", "D · Cached geometry buffers", "E · Fewer shader optimization jobs"},
            "A, D and E use compatibility mode during the next session. Select Baseline for normal play.");
        toggle("turnip-sysmem", "Turnip system-memory rendering", "experimental GPU driver sysmem",
            "turnip_sysmem", false, "Experimental. Leave off for the tested two-worker profile.");
        toggle("staged-geometry", "Staged geometry uploads", "experimental DXVK buffers",
            "dxvk_staged_buffers", false, "Experimental. Requires DXVK 2.7.1 and a successful startup check.");
        add("tested-shaders", "Use tested shader settings", "restore shader baseline Trial F", (p, id, title) -> {
            SettingsRows.action(p, id, title, true, () -> {
                prefs.edit().putBoolean("dxvk_two_compilers", true).putBoolean("proot_acceleration", true)
                    .putBoolean("turnip_sysmem", false).putBoolean("dxvk_staged_buffers", false)
                    .putString("performance_trial", "none").apply();
                rebuild(p);
            });
            SettingsRows.hint(p, "Sets Baseline, enables two workers and syscall filtering, and disables system-memory rendering and staged uploads.");
        });
    }

    static LauncherSettings.Group diagnostics(MainActivity activity) {
        ClientSettingsEditors e = new ClientSettingsEditors(activity);
        e.toggle("frame-profile", "Find frame stalls", "FPS stutter hitch slow frame profile timing 30 60 troubleshooting recording",
            "frame_profile", false, "Records what holds up slow frames in the next game session, then switches itself off. Every 15 seconds it goes without one of the speed-ups for six seconds, "
            + "to measure what they bring, so the game is less smooth for that time. Play for five minutes where it is busy, close the game and export a support ZIP.");
        e.toggle("startup-trace", "Capture FFXI startup and graphics", "client startup trace logging recording troubleshooting",
            "startup_trace", false, "Records the next game launch for graphics troubleshooting. Capture can affect FPS.");
        e.toggle("stutter-diagnostics", "Show stutter diagnostics", "DXVK shader activity FPS overlay frame timing",
            "dxvk_diagnostics", false, "Shows shader activity and frame timing on the next game launch.");
        return e.group("diagnostics-capture", "Diagnostics & capture", () ->
            "Frame stalls " + (e.prefs.getBoolean("frame_profile", false) ? "on" : "off") + " · Startup capture " + (e.prefs.getBoolean("startup_trace", false) ? "on" : "off") + " · Stutter overlay "
            + (e.prefs.getBoolean("dxvk_diagnostics", false) ? "on" : "off"));
    }
}
