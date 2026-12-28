package io.github.russianranger.lsb;

import android.content.SharedPreferences;
import java.io.File;
import java.io.RandomAccessFile;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.After;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33,manifest=Config.NONE)
public class FrameRateControlTest {
    private final SharedPreferences prefs = RuntimeEnvironment.getApplication().getSharedPreferences("runtime", 0);

    @After public void cleanup() {
        prefs.edit().clear().commit();
    }

    private static File folder() throws Exception {
        return Files.createTempDirectory("frame-rate").toFile();
    }

    /** What the game writes: state, reason, target, reason for 30, seconds, and the last second itself. */
    private static void game(File folder, int state, int unavailable, int target, int hold, int seconds, int frames, int work) throws Exception {
        try (RandomAccessFile file = new RandomAccessFile(new File(folder, "frame-rate.bin"), "rw")) {
            file.setLength(FrameRateControl.BYTES);
            ByteBuffer data = ByteBuffer.allocate(28).order(ByteOrder.LITTLE_ENDIAN).putInt(state).putInt(unavailable).putInt(target).putInt(hold).putInt(1).putInt(2).putInt(seconds);
            file.seek(40);
            file.write(data.array());
            ByteBuffer row = ByteBuffer.allocate(12).order(ByteOrder.LITTLE_ENDIAN).putShort((short)1000).putShort((short)work).putShort((short)1700).put((byte)frames);
            file.seek(1208 + (seconds + 3599) % 3600 * 12L);
            file.write(row.array());
        }
    }

    private static int[] controls(File folder) throws Exception {
        ByteBuffer data = ByteBuffer.wrap(Files.readAllBytes(new File(folder, "frame-rate.bin").toPath())).order(ByteOrder.LITTLE_ENDIAN);
        return new int[]{data.getInt(16), data.getInt(20), data.getInt(24), data.getInt(28)};
    }

    @Test public void theChoiceBecomesACompleteLaunchRequest() throws Exception {
        assertEquals("client", FrameRateControl.chosen(prefs));
        prefs.edit().putString("frame_rate", "144").commit();
        assertEquals("client", FrameRateControl.chosen(prefs));
        assertEquals(FrameRateControl.CHOICES.size(), FrameRateControl.LABELS.length);

        JSONObject plain = new JSONObject().put("engine", "fex").put("display_fps", 30).put("fex_x87", false);
        FrameRateControl.request(plain, "client");
        assertEquals("client", plain.getString("frame_rate"));
        assertEquals(30, plain.getInt("display_fps"));
        assertFalse(plain.getBoolean("fex_x87"));
        for (String choice : new String[]{"30", "60", "auto"}) {
            JSONObject fex = new JSONObject().put("engine", "fex").put("display_fps", 30).put("fex_x87", false);
            FrameRateControl.request(fex, choice);
            assertEquals(choice, fex.getString("frame_rate"));
            assertEquals(60, fex.getInt("display_fps"));
            assertTrue(fex.getBoolean("fex_x87"));
            JSONObject box = new JSONObject().put("engine", "box64").put("display_fps", 30);
            FrameRateControl.request(box, choice);
            assertFalse("Box64 has no such setting", box.has("fex_x87"));
        }
    }

    @Test public void bothSpeedUpsAreOnUnlessSomebodySwitchedThemOff() throws Exception {
        for (boolean quick : new boolean[]{true, false}) for (boolean fast : new boolean[]{true, false}) {
            if (!quick) prefs.edit().putBoolean("quick_visibility", false).commit();
            if (!fast) prefs.edit().putBoolean("fast_core", false).commit();
            JSONObject launch = new JSONObject();
            FrameRateControl.speedUps(launch, prefs);
            assertEquals(quick, launch.getBoolean("quick_visibility"));
            assertEquals(fast, launch.getBoolean("fast_core"));
            prefs.edit().clear().commit();
        }
    }

    @Test public void theVisibilityChecksCanChangeDuringPlay() throws Exception {
        File folder = folder(), shared = new File(folder, "frame-rate.bin");
        FrameRateControl rate = new FrameRateControl(folder);
        assertFalse(rate.quickVisibility());
        assertFalse(rate.quickVisibility(true));
        assertFalse(shared.exists());
        game(folder, 3, 0, 0, 0, 0, 0, 0);
        assertFalse("The game has no frames yet", rate.quickVisibility(true));
        game(folder, 31, 0, 1, 0, 5, 60, 912);
        // A recording has more bits there, which stay as they are.
        try (RandomAccessFile file = new RandomAccessFile(shared, "rw")) {
            file.seek(45544);
            file.write(new byte[]{6, 0, 0, 0});
        }
        for (boolean on : new boolean[]{true, false, true}) {
            assertTrue(rate.quickVisibility(on));
            assertEquals(on, rate.quickVisibility());
            assertEquals(on ? 7 : 6, ByteBuffer.wrap(Files.readAllBytes(shared.toPath())).order(ByteOrder.LITTLE_ENDIAN).getInt(45544));
        }
        assertArrayEquals(new int[]{0, 0, 0, 0}, controls(folder));
    }

