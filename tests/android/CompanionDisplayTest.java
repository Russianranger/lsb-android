package io.github.russianranger.lsb;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Presentation;
import android.content.Context;
import android.hardware.display.DisplayManager;
import android.os.Looper;
import android.view.Display;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.ListView;
import android.widget.Switch;
import android.widget.TextView;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.ByteBuffer;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import org.json.JSONObject;
import org.junit.After;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.LooperMode;
import org.robolectric.shadows.ShadowAlertDialog;
import org.robolectric.shadows.ShadowDisplayManager;
import static org.junit.Assert.*;
import static org.robolectric.Shadows.shadowOf;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33,manifest=Config.NONE,qualifiers="w920dp-h520dp-land-mdpi")
@LooperMode(LooperMode.Mode.PAUSED)
public class CompanionDisplayTest {
    private static void idle() { shadowOf(Looper.getMainLooper()).idle(); }

    private static Field field(Class<?> type,String name) throws Exception {
        Field f = type.getDeclaredField(name);
        f.setAccessible(true);
        return f;
    }

    @After public void reset() {
        RuntimeEnvironment.getApplication().getSharedPreferences("companion",0).edit().clear().commit();
        ClientRuntime.resetAfterRestore();
    }

    private static int panel(Context ctx) {
        int id = ShadowDisplayManager.addDisplay("w640dp-h480dp-land-mdpi", Display.FLAG_PRESENTATION);
        Display display = ctx.getSystemService(DisplayManager.class).getDisplay(id);
        shadowOf(display).setState(Display.STATE_ON);
        shadowOf(display).setFlags(Display.FLAG_PRESENTATION);
        idle();
        return id;
    }

    @Test public void optInAndGameLifecycleControlOneNonFocusableTouchWindow() throws Exception {
        ActivityController<Activity> lifecycle = Robolectric.buildActivity(Activity.class).setup().visible();
        Activity host = lifecycle.get();
        List<View> created = new ArrayList<>();
        CompanionDisplay display = new CompanionDisplay(host, context -> {
            View view = new View(context);
            created.add(view);
            return view;
        });
        int id = panel(host);
        try {
            display.resume();
            display.setRunning(true);
            assertFalse(display.showing());
            display.setRunning(false);
            display.setEnabled(true);
            assertFalse(display.showing());
            display.setRunning(true);
            idle();
            assertTrue(display.status(),display.showing());
            Presentation window = (Presentation)display.windowToken();
            assertEquals(id,window.getDisplay().getDisplayId());
            int flags = window.getWindow().getAttributes().flags;
            assertTrue((flags & WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE) != 0);
            assertEquals(0,flags & (WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE | WindowManager.LayoutParams.FLAG_DIM_BEHIND));
            assertEquals(1,created.size());
            display.onDisplayChanged(id);
            idle();
            assertSame(window,display.windowToken());
            display.pause();
            assertFalse(display.showing());
            display.resume();
            assertNotSame(window,display.windowToken());
            ShadowDisplayManager.removeDisplay(id);
            idle();
            assertFalse(display.showing());
            id = panel(host);
            assertTrue(display.status(),display.showing());
            display.setRunning(false);
            assertFalse(display.showing());
            display.setRunning(true);
            assertTrue(display.showing());
            display.setEnabled(false);
            assertFalse(display.showing());
            display.close();
            display.setEnabled(true);
            assertFalse(display.showing());
        } finally {
            display.close();
            ShadowDisplayManager.removeDisplay(id);
            lifecycle.pause().stop().destroy();
        }
    }

    @Test public void normalScreenOrUnsupportedDisplayKeepsGameOnPrimary() {
        ActivityController<Activity> lifecycle = Robolectric.buildActivity(Activity.class).setup().visible();
        CompanionDisplay display = new CompanionDisplay(lifecycle.get(), ctx -> { throw new AssertionError("Unexpected companion"); });
        int id = ShadowDisplayManager.addDisplay("w480dp-h320dp-land-mdpi",0);
        try {
            display.setEnabled(true);
            display.setRunning(true);
            display.resume();
            idle();
            assertFalse(display.showing());
            ShadowDisplayManager.removeDisplay(id);
            idle();
            assertFalse(display.showing());
        } finally {
            display.close();
            lifecycle.pause().stop().destroy();
        }
    }

