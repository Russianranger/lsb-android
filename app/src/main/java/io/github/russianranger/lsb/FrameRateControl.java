package io.github.russianranger.lsb;

import android.content.SharedPreferences;
import java.io.File;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.nio.ByteOrder;
import java.nio.MappedByteBuffer;
import java.nio.channels.FileChannel;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import org.json.JSONException;
import org.json.JSONObject;

/** The frame rate of one game session: what the launch asks for, and what can still change
 * during play. The game reads the shared file once per frame. windows/frame-rate.c owns
 * the layout; runtime/frame_rate.py creates the file at each launch and removes it. */
final class FrameRateControl {
    static final String KEY = "frame_rate", CLIENT = "client";
    /** Two speed-ups beside the frame rate. Both are on unless somebody switched them off. */
    static final String VISIBILITY = "quick_visibility", FAST_CORE = "fast_core";
    /** The first choice leaves the game's own pacing alone and loads nothing. */
    static final List<String> CHOICES = Arrays.asList(CLIENT, "30", "60", "auto");
    static final String[] LABELS = {"30 FPS · the game's own timing", "30 FPS steady", "60 FPS", "Automatic · 60, or 30 when needed"};
    private static final String[] SHORT = {"30 FPS", "30 FPS steady", "60 FPS", "Auto FPS"};
    static final int BYTES = 45560, WINDOWS_KEPT = 3600;
    private static final int MODE = 16, HEAT = 20, FRAME_NS = 24, STEER_NS = 28, STATE = 40, UNAVAILABLE = 44,
        TARGET = 48, HOLD = 52, WINDOWS = 64, WINDOW = 1208, OPTIONS = 45544, WINDOW_BYTES = 12;
    private static final int PACING = 16, QUICK = 1;

    private final File file;
    private MappedByteBuffer shared;
    private boolean hot;

    FrameRateControl(File run) {
        file = new File(run, "frame-rate.bin");
    }

    static String chosen(SharedPreferences preferences) {
        String value = preferences.getString(KEY, CLIENT);
        return CHOICES.contains(value) ? value : CLIENT;
    }

    static String shortLabel(String choice) {
        return SHORT[Math.max(0, CHOICES.indexOf(choice))];
    }

    /** A paced game needs a display that keeps up, and with FEX the fast arithmetic: its
     * full 80-bit precision costs about a hundred times more in the code that moves characters. */
    static void request(JSONObject launch, String choice) throws JSONException {
        launch.put(KEY, choice);
        if (choice.equals(CLIENT)) return;
        launch.put("display_fps", 60);
        if ("fex".equals(launch.optString("engine"))) launch.put("fex_x87", true);
    }

    static boolean on(SharedPreferences preferences, String speedUp) {
        return preferences.getBoolean(speedUp, true);
    }

    static void speedUps(JSONObject launch, SharedPreferences preferences) throws JSONException {
        launch.put(VISIBILITY, on(preferences, VISIBILITY)).put(FAST_CORE, on(preferences, FAST_CORE));
    }

    /** Android reports severe throttling from 3. Wait until it is back at light before trying 60 again. */
    static boolean hot(boolean before, int status) {
        return status >= 3 || before && status >= 2;
    }

    /** Once a second while the game runs. */
    synchronized void tick(int thermalStatus) {
        hot = hot(hot, thermalStatus);
        if (open()) shared.putInt(HEAT, hot ? 1 : 0);
    }

    private boolean open() {
        if (shared != null) return true;
        if (file.length() != BYTES) return false;
        try (RandomAccessFile access = new RandomAccessFile(file, "rw")) {
            shared = access.getChannel().map(FileChannel.MapMode.READ_WRITE, 0, BYTES);
            shared.order(ByteOrder.LITTLE_ENDIAN);
            return true;
        } catch (IOException | RuntimeException error) {
            return false; // The game keeps what the launch asked for.
        }
    }

    /** True while the game's pacing is under this control, so that a choice takes effect at once. */
    synchronized boolean live() {
        return open() && (shared.getInt(STATE) & PACING) != 0 && shared.getInt(UNAVAILABLE) == 0;
    }

    /** What the running game was last told, which can differ from the setting for the next launch. */
    synchronized String current() {
        int mode = open() ? shared.getInt(MODE) + 1 : 0;
        return CHOICES.get(mode > 0 && mode < CHOICES.size() ? mode : 0);
    }

    synchronized boolean choose(String choice) {
        int mode = CHOICES.indexOf(choice) - 1;
        if (mode < 0 || !live()) return false;
        shared.putInt(MODE, mode);
        return true;
    }

    /** Whether the running game learns who is hidden without waiting for the graphics chip. */
    synchronized boolean quickVisibility() {
        return open() && (shared.getInt(OPTIONS) & QUICK) != 0;
    }

    /** Changes that from the next frame on. False if this session cannot. */
    synchronized boolean quickVisibility(boolean on) {
        if (!live()) return false;
        int options = shared.getInt(OPTIONS);
        shared.putInt(OPTIONS, on ? options | QUICK : options & ~QUICK);
        return true;
    }

    /** The duration of a sixtieth on this display, and a small change per frame that moves
     * the game's frames to the right moment of the display's cycle. Zero is unknown. */
    synchronized void display(int frameNs, int steerNs) {
        if (!open()) return;
        shared.putInt(FRAME_NS, frameNs);
        shared.putInt(STEER_NS, steerNs);
    }

    synchronized String describe() {
        if (!open()) return "The game has not started yet.";
        if (shared.getInt(UNAVAILABLE) != 0) return "This client version is not supported yet, so the game keeps its own 30 FPS.";
        int windows = shared.getInt(WINDOWS);
        if (!live() || windows <= 0) return "Waiting for the game's first frames.";
        int at = WINDOW + (windows - 1) % WINDOWS_KEPT * WINDOW_BYTES;
        int span = shared.getShort(at) & 0xffff, work = shared.getShort(at + 2) & 0xffff, frames = shared.get(at + 6) & 0xff;
        String now = String.format(Locale.ROOT, "%.0f FPS now, with %.1f ms of work per frame.", span == 0 ? 0 : frames * 1000.0 / span, work / 100.0);
        if (shared.getInt(TARGET) != 0) return now;
        switch (shared.getInt(HOLD)) {
            case 2: return now + " The title and character screens stay at 30.";
            case 3: return now + " 60 was out of reach here; it is tried again shortly.";
            case 4: return now + " The device is hot; 60 comes back when it has cooled down.";
            default: return now;
        }
    }
}
