package io.github.russianranger.lsb;

import android.os.Build;
import android.os.PowerManager;
import java.io.File;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONObject;

/** Android's own view of the heat during one game session, for the support ZIP: the
 * throttling status, and how much of the way to severe throttling is used up. */
final class HeatLog {
    interface Source {
        int status();
        float headroom();
    }

    private static final int KEPT = 360;
    private final File file;
    private final String session;
    private final Source source;
    private final List<double[]> samples = new ArrayList<>();
    private int seconds, every = 10, worst, told = -1;

    HeatLog(File file, String session, Source source) {
        this.file = file;
        this.session = session;
        this.source = source;
    }

    static Source android(PowerManager power) {
        return new Source() {
            @Override public int status() {
                return power != null && Build.VERSION.SDK_INT >= 29 ? power.getCurrentThermalStatus() : 0;
            }
            @Override public float headroom() {
                return power != null && Build.VERSION.SDK_INT >= 30 ? power.getThermalHeadroom(0) : Float.NaN;
            }
        };
    }

    /** Once a second. Returns the throttling status: 0 is none, 3 is severe. */
    int tick() {
        int status;
        try {
            status = source.status();
        } catch (RuntimeException unavailable) {
            return 0; // A vendor's thermal service must not end a game session.
        }
        worst = Math.max(worst, status);
        if (seconds++ % every == 0) {
            sample(status);
            if (samples.size() % 6 == 1) write();
        }
        return status;
    }

    /** For the runtime, which keeps the game on the fastest core only while the device is cool. */
    void tell(File shared, int status) {
        if (status == told) return;
        try {
            ClientRuntime.write(shared, status + "\n");
            told = status;
        } catch (java.io.IOException ignored) {
            // The next second tries again.
        }
    }

    private void sample(int status) {
        float used;
        try {
            used = source.headroom();
        } catch (RuntimeException unavailable) {
            used = Float.NaN;
        }
        samples.add(new double[]{status, Float.isNaN(used) || Float.isInfinite(used) ? -1 : Math.round(used * 100) / 100.0});
        if (samples.size() < KEPT) return;
        // A long session keeps its whole length at half the detail, with the warmer value of each pair.
        for (int i = 0; i < KEPT / 2; i++) {
            double[] a = samples.get(2 * i), b = samples.get(2 * i + 1);
            samples.set(i, new double[]{Math.max(a[0], b[0]), Math.max(a[1], b[1])});
        }
        samples.subList(KEPT / 2, samples.size()).clear();
        every *= 2;
    }

    void write() {
        try {
            JSONArray rows = new JSONArray();
            for (double[] sample : samples) rows.put(new JSONArray().put((int)sample[0]).put(sample[1] < 0 ? JSONObject.NULL : (Object)sample[1]));
            ClientRuntime.write(file, new JSONObject().put("format", 1).put("session_id", session).put("policy", "fixed_metadata_only")
                .put("seconds", seconds).put("every_seconds", every).put("worst_status", worst)
                .put("columns", "Android throttling status (3 is severe), share of the way to severe").put("samples", rows).toString());
        } catch (Exception ignored) {
            // A diagnostic never interrupts play.
        }
    }
}