    @Test public void togglePersistsInSettingsAndOnlyActiveGameOffersItInMenu() throws Exception {
        Context context = RuntimeEnvironment.getApplication();
        assertFalse(CompanionDisplay.enabled(context));
        MainActivity launcher = Robolectric.buildActivity(MainActivity.class).get();
        LauncherSettings.State state = new LauncherSettings.State();
        state.open("display-performance","second-screen");
        LauncherSettings settings = new LauncherSettings(launcher,state);
        Switch option = settings.findViewWithTag("second-screen");
        assertFalse(option.isChecked());
        option.performClick();
        assertTrue(CompanionDisplay.enabled(context));
        assertTrue(SessionBackup.captureSettings(context).getJSONObject("companion").getJSONObject("enabled").getBoolean("value"));

        ClientRuntime rt = ClientRuntime.get(context);
        rt.starting = true;
        field(ClientRuntime.class,"sessionId").set(rt, "current");
        JSONObject receipt = new JSONObject().put("session_id","old").put("phase","game_window_observed").put("action","launch");
        rt.observeGameWindow(receipt);
        assertFalse(rt.gameWindowReady("current"));
        rt.observeGameWindow(receipt.put("session_id","current").put("action","update-client"));
        assertFalse(rt.gameWindowReady("current"));
        rt.observeGameWindow(receipt.put("action","launch").put("phase","starting_loader"));
        assertFalse(rt.gameWindowReady("current"));
        ActivityController<RuntimeActivity> controller = Robolectric.buildActivity(RuntimeActivity.class).setup().visible();
        try {
            RuntimeActivity game = controller.get();
            controller.windowFocusChanged(true);
            ByteArrayOutputStream sent = new ByteArrayOutputStream();
            RfbConnection connection = new RfbConnection(new ByteArrayInputStream(new byte[0]),sent,null,true,true);
            Class<?> display = Class.forName(RuntimeActivity.class.getName() + "$DisplaySession");
            Constructor<?> constructor = display.getDeclaredConstructor(RfbConnection.class,String.class,boolean.class,int.class);
            constructor.setAccessible(true);
            field(RuntimeActivity.class,"connection").set(game,connection);
            field(RuntimeActivity.class,"displaySession").set(game,constructor.newInstance(connection,"current",true,30));
            assertFalse(menu(game,"Turn off second screen",false));
            rt.observeGameWindow(receipt.put("phase","game_window_observed"));
            assertTrue(rt.gameWindowReady("current"));
            assertTrue(menu(game,"Turn off second screen",true));
            assertFalse(CompanionDisplay.enabled(context));
            assertTrue(menu(game,"Turn on second screen",true));
            assertTrue(CompanionDisplay.enabled(context));
            assertFalse(game.companionCommand("/map")); // No secondary display
            int id = panel(game);
            try {
                CompanionDisplay companion = (CompanionDisplay)field(RuntimeActivity.class,"companion").get(game);
                Runnable refresh = (Runnable)field(RuntimeActivity.class,"refresh").get(game);
                refresh.run();
                idle();
                assertTrue(companion.status(),companion.showing());
                controller.windowFocusChanged(true);
                assertTrue(game.companionKeys(0xffc6));
                assertFalse(game.companionKeys(0xff0d)); // One tap per gesture, no overlapping shortcuts.
                ExecutorService input = (ExecutorService)field(RuntimeActivity.class,"input").get(game);
                input.submit(()->{}).get(5,TimeUnit.SECONDS);
                ByteBuffer events = ByteBuffer.wrap(sent.toByteArray());
                expect(events,0xffc6,true);
                expect(events,0xffc6,false);
                assertFalse(events.hasRemaining());
                rt.observeGameWindow(receipt.put("phase","completed"));
                refresh.run();
                assertFalse(rt.gameWindowReady("current"));
                assertFalse(companion.showing());
            } finally {
                ShadowDisplayManager.removeDisplay(id);
            }
        } finally {
            controller.pause().stop().destroy();
            rt.starting = false;
        }
    }

    private static View labelled(View root, String label) {
        if (root instanceof TextView && label.contentEquals(((TextView)root).getText())) return root;
        if (root instanceof ViewGroup) for (int i = 0; i < ((ViewGroup)root).getChildCount(); i++) {
            View found = labelled(((ViewGroup)root).getChildAt(i), label);
            if (found != null) return found;
        }
        return null;
    }

    private static CompanionWindow openOnMainScreen(RuntimeActivity game) throws Exception {
        Method open = RuntimeActivity.class.getDeclaredMethod("openCompanion");
        open.setAccessible(true);
        open.invoke(game);
        idle();
        CompanionWindow window = (CompanionWindow)field(RuntimeActivity.class,"companionWindow").get(game);
        assertNotNull(window);
        assertTrue(window.isShowing());
        return window;
    }

