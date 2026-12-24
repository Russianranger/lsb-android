package io.github.russianranger.lsb;

import android.content.SharedPreferences;
import android.os.Bundle;
import android.os.Looper;
import android.view.View;
import android.widget.*;
import io.github.russianranger.lsb.core.FilesEx;
import io.github.russianranger.lsb.core.LaunchConfig;
import java.io.File;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.Shadows;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.LooperMode;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, manifest = Config.NONE)
@LooperMode(LooperMode.Mode.PAUSED)
public class WorldSettingsEditorsTest {
    private MainActivity activity;
    private ActivityController<MainActivity> lifecycle;

    @Before public void setup() throws Exception {
        WorkService.busy = false;
        SessionBackup.active = false;
        SessionBackup.recoveryError = "";
        ClientRuntime.resetAfterRestore();
        ServerRuntime.resetAfterRestore();
        lifecycle = Robolectric.buildActivity(MainActivity.class).setup();
        activity = lifecycle.get();
        for (String file : new String[]{"controller", "server", "setup", "quick_login", "runtime"})
            activity.getSharedPreferences(file, 0).edit().clear().commit();
        FilesEx.delete(new File(MainActivity.storage(activity), "session"));
    }

    private LinearLayout open(LauncherSettings.Group group) {
        LinearLayout form = new LinearLayout(activity);
        form.setOrientation(LinearLayout.VERTICAL);
        group.editor.accept(form);
        return form;
    }

    @Test public void controllerAppliesWholeDraftIncludingExistingBindingsAndAxes() {
        SharedPreferences prefs = activity.getSharedPreferences("controller", 0);
        prefs.edit().putInt("button_9", 16).putBoolean("invert_left_y", true).putInt("preserved", 47).commit();
        LinearLayout form = open(WorldSettingsEditors.controller(activity));
        for (int i = 0; i < ControllerInput.NAMES.length; i++)
            assertNotNull(form.findViewWithTag("button_" + i));
        ((Spinner)form.findViewWithTag("button_15")).setSelection(3);
        ((SeekBar)form.findViewWithTag("deadzone")).setProgress(23);
        ((Switch)form.findViewWithTag("swap_sticks")).setChecked(true);
        assertFalse(prefs.contains("deadzone"));
        ((Button)form.findViewWithTag("save_mapping")).performClick();
        assertEquals(3, prefs.getInt("button_15", 0));
        assertEquals(16, prefs.getInt("button_9", 0));
        assertTrue(prefs.getBoolean("invert_left_y", false));
        assertTrue(prefs.getBoolean("swap_sticks", false));
        assertEquals(23, prefs.getInt("deadzone", 0));
        ((Button)form.findViewWithTag("reset_mapping")).performClick();
        assertFalse(prefs.contains("button_15"));
        assertEquals(47, prefs.getInt("preserved", 0));
        assertEquals(18, ((SeekBar)form.findViewWithTag("deadzone")).getProgress());
    }

    @Test public void savingDifferentHostPreservesBoundLoginAndInvalidatesCachedRepair() throws Exception {
        MainActivity.store(activity).saveConfig(new LaunchConfig("alpha.example", "US"));
        activity.getSharedPreferences("setup", 0).edit().putString("mode", "external").commit();
        SavedLogin.save(activity, "alpha.example", "testacct", "abcdefgh");
        File preview = new File(activity.getFilesDir(), "repair-preview.txt");
        FilesEx.text(preview, "old");
        LinearLayout form = open(WorldSettingsEditors.connection(activity));
        ((EditText)form.findViewWithTag("host")).setText("beta.example");
        ((Spinner)form.findViewWithTag("region")).setSelection(2);
        ((Button)form.findViewWithTag("save_connection")).performClick();
        LaunchConfig next = MainActivity.store(activity).config();
        assertEquals("beta.example", next.host);
        assertEquals("JP", next.region);
        assertFalse(preview.exists());
        assertTrue(SavedLogin.matches(activity, "alpha.example"));
        assertFalse(SavedLogin.matches(activity, "beta.example"));
        assertFalse(form.findViewWithTag("saved_login").isEnabled());
        ((Spinner)form.findViewWithTag("mode")).setSelection(1);
        ((Button)form.findViewWithTag("save_connection")).performClick();
        assertTrue(SetupGuide.local(activity));
        assertEquals("127.0.0.1", MainActivity.store(activity).config().host);
        assertFalse(form.findViewWithTag("host").isEnabled());
    }

