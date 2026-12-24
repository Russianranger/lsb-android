package io.github.russianranger.lsb;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.Spinner;
import android.widget.TextView;
import io.github.russianranger.lsb.core.LoginRequest;
import java.io.File;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;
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
import org.robolectric.shadows.ShadowAlertDialog;
import static org.junit.Assert.*;
import static org.robolectric.Shadows.shadowOf;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33, manifest=Config.NONE)
@LooperMode(LooperMode.Mode.PAUSED)
public class SquadmatesDialogTest {
    private ActivityController<Activity> activity;
    private SquadMenuClient client;
    private AlertDialog dialog;
    private File directory;

    @Before public void setup() throws Exception {
        activity = Robolectric.buildActivity(Activity.class).setup();
        directory = new File(activity.get().getCacheDir(), "squad-test");
        client = new SquadMenuClient(directory, "account");
        client.begin();
        ClientRuntime.write(new File(directory, "capability.json"), "{\"protocol\":1,\"pid\":123}");
    }
    @After public void cleanup() {
        if (dialog != null) dialog.dismiss();
        client.close();
        activity.pause().stop().destroy();
    }

    private void open() {
        new SquadmatesDialog(activity.get(), client).show();
        dialog = ShadowAlertDialog.getLatestAlertDialog();
    }
    private void waitFor(BooleanSupplier condition) throws Exception {
        long end = System.nanoTime() + TimeUnit.SECONDS.toNanos(6);
        do {
            shadowOf(Looper.getMainLooper()).idle();
            if (condition.getAsBoolean()) return;
            Thread.sleep(12);
        } while (System.nanoTime() < end);
        fail("Expected squad dialog state was not reached");
    }
    private JSONObject take(String action) throws Exception {
        File file = new File(directory, "request.json");
        waitFor(file::isFile);
        JSONObject request = new JSONObject(ClientRuntime.read(file, 4096));
        Files.delete(file.toPath());
        assertEquals(action, request.getString("action"));
        return request;
    }
    private void reply(JSONObject request, boolean ok, String context, String message, JSONObject roster) throws Exception {
        JSONObject response = new JSONObject().put("session", request.getString("session")).put("id", request.getString("id"))
            .put("context", context).put("ok", ok).put("message", message);
        if (roster != null) response.put("roster", roster);
        ClientRuntime.write(new File(directory, "response.json"), response.toString());
        waitFor(() -> dialog.getButton(DialogInterface.BUTTON_NEUTRAL).isEnabled());
    }
    private List<View> walk(View root) {
        List<View> views = new ArrayList<>(); views.add(root);
        if (root instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) root;
            for (int i = 0; i < group.getChildCount(); i++) views.addAll(walk(group.getChildAt(i)));
        }
        return views;
    }
    private <T extends View> List<T> items(AlertDialog from, Class<T> type) {
        List<T> items = new ArrayList<>();
        for (View view : walk(from.getWindow().getDecorView())) if (type.isInstance(view)) items.add(type.cast(view));
        return items;
    }
    private View named(String description) {
        for (View view : items(dialog, View.class)) if (description.contentEquals(view.getContentDescription() == null ? "" : view.getContentDescription())) return view;
        return null;
    }
    private boolean hasText(String text) {
        for (TextView view : items(dialog, TextView.class)) if (view.getText().toString().contains(text)) return true;
        return false;
    }
    private JSONObject roster() throws Exception {
        JSONArray slots = new JSONArray();
        String[] names = {"Mira", "Leo", "River", "Iris", "Tess"};
        String[] states = {"ready", "active", "away", "pending", "leaving"};
        for (int i = 0; i < names.length; i++) slots.put(new JSONObject().put("slot",i+1).put("name",names[i]).put("mainJob","WHM").put("level",8).put("state",states[i]));
        return new JSONObject().put("character",new JSONObject().put("id",91).put("name","Asha"))
            .put("revision","91-3").put("maxStartLevel",4).put("jobs",new JSONArray().put("WAR").put("WHM")).put("slots",slots);
    }
    @Test public void displaysSixSlotsAndUsesTypedCharacterBoundActions() throws Exception {
        open(); JSONObject list = take("list");
        assertEquals("", list.getString("context"));
        assertFalse(dialog.getButton(DialogInterface.BUTTON_POSITIVE).isEnabled());
        reply(list, true, "current", "", roster());
        assertTrue(hasText("Squadmates · Asha")); assertTrue(hasText("Slot 6 · Empty"));
        assertTrue(hasText("Away on a venture")); assertTrue(hasText("Waiting to rejoin")); assertTrue(hasText("Leaving party"));
        assertEquals("Summon Mira WHM",((Button)named("Summon Mira WHM")).getText());
        assertEquals("Dismiss Leo WHM",((Button)named("Dismiss Leo WHM")).getText());
        assertEquals("Create squadmate", dialog.getButton(DialogInterface.BUTTON_POSITIVE).getText());
        assertNotNull(named("Dismiss Iris WHM"));
        assertNull(named("Summon River WHM")); assertNull(named("Summon Tess WHM"));
        named("Summon Mira WHM").performClick(); assertFalse(named("Dismiss Leo WHM").isEnabled());
        JSONObject call = take("call"); assertEquals("current", call.getString("context"));
        assertEquals(1, call.getJSONObject("args").getInt("slot")); assertEquals("91-3",call.getJSONObject("args").getString("revision"));
        reply(call, false, "current", "Cannot summon in this zone.", roster()); assertTrue(hasText("Cannot summon in this zone."));
        named("Dismiss Leo WHM").performClick(); JSONObject dismiss = take("dismiss"); assertEquals(2,dismiss.getJSONObject("args").getInt("slot"));
        reply(dismiss, false, "", "Your character changed. Refresh.", null);
        assertTrue(hasText("Your character changed. Refresh.")); assertNull(named("Summon Mira WHM"));
        assertFalse(dialog.getButton(DialogInterface.BUTTON_POSITIVE).isEnabled());
        dialog.getButton(DialogInterface.BUTTON_NEUTRAL).performClick(); JSONObject refresh = take("list"); assertEquals("",refresh.getString("context"));
        JSONObject refreshed = roster(); refreshed.getJSONArray("slots").getJSONObject(0).put("state", "active");
        reply(refresh,true,"next","",refreshed);
        assertEquals("Dismiss Mira WHM",((Button)named("Dismiss Mira WHM")).getText());
    }
    @Test public void backgroundRefreshPreservesFocusedRowAndQueuesOneTap() throws Exception {
        open(); reply(take("list"),true,"bound","",roster());
        View action = named("Summon Mira WHM"); action.setFocusableInTouchMode(true); assertTrue(action.requestFocus());
        shadowOf(Looper.getMainLooper()).idleFor(java.time.Duration.ofSeconds(5));
        JSONObject check = take("list"); assertTrue(action.isFocused()); assertTrue(action.isEnabled());
        JSONObject later = roster(); later.getJSONArray("slots").getJSONObject(0).put("xp",50);
        reply(check,true,"bound","Updated XP",later); waitFor(() -> hasText("Updated XP")); assertTrue(action.isFocused()); assertSame(action,named("Summon Mira WHM"));
        shadowOf(Looper.getMainLooper()).idleFor(java.time.Duration.ofSeconds(5));
        check = take("list"); action.performClick(); action.performClick();
        JSONObject response = new JSONObject().put("session",check.getString("session")).put("id",check.getString("id"))
            .put("context","bound").put("ok",true).put("message","").put("roster",later);
        ClientRuntime.write(new File(directory,"response.json"),response.toString());
        JSONObject call = take("call"); assertEquals(1,call.getJSONObject("args").getInt("slot"));
        reply(call,true,"bound","Mira joined.",later); assertFalse(new File(directory,"request.json").exists());
    }
    @Test public void createUsesOnlyUnlockedJobsAndValidatesNameBeforeSending() throws Exception {
        open(); reply(take("list"), true, "bound", "", roster());
        dialog.getButton(DialogInterface.BUTTON_POSITIVE).performClick(); AlertDialog form = ShadowAlertDialog.getLatestAlertDialog();
        List<Spinner> choices = items(form, Spinner.class); assertEquals(2,choices.size());
        assertEquals(2,choices.get(0).getCount()); assertEquals("WHM",choices.get(0).getItemAtPosition(1));
        EditText name = items(form,EditText.class).get(0); name.setText("A1"); form.getButton(DialogInterface.BUTTON_POSITIVE).performClick();
        assertNotNull(name.getError()); assertFalse(new File(directory,"request.json").exists());
        name.setText("Mira"); choices.get(0).setSelection(1); choices.get(1).setSelection(2); form.getButton(DialogInterface.BUTTON_POSITIVE).performClick();
        JSONObject command = take("new"); JSONObject args = command.getJSONObject("args");
        assertEquals("bound",command.getString("context")); assertEquals("91-3",args.getString("revision"));
        assertEquals("Mira",args.getString("name")); assertEquals("WHM",args.getString("job")); assertEquals(3,args.getInt("level"));
        reply(command,false,"bound","That name is already on your roster.",roster()); assertTrue(hasText("already on your roster"));
    }
    @Test public void sessionsNeverRebindChangedIdentityOrLeakPasswords() throws Exception {
        LoginRequest login = new LoginRequest("127.0.0.1","sample","private-password");
        assertEquals("sample",login.localAccount()); login.close(); assertNull(login.localAccount());
        LoginRequest remote = new LoginRequest("outside.example","sample","private-password");assertNull(remote.localAccount()); remote.close();
        File session = new File(directory,"session.json"); JSONObject current = new JSONObject(ClientRuntime.read(session,2048));
        assertEquals(2,current.length()); assertEquals("account",current.getString("account")); assertTrue(current.getString("session").matches("[a-f0-9]{32}"));
        ClientRuntime.write(session,new JSONObject().put("session","replacement").put("account","other").toString());
        try { client.request("list","",new JSONObject()); fail("Changed launch must require sign-in"); }
        catch (java.io.IOException expected) { assertTrue(expected.getMessage().contains("Sign in")); }
        assertFalse(new File(directory,"request.json").exists()); client.close();
        assertEquals("replacement",new JSONObject(ClientRuntime.read(session,2048)).getString("session"));
    }

    private static void pick(AlertDialog menu, String label) {
        for (int i = 0; i < menu.getListView().getAdapter().getCount(); i++) {
            if (menu.getListView().getAdapter().getItem(i).toString().startsWith(label)) {
                shadowOf(menu).clickOnItem(i);
                shadowOf(Looper.getMainLooper()).idle();
                return;
            }
        }
        fail("Missing menu entry " + label);
    }

    @Test public void partiesAreCheckedBeforeTheyAreCalledFromTheGameMenu() throws Exception {
        ClientRuntime.write(new File(directory, "capability.json"), "{\"protocol\":1,\"companion\":1,\"pid\":123,\"features\":{\"presets\":1}}");
        JSONObject roster = roster().put("presets", new JSONArray().put(new JSONObject().put("preset", 2).put("name", "Duo").put("members",
            new JSONArray().put(new JSONObject().put("slot", 1).put("name", "Mira").put("job", "WHM")).put(new JSONObject().put("slot", 2).put("name", "Leo").put("job", "WHM")))));
        open();
        reply(take("list"), true, "zone", "", roster);
        assertTrue(hasText("Parties · 1 saved"));
        named("Parties").performClick();
        shadowOf(Looper.getMainLooper()).idle();
        pick(ShadowAlertDialog.getLatestAlertDialog(), "2 · Duo");
        pick(ShadowAlertDialog.getLatestAlertDialog(), "Summon party");
        JSONObject check = take("preset_check");
        assertEquals(2, check.getJSONObject("args").getInt("preset"));
        JSONObject answer = new JSONObject().put("session", check.getString("session")).put("id", check.getString("id")).put("context", "zone").put("ok", true).put("message", "")
            .put("roster", roster).put("data", new JSONObject().put("name", "Duo").put("blocked", "").put("members", new JSONArray().put(1).put(2))
                .put("missing", new JSONArray().put("Leo: away on a venture")).put("leaving", new JSONArray().put("Iris")));
        AlertDialog before = ShadowAlertDialog.getLatestAlertDialog();
        ClientRuntime.write(new File(directory, "response.json"), answer.toString());
        waitFor(() -> ShadowAlertDialog.getLatestAlertDialog() != before);
        AlertDialog question = ShadowAlertDialog.getLatestAlertDialog();
        assertTrue(shadowOf(question).getMessage().toString().contains("Leo: away on a venture"));
        assertTrue(shadowOf(question).getMessage().toString().contains("Leaving first: Iris"));
        assertFalse("nothing happens before the answer", new File(directory, "request.json").isFile());
        question.getButton(DialogInterface.BUTTON_POSITIVE).performClick();
        JSONObject call = take("preset_call").getJSONObject("args");
        assertTrue(call.getBoolean("partial"));
        assertEquals(roster.getString("revision"), call.getString("revision"));
    }
}