    @Test public void aRunningGameTakesANewRateAndTheHeat() throws Exception {
        File folder = folder();
        FrameRateControl rate = new FrameRateControl(folder);
        // Before the launcher has made the file, nothing is created or written.
        rate.tick(4);
        rate.display(16_670_000, 5);
        assertFalse(rate.choose("60"));
        assertEquals("The game has not started yet.", rate.describe());
        assertEquals("client", rate.current());
        assertEquals(0, folder.list().length);

        game(folder, 3, 0, 0, 0, 0, 0, 0);
        assertFalse("The game has no frames yet", rate.choose("60"));
        assertTrue(rate.describe().startsWith("Waiting"));
        rate.tick(4);
        assertArrayEquals(new int[]{0, 1, 0, 0}, controls(folder));

        game(folder, 31, 0, 1, 0, 5, 60, 912);
        for (String choice : new String[]{"60", "auto", "30"}) {
            assertTrue(rate.choose(choice));
            assertEquals(FrameRateControl.CHOICES.indexOf(choice) - 1, controls(folder)[0]);
            assertEquals(choice, rate.current());
        }
        assertFalse("The game's own timing needs a new launch", rate.choose("client"));
        rate.display(16_671_234, -4321);
        assertArrayEquals(new int[]{0, 1, 16_671_234, -4321}, controls(folder));
        assertEquals("60 FPS now, with 9.1 ms of work per frame.", rate.describe());
        // Severe heat holds until Android is back at light throttling.
        int[][] steps = {{2, 1}, {1, 0}, {2, 0}, {3, 1}, {0, 0}};
        for (int[] step : steps) {
            rate.tick(step[0]);
            assertEquals("status " + step[0], step[1], controls(folder)[1]);
        }
        String[] reasons = {"", "", "title", "out of reach", "hot"};
        for (int hold = 1; hold < reasons.length; hold++) {
            game(folder, 31, 0, 0, hold, 3601, 30, 1500);
            assertTrue(rate.describe(), rate.describe().startsWith("30 FPS now, with 15.0 ms") && rate.describe().contains(reasons[hold]));
        }
    }

    @Test public void anUnknownClientVersionSaysSo() throws Exception {
        File folder = folder();
        game(folder, 1, 2, 0, 0, 0, 0, 0);
        FrameRateControl rate = new FrameRateControl(folder);
        assertFalse(rate.live());
        assertFalse(rate.choose("60"));
        assertTrue(rate.describe().contains("keeps its own 30 FPS"));
        // A file of another size belongs to another version. It is never touched.
        File other = folder();
        Files.write(new File(other, "frame-rate.bin").toPath(), new byte[100]);
        FrameRateControl wrong = new FrameRateControl(other);
        wrong.tick(5);
        assertArrayEquals(new byte[100], Files.readAllBytes(new File(other, "frame-rate.bin").toPath()));
    }

    @Test public void theRuntimeIsToldOnlyWhenTheHeatChanges() throws Exception {
        File shared = new File(folder(), "heat");
        HeatLog log = new HeatLog(new File(shared.getParentFile(), "heat.json"), "session", null);
        for (int status : new int[]{0, 2, 3, 0}) {
            log.tell(shared, status);
            assertEquals(status + "\n", ClientRuntime.read(shared, 16));
            assertTrue(shared.delete());
            log.tell(shared, status);
            assertFalse("The same status is written once", shared.exists());
        }
        // A folder that is gone for a moment only delays the news.
        File late = new File(new File(shared.getParentFile(), "file"), "heat");
        Files.write(late.getParentFile().toPath(), new byte[1]);
        log.tell(late, 4);
        assertTrue(late.getParentFile().delete());
        log.tell(late, 4);
        assertEquals("4\n", ClientRuntime.read(late, 16));
    }

    @Test public void heatIsRecordedForTheWholeSession() throws Exception {
        File file = new File(folder(), "heat.json");
        int[] status = {0};
        float[] used = {0.5f};
        List<String> asked = new ArrayList<>();
        HeatLog log = new HeatLog(file, "session", new HeatLog.Source() {
            @Override public int status() {
                if (status[0] < 0) throw new IllegalStateException("vendor service");
                return status[0];
            }
            @Override public float headroom() {
                asked.add("");
                return used[0];
            }
        });
        assertEquals(0, log.tick());
        JSONObject first = new JSONObject(ClientRuntime.read(file, 65536));
        assertEquals("session", first.getString("session_id"));
        assertEquals("[[0,0.5]]", first.getJSONArray("samples").toString());
        for (int i = 1; i < 10; i++) log.tick();
        assertEquals("One look at the headroom in ten seconds", 1, asked.size());
        status[0] = 3;
        used[0] = Float.NaN;
        assertEquals(3, log.tick());
        status[0] = -1;
        assertEquals("A failing service is no heat", 0, log.tick());
        status[0] = 1;
        used[0] = 0.75f;
        for (int i = 0; i < 3 * 3600; i++) log.tick();
        log.write();
        JSONObject last = new JSONObject(ClientRuntime.read(file, 65536));
        JSONArray samples = last.getJSONArray("samples");
        assertEquals(3, last.getInt("worst_status"));
        assertTrue(samples.length() + " samples", samples.length() < 360);
        assertTrue(Math.abs(samples.length() * last.getInt("every_seconds") - last.getInt("seconds")) <= 2 * last.getInt("every_seconds"));
        assertEquals("The hot moment survives the shortening", 3, samples.getJSONArray(0).getInt(0));
        assertEquals(0.75, samples.getJSONArray(samples.length() - 1).getDouble(1), 0.001);
    }
}