    @Test public void invalidHostAndDatabaseNamesKeepTheirWorkingValues() throws Exception {
        MainActivity.store(activity).saveConfig(new LaunchConfig("alpha.example", "US"));
        activity.getSharedPreferences("setup", 0).edit().putString("mode", "external").commit();
        LinearLayout connection = open(WorldSettingsEditors.connection(activity));
        ((EditText)connection.findViewWithTag("host")).setText("bad host");
        ((Button)connection.findViewWithTag("save_connection")).performClick();
        assertEquals("alpha.example", MainActivity.store(activity).config().host);
        SharedPreferences prefs = activity.getSharedPreferences("server", 0);
        prefs.edit().putString("database", "my_data").commit();
        LinearLayout build = open(WorldSettingsEditors.build(activity));
        ((EditText)build.findViewWithTag("database")).setText("bad-db");
        ((Button)build.findViewWithTag("save_database")).performClick();
        assertEquals("my_data", prefs.getString("database", ""));
        ((EditText)build.findViewWithTag("database")).setText("other_db");
        ((Button)build.findViewWithTag("save_database")).performClick();
        assertEquals("other_db", prefs.getString("database", ""));
    }

    @Test public void explicitDraftsSurviveSwitchesAndRecreationWithoutSavingOrExposingCredentials() throws Exception {
        MainActivity.store(activity).saveConfig(new LaunchConfig("alpha.example", "US"));
        activity.getSharedPreferences("setup", 0).edit().putString("mode", "external").commit();
        SavedLogin.save(activity, "alpha.example", "testacct", "secret123");
        activity.openSettings("connection-login", "host");
        View root = activity.getWindow().getDecorView();
        ((EditText)root.findViewWithTag("host")).setText("draft.example");
        assertFalse(root.findViewWithTag("saved_login").isEnabled());
        activity.openSettings("controller", "deadzone");
        ((SeekBar)root.findViewWithTag("deadzone")).setProgress(29);
        ((Switch)root.findViewWithTag("invert_right_y")).setChecked(true);
        Spinner button = root.findViewWithTag("button_0");
        button.setSelection(19);
        Shadows.shadowOf(Looper.getMainLooper()).idle();
        activity.openSettings("build-defaults", "database");
        ((EditText)root.findViewWithTag("database")).setText("pending_db");
        Bundle state = new Bundle();
        lifecycle.pause().saveInstanceState(state).stop().destroy();
        Bundle drafts = state.getBundle("launcherSettings").getBundle("drafts");
        Bundle connection = drafts.getBundle("connection-login");
        assertEquals("draft.example", connection.getString("host"));
        for (String key : connection.keySet()) {
            assertFalse(String.valueOf(connection.get(key)).contains("testacct"));
            assertFalse(String.valueOf(connection.get(key)).contains("secret123"));
        }
        lifecycle = Robolectric.buildActivity(MainActivity.class).create(state).start().resume().visible();
        activity = lifecycle.get();
        root = activity.getWindow().getDecorView();
        assertEquals("pending_db", ((EditText)root.findViewWithTag("database")).getText().toString());
        assertFalse(activity.getSharedPreferences("server", 0).contains("database"));
        activity.openSettings("connection-login", "host");
        assertEquals("draft.example", ((EditText)root.findViewWithTag("host")).getText().toString());
        assertEquals("alpha.example", MainActivity.store(activity).config().host);
        assertFalse(root.findViewWithTag("saved_login").isEnabled());
        activity.openSettings("controller", "deadzone");
        assertEquals(29, ((SeekBar)root.findViewWithTag("deadzone")).getProgress());
        assertEquals(19, ((Spinner)root.findViewWithTag("button_0")).getSelectedItemPosition());
        assertTrue(((Switch)root.findViewWithTag("invert_right_y")).isChecked());
        assertFalse(activity.getSharedPreferences("controller", 0).contains("deadzone"));
        ((Button)root.findViewWithTag("save_mapping")).performClick();
        assertEquals(29, activity.getSharedPreferences("controller", 0).getInt("deadzone", 0));
        assertTrue(SavedLogin.matches(activity, "alpha.example"));
    }

    @Test public void runningServerLocksAccelerationAndHostButHasIndependentCheckpointLimit() throws Exception {
        ServerRuntime server = ServerRuntime.get(activity);
        java.lang.reflect.Field active = ServerRuntime.class.getDeclaredField("active");
        active.setAccessible(true);
        active.setBoolean(server, true);
        try {
            LinearLayout form = open(WorldSettingsEditors.server(activity));
            assertFalse(form.findViewWithTag("proot_acceleration").isEnabled());
            assertFalse(form.findViewWithTag("game_first").isEnabled());
            Spinner keep = form.findViewWithTag("checkpoint_keep");
            assertTrue(keep.isEnabled());
            assertEquals(4, keep.getCount());
            assertEquals("Keep 5", keep.getSelectedItem());
            assertEquals("Keep 10", keep.getAdapter().getItem(3));
            assertFalse(open(WorldSettingsEditors.connection(activity)).findViewWithTag("save_connection").isEnabled());
        } finally {
            active.setBoolean(server, false);
        }
        Switch first = open(WorldSettingsEditors.server(activity)).findViewWithTag("game_first");
        assertTrue(first.isEnabled() && first.isChecked());
        first.setChecked(false);
        assertFalse(activity.getSharedPreferences("server", 0).getBoolean("game_first", true));
    }
}
