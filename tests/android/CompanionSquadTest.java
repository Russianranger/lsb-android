package io.github.russianranger.lsb;

import android.app.Activity;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.TextView;
import java.io.File;
import java.io.FileOutputStream;
import java.time.Duration;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.Shadows;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.annotation.LooperMode;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33, manifest=Config.NONE, qualifiers="w480dp-h360dp-land-mdpi")
@LooperMode(LooperMode.Mode.PAUSED)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class CompanionSquadTest implements CompanionPanel.Host {
    private ActivityController<Activity> activity;
    private CompanionSquad panel;
    private CompanionPanel.Reply pending;
    private String operation, context;
    private JSONObject args;
    private boolean extended = true;
    private int calls;

    @Override public boolean connected() { return true; }
    @Override public boolean extended() { return extended; }
    @Override public boolean command(String command) { throw new AssertionError("Squadmates must use the authenticated bridge"); }
    @Override public void request(String action, String token, JSONObject values, CompanionPanel.Reply reply) {
        assertNull(pending);
        operation = action; context = token; args = values; pending = reply;
        calls++;
    }

    @Before public void setUp(){
        activity = Robolectric.buildActivity(Activity.class).setup();
        panel = new CompanionSquad(activity.get(), this);
        activity.get().setContentView(panel);
        panel.setBackgroundColor(CompanionStyle.BG);
        panel.start();
        assertEquals("list", operation);
        assertEquals("", context);
    }

    @After public void tearDown(){
        panel.stop();
        activity.pause().stop().destroy();
    }

    private JSONObject mate(int number, String name, String state) throws Exception {
        return new JSONObject().put("slot", number).put("name", name).put("mainJob", "WHM").put("level", 12)
            .put("state", state).put("subJob", "RDM").put("role","healer").put("levels", "WHM 12, RDM 6")
            .put("gear", "head=Hat").put("xp", 110).put("needed", 500);
    }

    private JSONObject roster(String revision, JSONObject... mates) throws Exception {
        JSONArray slots = new JSONArray();
        for (JSONObject mate : mates) slots.put(mate);
        return new JSONObject().put("character", new JSONObject().put("id", 99).put("name","Traveler"))
            .put("revision", revision).put("jobs", new JSONArray().put("WAR").put("WHM").put("RDM"))
            .put("slots", slots).put("maxStartLevel", 4).put("extended", extended)
            .put("tasks", new JSONArray().put(new JSONObject().put("task","mine").put("seconds",3600).put("rewards","100 gil")));
    }

    private void reply(JSONObject roster) throws Exception {
        CompanionPanel.Reply callback = pending;
        pending = null;
        callback.accept(new JSONObject().put("ok", true).put("context","game").put("message","").put("roster",roster), null);
    }

    private TextView find(View root, String label) {
        if (root instanceof TextView && (label.contentEquals(((TextView)root).getText()) || label.equals(root.getContentDescription()))) return (TextView)root;
        if (root instanceof ViewGroup) {
            ViewGroup group = (ViewGroup)root;
            for (int i=0;i<group.getChildCount();i++) {
                TextView child = find(group.getChildAt(i),label);
                if (child!=null) return child;
            }
        }
        return null;
    }

    private TextView find(String label) { return find(panel,label); }

    private void tap(String label) {
        TextView button = find(label);
        assertTrue(label,button instanceof Button);
        assertTrue(label,button.performClick());
    }

    private void command(String action, int index, String revision) {
        assertEquals(action, operation);
        assertEquals("game", context);
        assertEquals(index, args.optInt("slot"));
        assertEquals(revision, args.optString("revision"));
    }

    private void capture(String name) throws Exception {
        int width=480, height=300;
        panel.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(height,View.MeasureSpec.EXACTLY));
        panel.layout(0,0,width,height);
        Bitmap bitmap=Bitmap.createBitmap(width,height,Bitmap.Config.ARGB_8888);
        panel.draw(new Canvas(bitmap));
        File out = new File("out/ui-previews",name+".png");
        out.getParentFile().mkdirs();
        try (FileOutputStream sink=new FileOutputStream(out)){assertTrue(bitmap.compress(Bitmap.CompressFormat.PNG,100,sink));}
        bitmap.recycle();
    }

    @Test public void createUsesInlineKeyboardAndServerChoicesThenAllSixSlotsRemainAddressable() throws Exception {
        reply(roster("empty"));
        tap("Create squadmate");
        tap("Save squadmate");
        assertNull(pending);
        tap("M"); tap("I"); tap("R"); tap("X"); tap("Backspace"); tap("A");
        tap("Job · WAR"); tap("WHM");
        tap("Lv. 1"); assertNull(find("5")); tap("4");
        assertNotNull(find("Mira"));
        capture("companion-create-squadmate");
        tap("Save squadmate");
        command("new",0,"empty");
        assertEquals("Mira",args.getString("name"));
        assertEquals("WHM",args.getString("job"));
        assertEquals(4,args.getInt("level"));
        JSONObject six = roster("saved", mate(1,"Mira","ready"),mate(2,"Pax","active"),mate(3,"Kay","away"),
            mate(4,"Kit","leaving"),mate(5,"Lux","pending"),mate(6,"Ari","ready"));
        reply(six);
        capture("companion-six-squadmates");
        assertNull(find("Create squadmate"));
        assertNull(find("Dismiss Kay WHM"));
        assertNull(find("Summon Kit WHM"));
        tap("Summon Ari WHM"); command("call",6,"saved");
        reply(six); tap("Dismiss Lux WHM"); command("dismiss",5,"saved");
        reply(six); tap("Dismiss all"); assertNull(pending);
        tap("Dismiss all"); command("dismiss_all",0,"saved");
    }

    @Test public void profileEquipmentAndPermanentReleaseUseTheChosenMateAndConfirmation() throws Exception {
        JSONObject first = roster("first",mate(4,"Mira","ready"));
        reply(first);
        tap("Manage Mira");
        capture("companion-manage-squadmate");
        assertNotNull(find("Trained jobs  ·  WHM 12, RDM 6"));
        assertNotNull(find("Equipment  ·  head=Hat"));
        tap("Main job · WHM"); tap("WAR"); command("job",4,"first"); assertEquals("WAR",args.getString("job"));
        reply(first);
        tap("Subjob · RDM"); assertNull(find("WHM")); tap("none"); command("sub",4,"first"); assertEquals("none",args.getString("job"));
        reply(first);
        tap("Role · healer"); tap("support"); command("role",4,"first"); assertEquals("support",args.getString("role"));
        reply(first);
        tap("Copy my gear"); assertNull(pending); tap("Copy my gear"); command("equip",4,"first");
        reply(first);
        tap("Use template gear"); assertNull(pending); tap("Use template gear"); command("unequip",4,"first");
        reply(first);
        tap("Release Mira…"); assertNull(pending); tap("Cancel"); assertNull(pending);
        tap("Release Mira…"); tap("Release Mira"); command("release",4,"first"); assertEquals("Mira",args.getString("name"));
        reply(roster("gone")); assertNull(find("Manage Mira"));
    }

    @Test public void ventureUsesServerTasksAndOnlyCompletedAssignmentsCanBeClaimed() throws Exception {
        reply(roster("home", mate(2,"Mira","ready")));
        tap("Manage Mira"); tap("Start venture"); tap("mine  ·  1 h\n100 gil"); assertNull(pending);
        tap("Send Mira"); command("venture_start",2,"home"); assertEquals("mine",args.getString("task"));
        JSONObject task=new JSONObject().put("task","mine").put("seconds",120).put("rewards","100 gil");
        JSONObject away=mate(2,"Mira","away").put("venture",task);
        reply(roster("away",away));
        assertNull(find("Claim venture for Mira"));
        assertNull(find("Release Mira…"));
        assertNull(find("Main job · WHM"));
        tap("Refresh");
        task.put("seconds",0);
        reply(roster("ready",away));
        tap("Claim venture for Mira"); command("venture_claim",2,"ready");
    }

    @Test public void legacyRosterStillWorksAndDetachedRepliesCannotLeakIntoANewSession() throws Exception {
        extended = false;
        reply(roster("old",mate(4,"Mira","ready")));
        tap("Manage Mira");
        assertNull(find("Release Mira…"));
        assertNull(find("Copy my gear"));
        tap("Summon Mira WHM"); command("call",4,"old");
        CompanionPanel.Reply previous = pending;
        pending = null;
        panel.stop();
        assertNull(find("Summon Mira WHM"));
        panel.start();
        previous.accept(new JSONObject().put("ok",true).put("context","game").put("roster",roster("new",mate(4,"Mira","active"))),null);
        assertNull(find("Dismiss Mira WHM"));
        reply(roster("other"));
        assertNotNull(find("Create squadmate"));
    }

    @Test public void tapsDuringRefreshCannotSendOrdersToAChangedRoster() throws Exception {
        reply(roster("before",mate(1,"Mira","ready")));
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(5));
        assertEquals(2,calls);
        tap("Summon Mira WHM");
        reply(roster("after",mate(1,"Rose","ready")));
        assertNull(pending);
        assertNull(find("Manage Mira"));
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(5));
        tap("Summon Rose WHM"); tap("Summon Rose WHM");
        reply(roster("after",mate(1,"Rose","ready")));
        command("call",1,"after");
        assertEquals(4,calls);
        pending.accept(null,"World disconnected");
        assertNull(find("Manage Rose"));
        assertNotNull(find("World disconnected"));
    }
}