    @Test public void oneScreenShowsTheSamePanelsWithControllerFocusAndGivesTheGameItsKeysBack() throws Exception {
        Context context = RuntimeEnvironment.getApplication();
        // This tab needs no server reply.
        context.getSharedPreferences("companion",0).edit().putString("last_tab","Actions").commit();
        ClientRuntime rt = ClientRuntime.get(context);
        rt.starting = true;
        field(ClientRuntime.class,"sessionId").set(rt, "current");
        rt.observeGameWindow(new JSONObject().put("session_id","current").put("phase","game_window_observed").put("action","launch"));
        ActivityController<RuntimeActivity> controller = Robolectric.buildActivity(RuntimeActivity.class).setup().visible();
        try {
            RuntimeActivity game = controller.get();
            controller.windowFocusChanged(true);
            ByteArrayOutputStream sent = new ByteArrayOutputStream();
            RfbConnection connection = new RfbConnection(new ByteArrayInputStream(new byte[0]),sent,null,true,true);
            Constructor<?> constructor = Class.forName(RuntimeActivity.class.getName() + "$DisplaySession")
                .getDeclaredConstructor(RfbConnection.class,String.class,boolean.class,int.class);
            constructor.setAccessible(true);
            field(RuntimeActivity.class,"connection").set(game,connection);
            field(RuntimeActivity.class,"displaySession").set(game,constructor.newInstance(connection,"current",true,30));
            assertFalse(menu(game,"Companion panels",false)); // No solo world is running.

            CompanionWindow window = openOnMainScreen(game);
            View content = window.getWindow().getDecorView();
            for (String tab : new String[]{"Squadmates","Map","Inventory","Guilds","Actions"}) assertNotNull(tab, labelled(content,tab));
            ArrayList<View> reachable = new ArrayList<>(); // With a controller, outside touch mode
            content.addFocusables(reachable,View.FOCUS_DOWN,View.FOCUSABLES_ALL);
            assertTrue(reachable.contains(labelled(content,"Guilds")));
            assertTrue(reachable.contains(labelled(content,"Back to the game")));
            labelled(content,"Back to the game").performClick();
            idle();
            assertFalse(window.isShowing());
            assertNull(field(RuntimeActivity.class,"companionWindow").get(game));
            assertEquals(0,sent.size());

            // A shortcut first returns the screen, then presses its keys exactly once.
            window = openOnMainScreen(game);
            labelled(window.getWindow().getDecorView(),"Magic").performClick();
            assertFalse(window.isShowing());
            assertEquals(0,sent.size());
            controller.windowFocusChanged(true);
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(400));
            ((ExecutorService)field(RuntimeActivity.class,"input").get(game)).submit(()->{}).get(5,TimeUnit.SECONDS);
            ByteBuffer events = ByteBuffer.wrap(sent.toByteArray());
            expect(events,0xffe3,true);
            expect(events,'m',true);
            expect(events,'m',false);
            expect(events,0xffe3,false);
            assertFalse(events.hasRemaining());

            // Leaving the game closes the panels and forgets a pending shortcut.
            sent.reset();
            window = openOnMainScreen(game);
            controller.pause();
            assertFalse(window.isShowing());
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(400));
            controller.resume();
            assertNull(field(RuntimeActivity.class,"companionWindow").get(game));
        } finally {
            controller.pause().stop().destroy();
            rt.starting = false;
        }
    }

    private static boolean menu(RuntimeActivity viewer,String name,boolean click) throws Exception {
        FrameLayout layout = (FrameLayout)field(RuntimeActivity.class,"layout").get(viewer);
        for(int i=0;i<layout.getChildCount();i++)
            if ("Game menu".equals(layout.getChildAt(i).getContentDescription())) layout.getChildAt(i).performClick();
        AlertDialog dialog = ShadowAlertDialog.getLatestAlertDialog();
        ListView list = dialog.getListView();
        try {
            for (int i=0;i<list.getCount();i++) if(name.equals(list.getItemAtPosition(i))) {
                if (click) list.performItemClick(null,i,i);
                return true;
            }
            return false;
        } finally {
            dialog.dismiss();
            idle();
        }
    }

    @Test public void fixedActionsEmitBalancedRfbKeysAndDropStaleCommands() throws Exception {
        assertNull(CompanionInput.command("/map\r/say test"));
        assertNull(CompanionInput.command("/logout"));
        assertNull(CompanionInput.shortcut('z'));
        assertNull(CompanionInput.key(0xffe3));
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        RfbConnection connection = new RfbConnection(new ByteArrayInputStream(new byte[0]),bytes,null,true,true);
        CompanionInput.command("/map").send(connection, () -> true);
        ByteBuffer events = ByteBuffer.wrap(bytes.toByteArray());
        for (int key : new int[]{0xff1b, '/', 'm', 'a', 'p', 0xff0d}) {
            expect(events, key, true);
            expect(events, key, false);
        }
        assertFalse(events.hasRemaining());
        bytes.reset();
        CompanionInput.shortcut('i').send(connection, () -> true);
        events = ByteBuffer.wrap(bytes.toByteArray());
        expect(events, 0xffe3, true);
        expect(events, 'i', true);
        expect(events, 'i', false);
        expect(events, 0xffe3, false);
        bytes.reset();
        AtomicInteger checks = new AtomicInteger();
        CompanionInput.shortcut('i').send(connection, () -> checks.incrementAndGet() == 1);
        events = ByteBuffer.wrap(bytes.toByteArray());
        expect(events, 0xffe3, true);
        expect(events, 0xffe3, false);
        assertFalse(events.hasRemaining());
    }

    private static void expect(ByteBuffer events, int sym, boolean down) {
        assertEquals(4,events.get());
        assertEquals(down?1:0,events.get());
        assertEquals(0,events.getShort());
        assertEquals(sym,events.getInt());
    }
}
