package io.github.russianranger.lsb;

import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.Switch;
import android.widget.TextView;
import io.github.russianranger.lsb.core.FilesEx;
import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.LooperMode;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33, manifest=Config.NONE)
@LooperMode(LooperMode.Mode.PAUSED)
public class SoloRulesEditorTest {
    private static final String WORLD = "0f1e2d3c-1111-2222-3333-444455556666", OTHER = "0f1e2d3c-9999-2222-3333-444455556666";
    private ActivityController<MainActivity> lifecycle;
    private MainActivity activity;
    private File state;
    private JSONArray rules;

    @Before public void setup() throws Exception {
        WorkService.busy = false;
        ServerRuntime.resetAfterRestore();
        lifecycle = Robolectric.buildActivity(MainActivity.class).setup();
        activity = lifecycle.get();
        state = ServerRuntime.get(activity).state;
        FilesEx.delete(state);
        // The file that both the launcher and the server read.
        rules = new JSONObject(new String(Files.readAllBytes(new File("server/solo_world/modules/handheld_solo/rules.json").toPath()), StandardCharsets.UTF_8)).getJSONArray("rules");
    }
    @After public void cleanup() throws Exception {
        FilesEx.delete(state);
        lifecycle.pause().stop().destroy();
    }

    private void write(String name, String text) throws Exception {
        File file = new File(state, name);
        file.getParentFile().mkdirs();
        Files.write(file.toPath(), text.replace('\'', '"').getBytes(StandardCharsets.UTF_8));
    }
    private void deploy(String generation, int format) throws Exception {
        write("active.json", "{'current':'" + generation + "'}");
        write("generations/" + generation + "/deployment.json", "{'generation':'" + generation + "','build':{'solo_world':" + format + "}}");
    }
    private LinearLayout form() {
        LinearLayout body = new LinearLayout(activity);
        body.setOrientation(LinearLayout.VERTICAL);
        SoloRulesEditor.form(activity, rules, body);
        activity.setContentView(body);
        return body;
    }
    private static boolean shows(View root, String part) {
        if (root instanceof TextView && ((TextView) root).getText().toString().contains(part)) return true;
        if (root instanceof ViewGroup) for (int i = 0; i < ((ViewGroup) root).getChildCount(); i++) if (shows(((ViewGroup) root).getChildAt(i), part)) return true;
        return false;
    }
    private JSONObject pending() throws Exception { return new JSONObject(FilesEx.read(new File(state, "solo-rules-pending.json"), 16384)); }

    @Test public void olderAndStandardWorldsExplainTheWayInsteadOfOfferingDeadControls() throws Exception {
        assertTrue(shows(form(), "Build and deploy one"));
        deploy(WORLD, 6);
        LinearLayout body = form();
        assertTrue(shows(body, "keep your current player data"));
        assertNull(body.findViewWithTag("signet"));
        assertFalse(new File(state, "solo-rules-pending.json").exists());
    }

    @Test public void choicesAddUpForTheActiveWorldAndShowWhatTheServerApplied() throws Exception {
        deploy(WORLD, 7);
        write("solo-rules.json", "{'format':1,'generation':'" + WORLD + "','values':{'signet':1,'nm_respawn':50},'message':''}");
        LinearLayout body = form();
        for (int i = 0; i < rules.length(); i++) assertNotNull(rules.getJSONObject(i).getString("id"), body.findViewWithTag(rules.getJSONObject(i).getString("id")));
        assertTrue(((Switch) body.findViewWithTag("signet")).isChecked());
        assertEquals("50%", ((Spinner) body.findViewWithTag("nm_respawn")).getSelectedItem());
        assertFalse("opening the page is read-only", new File(state, "solo-rules-pending.json").exists());
        ((Switch) body.findViewWithTag("signet")).setChecked(false);
        ((Switch) body.findViewWithTag("quest_waits")).performClick();
        JSONObject request = pending();
        assertEquals(WORLD, request.getString("generation"));
        assertEquals(0, request.getJSONObject("values").getInt("signet"));
        assertEquals("a second change keeps the first", 2, request.getJSONObject("values").length());
        assertTrue(shows(body, "Applies when the server starts"));
        // Reopened before the server took it: the request is shown, not the old value.
        assertFalse(((Switch) form().findViewWithTag("signet")).isChecked());
        // Another world never inherits a request or a snapshot.
        deploy(OTHER, 7);
        body = form();
        assertFalse(((Switch) body.findViewWithTag("signet")).isChecked());
        assertEquals("Normal", ((Spinner) body.findViewWithTag("nm_respawn")).getSelectedItem());
        assertTrue(((Switch) body.findViewWithTag("quest_waits")).isChecked());
    }
}
