package io.github.russianranger.lsb;

import android.app.Activity;
import android.content.Context;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.TextView;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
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
import static org.robolectric.Shadows.shadowOf;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33, manifest=Config.NONE, qualifiers="w480dp-h360dp-land-mdpi")
@LooperMode(LooperMode.Mode.PAUSED)
public class CompanionViewTest {
    private ActivityController<Activity> lifecycle;
    private Activity context;
    private final Host host = new Host();

    private static final class Host implements CompanionPanel.Host, CompanionPanel.Keys {
        boolean current = true;
        final List<String> actions = new ArrayList<>();
        CompanionPanel.Reply response;
        int reads;
        @Override public boolean connected() { return true; }
        @Override public boolean extended() { return current; }
        @Override public void request(String action, String token, JSONObject args, CompanionPanel.Reply done) {
            assertEquals("inventory", action);
            assertEquals("", token);
            assertEquals(0, args.length());
            reads++;
            response = done;
        }
        @Override public boolean command(String command) { return actions.add(command); }
        @Override public boolean key(int sym) { return actions.add("key:" + sym); }
        @Override public boolean shortcut(char ch) { return actions.add("ctrl:" + ch); }
    }

    @Before public void setup() {
        lifecycle = Robolectric.buildActivity(Activity.class).setup();
        context = lifecycle.get();
    }
    @After public void cleanup() { lifecycle.pause().stop().destroy(); }

    private static void layout(View view) {
        view.measure(View.MeasureSpec.makeMeasureSpec(480, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(360, View.MeasureSpec.EXACTLY));
        view.layout(0, 0, 480, 360);
    }
    private static TextView find(View v, String prefix) {
        if (v instanceof TextView && ((TextView)v).getText().toString().startsWith(prefix)) return (TextView)v;
        if (v instanceof ViewGroup) {
            ViewGroup group = (ViewGroup)v;
            for (int i = 0; i < group.getChildCount(); i++) {
                TextView found = find(group.getChildAt(i), prefix);
                if (found != null) return found;
            }
        }
        return null;
    }
    private static void tap(View root, String title) {
        TextView v = find(root, title);
        assertTrue(title, v instanceof Button);
        assertTrue(title, v.performClick());
    }

    private static JSONObject bag() throws Exception {
        JSONArray entries = new JSONArray();
        for (int slot = 1; slot <= 3; slot++) {
            entries.put(new JSONObject().put("slot", slot).put("id", slot + 100).put("quantity", slot == 2 ? 6 : 1)
                .put("equipped", slot == 1).put("name", new String[]{"", "bronze_sword", "potion", "earth_crystal"}[slot]));
        }
        JSONObject inventory = new JSONObject().put("character", "Traveler").put("gil", 8901).put("capacity", 30).put("items", entries);
        return new JSONObject().put("ok", true).put("inventory", inventory);
    }

    @Test public void liveBagFiltersAndClearsOnZoneOutOrMalformedData() throws Exception {
        CompanionInventory bag = new CompanionInventory(context, host, host);
        context.setContentView(bag);
        layout(bag);
        bag.start();
        host.response.accept(bag(), null);
        layout(bag);
        assertNotNull(find(bag, "Traveler   ·   Bag 3 / 30   ·   8,901 gil"));
        assertNotNull(find(bag, " ×6"));
        assertTrue(find(bag, "Earth crystal").getHeight() > 0);
        tap(bag, "Equipped");
        assertNotNull(find(bag, "Bronze sword"));
        assertNull(find(bag, "Potion"));
        tap(bag, "Stacks");
        assertNotNull(find(bag, "Potion"));
        assertNull(find(bag, "Bronze sword"));
        tap(bag, "FFXI items");
        assertEquals("ctrl:i", host.actions.get(0));
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(6));
        assertEquals(2, host.reads);
        host.response.accept(new JSONObject().put("ok", false).put("message", "Enter a zone"), null);
        assertNotNull(find(bag, "Enter a zone"));
        assertNull(find(bag, "Potion"));
        tap(bag, "Refresh");
        JSONObject malformed = bag();
        malformed.getJSONObject("inventory").getJSONArray("items").getJSONObject(1).put("slot", 1);
        host.response.accept(malformed, null);
        assertNotNull(find(bag, "Incomplete bag data"));
        assertNull(find(bag, "Traveler"));
        tap(bag, "Refresh");
        bag.stop();
        host.response.accept(bag(), null);
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(8));
        assertNull(find(bag, "Traveler"));
        assertEquals(4, host.reads);
    }

    @Test public void oldServerOffersClientItemsAndNoUnsupportedWireCalls() {
        host.current = false;
        CompanionInventory inventory = new CompanionInventory(context, host, host);
        context.setContentView(inventory);
        inventory.start();
        layout(inventory);
        assertNotNull(find(inventory, "For a live bag"));
        tap(inventory, "Open items in FFXI");
        assertEquals("ctrl:i", host.actions.get(0));
        assertEquals(0, host.reads);
        inventory.stop();
    }

    @Test public void actionsUseGameShortcutsAndStopWhenHidden() {
        CompanionActions actions = new CompanionActions(context, host, host);
        context.setContentView(actions);
        layout(actions);
        actions.start();
        tap(actions, "Magic");
        tap(actions, "Nearest NPC");
        tap(actions, "Nearest player");
        tap(actions, "Sit");
        tap(actions, "Fish");
        tap(actions, "Party 6");
        actions.stop();
        tap(actions, "Check");
        assertEquals(java.util.Arrays.asList("ctrl:m", "key:" + 0xffc5, "key:" + 0xffc6, "/sit", "/fish", "key:" + 0xffc3), host.actions);
    }

    @Test public void reopeningRemembersTabWithoutReusingACharacterSnapshot() {
        RuntimeActivity game = Robolectric.buildActivity(RuntimeActivity.class).get();
        context.getSharedPreferences("companion", Context.MODE_PRIVATE).edit().clear().commit();
        CompanionView first = new CompanionView(context, game);
        context.setContentView(first);
        layout(first);
        for (String name : new String[]{"Squadmates", "Map", "Inventory", "Guilds", "Actions"}) {
            tap(first, name);
            layout(first);
            assertTrue(name, find(first, name).isSelected());
            assertTrue(name, find(first, name).getHeight() >= 48);
        }
        CompanionView next = new CompanionView(context, game);
        context.setContentView(next);
        layout(next);
        assertTrue(find(next, "Actions").isSelected());
        assertNotNull(find(next, "Finish chat"));
        assertNull(find(next, "Enter a zone"));
    }
}
