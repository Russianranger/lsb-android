package io.github.russianranger.lsb;

import android.graphics.Rect;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.LooperMode;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, manifest = Config.NONE, qualifiers = "w920dp-h520dp-mdpi")
@LooperMode(LooperMode.Mode.PAUSED)
public class LauncherSettingsTest {
    private static void layout(View view, int width) {
        view.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED));
        view.layout(0, 0, width, view.getMeasuredHeight());
    }

    private static View described(View view, String description) {
        if (description.contentEquals(view.getContentDescription() == null ? "" : view.getContentDescription())) {
            return view;
        }
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup)view;
            for (int i = 0; i < group.getChildCount(); i++) {
                View hit = described(group.getChildAt(i), description);
                if (hit != null) return hit;
            }
        }
        return null;
    }

    @Test public void searchFindsThreeAccelerationScopesAndOpensTheSelectedControl() {
        MainActivity activity = Robolectric.buildActivity(MainActivity.class).get();
        LauncherSettings.State state = new LauncherSettings.State();
        LauncherSettings settings = new LauncherSettings(activity, state);
        activity.setContentView(settings);
        EditText search = (EditText)described(settings, "Search settings");
        search.setText("acceleration");
        assertNotNull(described(settings, "Updater runtime acceleration, Client & updates"));
        assertNotNull(described(settings, "Gameplay runtime acceleration, Display & performance"));
        View server = described(settings, "Server runtime acceleration, Server");
        assertNotNull(server);
        assertTrue(server.isFocusable());
        server.performClick();
        assertEquals("server", state.group);
        assertEquals("proot_acceleration", state.target);
        assertEquals("", search.getText().toString());
        assertNotNull(settings.findViewWithTag(state.target));
        assertFalse(activity.getSharedPreferences("server", 0).contains("proot_acceleration"));
        search.setText("hostname");
        described(settings, "Server address, Connection & login").performClick();
        assertEquals("connection-login", state.group);
        assertEquals("host", state.target);
        assertTrue(settings.findViewWithTag("host") instanceof EditText);
    }

    @Test public void actualWidthControlsTheGridAndAnExpandedFormKeepsItsDraft() {
        MainActivity activity = Robolectric.buildActivity(MainActivity.class).get();
        LauncherSettings settings = new LauncherSettings(activity, new LauncherSettings.State());
        activity.setContentView(settings);
        layout(settings, 920);
        View first = settings.findViewWithTag("settings-group-connection-login");
        View second = settings.findViewWithTag("settings-group-client-updates");
        assertSame(first.getParent(), second.getParent());
        assertTrue(first.getHeight() >= 48);
        View last = settings.findViewWithTag("settings-group-diagnostics-capture");
        assertTrue("The unpaired seventh tile must remain visible", last.getHeight() >= 48);
        layout(settings, 390);
        first = settings.findViewWithTag("settings-group-connection-login");
        second = settings.findViewWithTag("settings-group-client-updates");
        assertNotSame(first.getParent(), second.getParent());
        assertTrue(first.getWidth() >= 380);
        settings.findViewWithTag("settings-group-build-defaults").performClick();
        EditText database = settings.findViewWithTag("database");
        database.setText("pending_world");
        layout(settings, 920);
        settings.findViewWithTag("settings-group-build-defaults").performClick();
        assertNull(settings.findViewWithTag("database"));
        settings.findViewWithTag("settings-group-build-defaults").performClick();
        assertSame(database, settings.findViewWithTag("database"));
        assertEquals("pending_world", database.getText().toString());
        assertFalse(activity.getSharedPreferences("server", 0).contains("database"));
    }

    @Test public void deepLinkRevealsTheExactControlAndSearchStaysPinned() {
        ActivityController<MainActivity> host = Robolectric.buildActivity(MainActivity.class).setup();
        try {
            MainActivity activity = host.get();
            LauncherSettings.State state = new LauncherSettings.State();
            state.open("display-performance", "tested-shaders");
            LauncherSettings page = new LauncherSettings(activity, state);
            activity.setContentView(page);
            page.measure(View.MeasureSpec.makeMeasureSpec(720, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(360, View.MeasureSpec.EXACTLY));
            page.layout(0, 0, 720, 360);
            page.getViewTreeObserver().dispatchOnPreDraw();
            assertTrue(page.scroller().getScrollY() > page.scroller().getHeight());
            View target = page.findViewWithTag("tested-shaders");
            Rect bounds = new Rect(0, 0, target.getWidth(), target.getHeight());
            page.scroller().offsetDescendantRectToMyCoords(target, bounds);
            int y = page.scroller().getScrollY();
            assertTrue(bounds.top >= y && bounds.bottom <= y + page.scroller().getHeight());
            View search = described(page, "Search settings");
            assertTrue(search.getGlobalVisibleRect(new Rect()));
            ((EditText)search).setText("acceleration");
            assertEquals(0, page.scroller().getScrollY());
            assertNotNull(described(page, "Updater runtime acceleration, Client & updates"));
        } finally {
            host.pause().stop().destroy();
        }
    }

    @Test public void savedSearchAndExpandedContextSurviveRecreationAndBack() {
        MainActivity activity = Robolectric.buildActivity(MainActivity.class).get();
        LauncherSettings.State state = new LauncherSettings.State();
        state.open("controller", "deadzone");
        LauncherSettings first = new LauncherSettings(activity, state);
        activity.setContentView(first);
        EditText search = (EditText)described(first, "Search settings");
        search.setText("invert");
        Bundle saved = new Bundle();
        state.save(saved);
        LauncherSettings.State restored = new LauncherSettings.State();
        restored.restore(saved);
        LauncherSettings page = new LauncherSettings(activity, restored);
        activity.setContentView(page);
        assertEquals("invert", ((EditText)described(page, "Search settings")).getText().toString());
        assertNotNull(described(page, "Invert left stick Y, Controller"));
        assertTrue(page.handleBack());
        assertNotNull(page.findViewWithTag("deadzone"));
        assertTrue(page.handleBack());
        assertNull(page.findViewWithTag("deadzone"));
        assertFalse(page.handleBack());
    }
}
