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

/** Parties, behaviour, rules, orders, outfits, guilds and storage on the touch-only lower screen. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk=33, manifest=Config.NONE, qualifiers="w480dp-h360dp-land-mdpi")
@LooperMode(LooperMode.Mode.PAUSED)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class CompanionPlansTest implements CompanionPanel.Host, CompanionPanel.Keys {
    private ActivityController<Activity> activity;
    private CompanionPanel panel;
    private CompanionPanel.Reply pending;
    private String operation, context;
    private JSONObject args;
    private boolean advertised = true;
    private int reopened;

    @Override public boolean connected() { return true; }
    @Override public boolean extended() { return true; }
    @Override public boolean supports(String feature) { return advertised; }
    @Override public void reopen() { reopened++; }
    @Override public boolean command(String command) { return false; }
    @Override public boolean shortcut(char letter) { return true; }
    @Override public boolean key(int keysym) { return true; }
    @Override public void request(String action, String token, JSONObject values, CompanionPanel.Reply reply) {
        assertNull("one request at a time", pending);
        operation = action; context = token; args = values; pending = reply;
    }

    @Before public void setUp() { activity = Robolectric.buildActivity(Activity.class).setup(); }
    @After public void tearDown() {
        if (panel != null) panel.stop();
        activity.pause().stop().destroy();
    }

    private void show(CompanionPanel next) {
        panel = next;
        activity.get().setContentView((View) next);
        ((View) next).setBackgroundColor(CompanionStyle.BG);
        next.start();
    }

    private static JSONObject json(String text) throws Exception { return new JSONObject(text.replace('\'', '"')); }

    private static JSONObject roster(String revision, String state, String presets) throws Exception {
        return json("{'character':{'id':99,'name':'Traveler'},'revision':'" + revision + "','jobs':['WAR','WHM','BLM'],'maxStartLevel':4,'extended':true,"
            + "'tasks':[],'presets':" + presets + ",'slots':[" + mate(1, "Mira", "WHM", state) + "," + mate(2, "Pax", "BLM", state) + "]}");
    }
    private static String mate(int slot, String name, String job, String state) {
        return "{'slot':" + slot + ",'name':'" + name + "','mainJob':'" + job + "','subJob':'','level':40,'state':'" + state + "','role':'auto','levels':'','gear':'','xp':1,'needed':9,'fallen':0}";
    }
    private static final String PARTY = "[{'preset':1,'name':'Magic','current':true,'members':["
        + "{'slot':2,'name':'Pax','job':'BLM','sub':'','role':'auto','gear':true,'rules':true},{'slot':1,'name':'Mira','job':'WHM','sub':'','role':'healer','gear':true,'rules':false}]}]";

    private void answer(JSONObject roster, boolean ok, String message, JSONObject data) throws Exception {
        CompanionPanel.Reply callback = pending;
        assertNotNull("no request is waiting", callback);
        pending = null;
        JSONObject reply = new JSONObject().put("ok", ok).put("context", "game").put("message", message).put("roster", roster);
        if (data != null) reply.put("data", data);
        callback.accept(reply, null);
    }

    private static TextView find(View root, String label) {
        if (root instanceof TextView && (label.contentEquals(((TextView) root).getText()) || label.equals(root.getContentDescription()))) return (TextView) root;
        if (root instanceof ViewGroup) for (int i = 0; i < ((ViewGroup) root).getChildCount(); i++) {
            TextView child = find(((ViewGroup) root).getChildAt(i), label);
            if (child != null) return child;
        }
        return null;
    }
    private static TextView containing(View root, String part) {
        if (root instanceof TextView && ((TextView) root).getText().toString().contains(part)) return (TextView) root;
        if (root instanceof ViewGroup) for (int i = 0; i < ((ViewGroup) root).getChildCount(); i++) {
            TextView child = containing(((ViewGroup) root).getChildAt(i), part);
            if (child != null) return child;
        }
        return null;
    }
    private TextView find(String label) { return find((View) panel, label); }
    private boolean shows(String part) { return containing((View) panel, part) != null; }
    private void tap(String label) {
        TextView button = find(label);
        assertTrue("missing button: " + label, button instanceof Button);
        assertTrue(label + " is disabled", button.isEnabled());
        assertTrue(label, button.performClick());
    }
    private void tapContaining(String part) {
        TextView button = containing((View) panel, part);
        assertTrue("missing button with: " + part, button instanceof Button);
        assertTrue(part, button.performClick());
    }

    private void capture(String name) throws Exception {
        View view = (View) panel;
        view.measure(View.MeasureSpec.makeMeasureSpec(480, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(320, View.MeasureSpec.EXACTLY));
        view.layout(0, 0, 480, 320);
        Bitmap bitmap = Bitmap.createBitmap(480, 320, Bitmap.Config.ARGB_8888);
        view.draw(new Canvas(bitmap));
        File out = new File("out/ui-previews", name + ".png");
        out.getParentFile().mkdirs();
        try (FileOutputStream sink = new FileOutputStream(out)) { assertTrue(bitmap.compress(Bitmap.CompressFormat.PNG, 100, sink)); }
        bitmap.recycle();
    }

    @Test public void aPartyIsPreviewedBeforeAnyoneLeavesAndSavedOnlyAfterAnOverwriteQuestion() throws Exception {
        show(new CompanionSquad(activity.get(), this));
        answer(roster("one", "ready", PARTY), true, "", null);
        tap("Parties");
        capture("companion-parties");
        assertNotNull(find("Manage party Magic"));
        assertNull("nothing is called, so nothing can be saved", find("Save party"));
        tap("Summon party Magic");
        assertEquals("preset_check", operation);
        assertEquals(1, args.getInt("preset"));
        assertFalse("a preview changes nothing and needs no revision", args.has("revision"));
        answer(roster("one", "ready", PARTY), true, "", json("{'name':'Magic','blocked':'','missing':['Mira: away on a venture'],'leaving':['Kay'],'members':[{},{}]}"));
        assertTrue(shows("Mira: away on a venture"));
        assertTrue(shows("Leaving first  ·  Kay"));
        tap("Cancel");
        assertNull(pending);
        tap("Summon party Magic");
        answer(roster("one", "ready", PARTY), true, "", json("{'name':'Magic','blocked':'','missing':['Mira: away on a venture'],'leaving':[],'members':[{},{}]}"));
        tap("Summon the others");
        assertEquals("preset_call", operation);
        assertTrue(args.getBoolean("partial"));
        assertEquals("one", args.getString("revision"));
        answer(roster("two", "active", PARTY), true, "Calling Magic.", null);
        assertNotNull(find("Calling Magic."));

        tap("Save party");
        tap("1  ·  Magic");
        assertNull("replacing asks first", pending);
        tap("Replace party");
        assertEquals("preset_save", operation);
        assertTrue(args.getBoolean("confirm"));
        assertEquals("Magic", args.getString("name"));
        answer(roster("two", "active", PARTY), true, "Saved Magic with 2 mates.", null);
        tap("Manage party Magic");
        tap("Move Mira up");
        assertEquals("preset_order", operation);
        assertEquals(2, args.getInt("index"));
        assertEquals("up", args.getString("edit"));
        answer(roster("two", "active", PARTY), true, "Saved.", null);
        tap("Rules for Mira off");
        assertEquals("rules", args.getString("edit"));
        answer(roster("two", "active", PARTY), true, "Saved.", null);
        tap("Rename");
        tap("Backspace"); tap("Backspace"); tap("Backspace"); tap("Backspace"); tap("Backspace");
        tap("D"); tap("U"); tap("O");
        tap("Save party name");
        assertEquals("Duo", args.getString("name"));
        answer(roster("two", "active", PARTY), true, "Renamed to Duo.", null);
        tap("Delete…");
        assertNull(pending);
        tap("Delete party");
        assertEquals("preset_delete", operation);
    }

    private static final String WORDS = "{'page':'vocabulary','targets':[{'id':'party','title':'Party member'},{'id':'enemy','title':'Enemy'},{'id':'self','title':'This mate'}],"
        + "'conditions':[{'id':'always','title':'Always'},{'id':'hp_below','title':'HP below','kind':'percent'},{'id':'casting','title':'Is casting','side':'enemy'}],"
        + "'deeds':[{'id':'cure','title':'Best Cure','side':'ally'},{'id':'nuke','title':'Best elemental spell','side':'enemy'},{'id':'spell','title':'Spell','kind':'spells'},{'id':'rest','title':'Rest','side':'self'}],"
        + "'statuses':[],'elements':[],'percents':[35,60],'tps':[1000],'skills':[],'abilities':[],'spells':[{'id':144,'title':'fire','mp':7}]}";
    private static String rules(String list) {
        return "{'page':'rules','slot':1,'name':'Mira','job':'WHM','limit':16,'starters':[{'id':'healer','title':'Healer'}],'used':'','rejected':'Rule 1: Best Cure needs more MP.','note':'','rules':" + list + "}";
    }
    private static final String CURE = "{'enabled':true,'target':'party','cond1':'hp_below','arg1':60,'cond2':'','arg2':0,'action':'cure','choice':0,'cooldown':0,'gear':''}";

    @Test public void rulesAreBuiltOnlyFromServerWordsAndAnImpossibleActionLeavesWithItsTarget() throws Exception {
        show(new CompanionSquad(activity.get(), this));
        answer(roster("one", "ready", "[]"), true, "", null);
        tap("Manage Mira");
        capture("companion-mate-plans");
        tap("Rules");
        assertEquals("tactics", operation);
        assertEquals("rules", args.getString("page"));
        answer(roster("one", "ready", "[]"), true, "", json(rules("[" + CURE + "]")));
        assertEquals("the editor lists are read once", "vocabulary", args.getString("page"));
        answer(roster("one", "ready", "[]"), true, "", json(WORDS));
        assertTrue(shows("Party member  ·  HP below 60%  →  Best Cure"));
        assertTrue(shows("needs more MP"));
        capture("companion-rules");
        tap("Add rule");
        tapContaining("Who  ·  ");
        tap("Enemy");
        assertTrue("a Cure cannot stay aimed at an enemy", shows("Do  ·  Best elemental spell"));
        tapContaining("When  ·  ");
        tap("HP below");
        tap("35%");
        tapContaining("Do  ·  ");
        assertNull(find("Best Cure"));
        tap("Spell");
        tap("Fire");
        assertTrue(shows("Do  ·  Spell  ·  Fire"));
        capture("companion-rule-editor");
        tap("Save rule");
        assertEquals("rule_edit", operation);
        assertEquals("add", args.getString("edit"));
        JSONObject rule = args.getJSONObject("rule");
        assertEquals("enemy", rule.getString("target"));
        assertEquals(35, rule.getInt("arg1"));
        assertEquals(144, rule.getInt("choice"));
        assertEquals("only the ten known fields travel", 10, rule.length());
        answer(roster("one", "ready", "[]"), false, "This rule needs a choice.", null);
        assertNotNull("a refused rule stays open for correction", find("Save rule"));
        assertNotNull(find("This rule needs a choice."));
        tap("Save rule");
        answer(roster("one", "ready", "[]"), true, "Saved.", json(rules("[" + CURE + "," + rule + "]")));
        assertTrue(shows("2  Enemy"));
        tap("Rule 2, Enemy  ·  HP below 35%  →  Spell (Fire)");
        tap("Move up");
        assertEquals("up", args.getString("edit"));
        assertEquals(2, args.getInt("index"));
        answer(roster("one", "ready", "[]"), true, "Saved.", json(rules("[]")));
        tap("Ready-made profile");
        tap("Healer");
        assertEquals("starter", args.getString("edit"));
        assertEquals("healer", args.getString("name"));
    }

    @Test public void ordersShowWhatIsMissingAndBehaviourReturnsToTheSavedValueWhenRefused() throws Exception {
        show(new CompanionSquad(activity.get(), this));
        answer(roster("one", "active", "[]"), true, "", null);
        tap("Manage Pax");
        tap("Orders");
        JSONObject page = json("{'page':'orders','name':'Pax','job':'BLM','tp':1200,'mp':30,'result':'','skills':[{'id':34,'title':'Burning blade','wait':''}],"
            + "'abilities':[{'id':50,'title':'provoke','wait':'12 s'}],'spells':[{'id':144,'title':'fire','mp':7,'group':'nuke','wait':'mp'}]}");
        answer(roster("one", "active", "[]"), true, "", page);
        assertTrue(shows("TP 1200   ·   MP 30"));
        assertTrue(shows("needs MP"));
        assertTrue(shows("12 s"));
        tap("Order Burning blade");
        assertEquals("order", operation);
        assertEquals("ws", args.getString("kind"));
        assertEquals(34, args.getInt("id"));
        answer(roster("one", "active", "[]"), true, "Pax will use Burning blade next.", null);
        answer(roster("one", "active", "[]"), true, "", page);
        assertNotNull(find("Pax will use Burning blade next."));
        tap("Back");
        tap("Behaviour");
        JSONObject behaviour = json("{'page':'behaviour','name':'Pax','settings':[{'id':'join','title':'Join fights','value':0,'choices':[{'id':0,'title':'Fight beside me'},{'id':1,'title':'Support only'}]}]}");
        answer(roster("one", "active", "[]"), true, "", behaviour);
        tap("Join fights  ·  Fight beside me");
        tap("Support only");
        assertEquals("behave", operation);
        assertEquals(1, args.getInt("value"));
        answer(roster("one", "active", "[]"), false, "The setting could not be saved.", null);
        assertNotNull(find("Join fights  ·  Fight beside me"));
        tap("Join fights  ·  Fight beside me");
        tap("Support only");
        answer(roster("one", "active", "[]"), true, "Saved.", null);
        assertNotNull(find("Join fights  ·  Support only"));
    }

    @Test public void outfitsExplainEverySuggestionAndKeepWeaponsInTheCombatSet() throws Exception {
        show(new CompanionSquad(activity.get(), this));
        answer(roster("one", "ready", "[]"), true, "", null);
        tap("Manage Mira");
        tap("Outfits");
        JSONObject page = json("{'slot':1,'name':'Mira','job':'WHM','level':40,'set':'combat','title':'Combat','style':'healing','sets':[{'id':'combat','title':'Combat','count':1},{'id':'idle','title':'Idle','count':0}],"
            + "'pieces':[{'equip':4,'title':'Head','item':0,'name':'','problem':'','best':12495,'bestName':'silver hairpin','reasons':['MP +15']},{'equip':5,'title':'Body','item':12600,'name':'robe','problem':''}]}");
        answer(roster("one", "ready", "[]"), true, "", page);
        assertTrue(shows("Suggested: Silver hairpin  ·  MP +15"));
        capture("companion-outfit");
        tapContaining("Head  ·  Template");
        assertEquals(4, args.getInt("equip"));
        answer(roster("one", "ready", "[]"), true, "", json("{'piece':'Head','title':'Combat','equip':4,'item':0,'level':40,'candidates':[{'item':12495,'name':'silver hairpin','level':20,'score':1.8,'reasons':['MP +15'],'problem':''},"
            + "{'item':1,'name':'odd hat','level':1,'score':1,'reasons':[],'problem':'You own only one of these.'}]}"));
        assertFalse(containing((View) panel, "You own only one of these.").isEnabled());
        tapContaining("Silver hairpin");
        assertEquals("outfit_edit", operation);
        assertEquals("piece", args.getString("edit"));
        assertEquals(12495, args.getInt("item"));
        answer(roster("one", "ready", "[]"), true, "Saved the combat outfit.", page);
        assertNotNull(find("Saved the combat outfit."));
    }

    private JSONObject storage(String extra) throws Exception {
        return json("{'ok':true,'context':'zone','message':'','storage':{'character':'Traveler','gil':3456,'containers':["
            + "{'id':0,'name':'Inventory','capacity':30,'used':2,'open':true,'reason':'','gearOnly':false},{'id':7,'name':'Mog Case','capacity':30,'used':30,'open':true,'reason':'','gearOnly':false},"
            + "{'id':1,'name':'Mog Safe','capacity':80,'used':3,'open':false,'reason':'Open it at home or beside a Nomad Moogle','gearOnly':false},"
            + "{'id':8,'name':'Wardrobe','capacity':80,'used':0,'open':true,'reason':'','gearOnly':true}]" + extra + "}}");
    }
    private static final String BAG = "{'id':0,'name':'Inventory','capacity':30,'used':2,'open':true,'reason':'','gearOnly':false,'items':["
        + "{'slot':3,'id':4096,'name':'fire crystal','quantity':12,'stack':12,'equipped':false,'held':'','note':'','gear':false,'stamp':'88-12'},"
        + "{'slot':5,'id':12448,'name':'bronze cap','quantity':1,'stack':1,'equipped':true,'held':'Equipped','note':'Signed Mira','gear':true,'stamp':'90-1'}]}";

    private void deliver(JSONObject reply, String error) {
        CompanionPanel.Reply callback = pending;
        pending = null;
        callback.accept(reply, error);
    }

    @Test public void itemsMoveOnceWithTheirExactStackAndAnUnansweredMoveIsCheckedFirst() throws Exception {
        show(new CompanionStorage(activity.get(), this, this));
        assertEquals("storage", operation);
        assertEquals(0, args.getInt("from"));
        deliver(storage(",'container':" + BAG), null);
        assertTrue(shows("Traveler  ·  3,456 gil"));
        capture("companion-storage");
        tap("Slot 5, Bronze cap, quantity 1, Equipped, Signed Mira");
        assertTrue("a worn item offers no destination", shows("Equipped. Free it in the game before moving it."));
        assertNull(find("Move to Mog Case, 0 free slots"));
        tap("Back");
        tap("Slot 3, Fire crystal, quantity 12");
        assertNull("a wardrobe holds equipment only", find("Move to Wardrobe, 80 free slots"));
        assertTrue(shows("Closed here: Mog Safe"));
        tap("Move to Mog Case, 0 free slots");
        tap("Half");
        tap("Remove 1");
        assertNotNull(find("5 of 12"));
        capture("companion-storage-amount");
        tap("Move 5");
        assertEquals("storage_move", operation);
        assertEquals("zone", context);
        assertEquals("88-12", args.getString("stamp"));
        assertEquals(5, args.getInt("quantity"));
        assertEquals(7, args.getInt("to"));
        assertNotNull("the old list stays inert while the game answers", find("Moving in the game…"));
        tap("Move 5");
        deliver(json("{'ok':false,'context':'zone','message':'Mog Case is full.','moved':0,'changed':[" + BAG + ",{'id':7,'name':'Mog Case','capacity':30,'used':30,'open':true,'items':[]}]}"), null);
        assertNotNull(find("Mog Case is full."));
        assertNotNull(find("Slot 3, Fire crystal, quantity 12"));

        tap("Slot 3, Fire crystal, quantity 12");
        tap("Move to Mog Case, 0 free slots");
        tap("Move 12");
        deliver(null, "The game did not confirm the move. Check both containers before you try again.");
        assertEquals("the real containers are read before another action", "storage", operation);
        deliver(storage(",'container':{'id':0,'name':'Inventory','capacity':30,'used':0,'open':true,'items':[]}"), null);
        assertTrue(shows("did not confirm the move"));
        assertTrue(shows("This container is empty."));

        tap("Search items");
        tap("F"); tap("I"); tap("R");
        tap("Start search");
        assertEquals("Fir", args.getString("name"));
        deliver(storage(",'results':[{'slot':9,'id':4096,'container':7,'place':'Mog Case','name':'fire crystal','quantity':12,'stack':12,'equipped':false,'held':'','note':'','gear':false,'stamp':'88-12'}]"), null);
        assertTrue(shows("Mog Case"));
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(30));
        assertNull("an open list never polls the map", pending);
    }

    @Test public void guildsSeparateContractsAndClocksAndOldWorldsAreToldHowToUpgrade() throws Exception {
        show(new CompanionGuilds(activity.get(), this));
        assertEquals("guilds", operation);
        JSONObject data = json("{'character':'Traveler','pointsReset':7200,'delivery':600,'hour':9,'minute':5,'day':'Firesday','ventures':[{'slot':1,'name':'Mira','task':'forage','seconds':0}],'guilds':["
            + "{'id':8,'name':'Cooking','contract':'primary','rank':4,'rankName':'Apprentice','skill':41.2,'points':12000,'item':4356,'itemName':'white bread','held':3,'remaining':2560,'waiting':false,"
            + "'shop':{'name':'Kopopo','place':'Windurst Waters','opens':5,'closes':20,'open':true,'changes':900}},"
            + "{'id':0,'name':'Fishing','contract':'none','rank':1,'rankName':'Recruit','skill':9,'points':0,'canSign':false}]}");
        deliver(new JSONObject().put("ok", true).put("context", "zone").put("message", "").put("data", data), null);
        assertTrue(shows("Guild Points reset in 2 h   ·   New shop stock in 10 min   ·   Firesday 9:05"));
        assertTrue(shows("Mira is back"));
        assertTrue(shows("No contract"));
        capture("companion-guilds");
        tapContaining("Cooking  ·  ");
        assertTrue(shows("you hold 3"));
        assertTrue(shows("closes in 15 min"));
        tapContaining("Fishing  ·  ");
        assertTrue(shows("Contracts open at Novice."));
        panel.stop();
        advertised = false;
        show(new CompanionGuilds(activity.get(), this));
        assertNull("an older world is never asked for something unknown", pending);
        assertTrue(shows("Build and deploy it again, keeping your current player data"));
    }

    @Test public void theInventoryTabSwitchesToStorageOnceTheMapOffersIt() {
        show(new CompanionInventory(activity.get(), this, this));
        assertEquals(1, reopened);
        assertNull(pending);
    }
}
