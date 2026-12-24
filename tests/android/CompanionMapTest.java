package io.github.russianranger.lsb;

import android.content.Context;
import android.graphics.Bitmap;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.annotation.LooperMode;

import java.io.File;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.Files;
import java.time.Duration;

import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, manifest = Config.NONE, qualifiers = "w480dp-h360dp-land-mdpi")
@LooperMode(LooperMode.Mode.PAUSED)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class CompanionMapTest {
    private static class Host implements CompanionPanel.Host {
        int requests;
        boolean extended = true;
        String command;
        CompanionPanel.Reply pending;

        @Override public boolean connected() { return true; }
        @Override public boolean extended() { return extended; }
        @Override public boolean command(String command) { this.command = command; return true; }
        @Override public void request(String action, String context, JSONObject args, CompanionPanel.Reply reply) {
            assertEquals("map", action);
            assertEquals("", context);
            requests++;
            pending = reply;
        }
    }

    private static TextView text(View view, String expected) {
        if (view instanceof TextView && expected.contentEquals(((TextView)view).getText())) return (TextView)view;
        if (view instanceof ViewGroup) {
            ViewGroup children = (ViewGroup)view;
            for (int i = 0; i < children.getChildCount(); i++) {
                TextView found = text(children.getChildAt(i), expected);
                if (found != null) return found;
            }
        }
        return null;
    }

    private static JSONObject location(int id, String name, int heading) throws Exception {
        return new JSONObject().put("ok", true).put("map", new JSONObject().put("zoneId", id)
            .put("zone", name).put("character", "Adventurer").put("x", 11.5).put("z", 24.5)
            .put("y", -2.0).put("rotation", heading));
    }

    @Test public void pollOnlyWhileSelectedAndForgetPositionOnZoneOrSessionLoss() throws Exception {
        Host host = new Host();
        CompanionMap panel = new CompanionMap(RuntimeEnvironment.getApplication(), host);
        panel.start();
        panel.start();
        assertEquals(1, host.requests);
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(3));
        assertEquals("a pending reply holds off the next request", 1, host.requests);
        host.pending.accept(location(235, "Bastok_Markets", 0), null);
        assertNotNull(text(panel, "Bastok Markets"));
        assertNotNull(text(panel, "X 11.5    Z 24.5"));
        panel.measure(View.MeasureSpec.makeMeasureSpec(480, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(300, View.MeasureSpec.EXACTLY));
        panel.layout(0, 0, 480, 300);
        for (String control : new String[]{"+", "Fit", "Center", "−", "Game map"}) {
            assertTrue(text(panel, control).getHeight() >= 48);
            assertTrue(text(panel, control).performClick());
        }
        assertEquals("/map", host.command);
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(1));
        assertEquals(2, host.requests);
        host.pending.accept(location(231, "Northern_San_dOria", 192), null);
        assertNull(text(panel, "Bastok Markets"));
        assertNotNull(text(panel, "Northern San dOria"));
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(1));
        host.pending.accept(null, "Zoning");
        assertNull(text(panel, "Northern San dOria"));
        assertNull(text(panel, "X 11.5    Z 24.5"));
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(3));
        int before = host.requests;
        panel.stop();
        host.pending.accept(location(235, "Bastok_Markets", 0), null);
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(5));
        assertNull(text(panel, "Bastok Markets"));
        assertEquals(before, host.requests);
    }

    @Test public void previousBridgeKeepsClientMapShortcutAndDoesNotSendUnknownRequests() {
        Host host = new Host();
        host.extended = false;
        CompanionMap panel = new CompanionMap(RuntimeEnvironment.getApplication(), host);
        panel.start();
        text(panel, "Game map").performClick();
        assertEquals("/map", host.command);
        assertEquals(0, host.requests);
        panel.stop();
    }

    /** Minimal Detour tile with one triangle in the north-west quadrant of a zone. */
    private static byte[] mesh() {
        ByteBuffer data = ByteBuffer.allocate(216).order(ByteOrder.LITTLE_ENDIAN);
        data.putInt(0x4d534554).putInt(1).putInt(1);
        data.position(40);
        data.putInt(1).putInt(168).putInt(0x444e4156).putInt(7);
        data.putInt(48 + 24, 1).putInt(48 + 28, 3);
        data.putFloat(48 + 84, 100).putFloat(48 + 92, 100);
        data.position(148);
        for (int[] vertex : new int[][]{{5, 5}, {45, 5}, {5, 45}}) {
            data.putFloat(vertex[0]).putFloat(0).putFloat(vertex[1]);
        }
        data.putShort(190, (short)1).putShort(192, (short)2);
        data.putShort(212, (short)1).put(214, (byte)3);
        return data.array();
    }

    @Test public void renderGroundUsingEastAndSouthAxesAndRejectCorruptTileData() throws Exception {
        Context ctx = RuntimeEnvironment.getApplication();
        File file = new File(ctx.getCacheDir(), "fixture.nav");
        Files.write(file.toPath(), mesh());
        CompanionMapMesh zone = CompanionMapMesh.read(file);
        assertEquals(100, zone.bounds.width(), .001);
        assertEquals(100, zone.bounds.height(), .001);
        Bitmap image = zone.image;
        int near = image.getWidth() / 8, far = image.getWidth() - near;
        assertNotEquals(image.getPixel(near, near), image.getPixel(far, far));
        assertEquals(image.getPixel(near, far), image.getPixel(far, far));
        for (int index : new int[]{0, 44, 48, 52, 190, 214}) {
            byte[] bad = mesh();
            bad[index] = (byte)255;
            Files.write(file.toPath(), bad);
            assertThrows(IOException.class, () -> CompanionMapMesh.read(file));
        }
    }

    /** Two halls of the same size, the second ten yalms above the first. */
    private static byte[] building() {
        int vertices = 148, polygons = vertices + 8 * 12;
        ByteBuffer data = ByteBuffer.allocate(polygons + 2 * 32).order(ByteOrder.LITTLE_ENDIAN);
        data.putInt(0x4d534554).putInt(1).putInt(1);
        data.position(40);
        data.putInt(1).putInt(data.capacity() - 48).putInt(0x444e4156).putInt(7);
        data.putInt(48 + 24, 2).putInt(48 + 28, 8);
        data.putFloat(48 + 84, 100).putFloat(48 + 92, 100);
        data.position(vertices);
        for (int floor = 0; floor < 2; floor++) for (int[] corner : new int[][]{{0, 0}, {95, 0}, {95, 95}, {0, 95}}) {
            data.putFloat(5 * floor + corner[0] * (floor == 0 ? 1f : .9f)).putFloat(10 * floor).putFloat(corner[1]);
        }
        for (int floor = 0; floor < 2; floor++) {
            int polygon = polygons + floor * 32;
            for (int i = 0; i < 4; i++) data.putShort(polygon + 4 + i * 2, (short) (floor * 4 + i));
            data.putShort(polygon + 28, (short) 1).put(polygon + 30, (byte) 4);
        }
        return data.array();
    }

    @Test public void separateFloorsAreDrawnOneAtATimeAndUnknownHeightsKeepTheWholeZone() throws Exception {
        Context ctx = RuntimeEnvironment.getApplication();
        File file = new File(ctx.getCacheDir(), "building.nav");
        Files.write(file.toPath(), building());
        CompanionMapMesh zone = CompanionMapMesh.read(file);
        assertEquals(2, zone.floors.count());
        // The server's Y axis points down, so a character at Y -10 stands on the upper floor.
        assertEquals(0, zone.floors.at(50, 50, 10));
        assertEquals(1, zone.floors.at(50, 50, 0));
        assertEquals(-1, zone.floors.at(50, 50, 80));
        // Only the lower hall reaches the western edge. It is bright there on its own floor and faded on the other.
        int edge = Math.round(zone.image.getWidth() * .025f), middle = zone.image.getHeight() / 2;
        Bitmap upper = zone.floor(0), lower = zone.floor(1);
        assertNotEquals(lower.getPixel(edge, middle), upper.getPixel(edge, middle));
        assertEquals(zone.image.getPixel(edge, middle), lower.getPixel(edge, middle));
        Files.write(file.toPath(), mesh());
        assertEquals("a single surface has no floor selector", 1, CompanionMapMesh.read(file).floors.count());
    }
}
