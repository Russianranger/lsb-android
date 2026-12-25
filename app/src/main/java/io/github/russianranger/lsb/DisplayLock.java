package io.github.russianranger.lsb;

/** Keeps the game's frames in step with the display.
 *
 * The game counts its frames with one clock and the display with another. Left alone,
 * they drift: whenever frames arrive close to the moment at which Android picks up the next
 * picture, some refreshes repeat a frame and others skip one, for half a minute at
 * a time. This measures the length of a refresh and where the frames arrive in it.
 * The answer goes to the game's pacing, which moves by at most half a percent. */
final class DisplayLock {
    static final int SIXTIETH = 16_666_667, MOST_STEER = 80_000, HISTORY = 16, POSTS = 128;
    private static final double SECOND = 1e9;

    private final long[] deadlines = new long[HISTORY];
    private final long[] posts = new long[POSTS];
    private int kept, posted;
    private double nominal, period;
    private int perSixtieth;
    // For the support ZIP: frames that Android could show for the right time, and their mean margin.
    private long shown, uneven, lastPost;
    private double margin;
    private boolean inStep;

    /** About twice a second: when Android picks up the picture for a coming refresh. */
    synchronized void refresh(long deadline, double hz) {
        double length = hz > 0 ? SECOND / hz : 0;
        int multiple = (int)Math.round(hz / 60);
        if (multiple < 1 || multiple > 4 || Math.abs(hz / 60 - multiple) > 0.005 * multiple) {
            kept = 0;
            nominal = period = 0;
            return;
        }
        if (Math.abs(length - nominal) > length / 200) {
            kept = 0;
            period = 0;
            nominal = length;
            perSixtieth = multiple;
        }
        if (kept > 0 && deadline <= deadlines[kept - 1]) return;
        if (kept == HISTORY) System.arraycopy(deadlines, 1, deadlines, 0, --kept);
        deadlines[kept++] = deadline;
        double span = deadline - deadlines[0];
        if (span < SECOND) return;
        // Count with the best length so far: over a long span, the display's name for it is too rough.
        double measured = span / Math.round(span / (period > 0 ? period : nominal));
        // A pause, a clock jump or a display that changed without a word: start again.
        if (Math.abs(measured - nominal) > nominal / 200) {
            deadlines[0] = deadline;
            kept = 1;
            period = 0;
        } else {
            period = measured;
        }
    }

    /** The time at which the display worker handed a new frame to Android. */
    synchronized void posted(long time) {
        if (posted < POSTS) posts[posted++] = time;
        if (period > 0 && lastPost != 0 && time > lastPost && time - lastPost < SECOND / 10) {
            long refreshes = refreshOf(time) - refreshOf(lastPost);
            shown++;
            if (refreshes != Math.round((time - lastPost) / period)) uneven++;
        }
        lastPost = time;
    }

    private long refreshOf(long time) {
        return (long)Math.ceil((time - deadlines[kept - 1]) / period);
    }

    /** Twice a second: the length of a sixtieth, and the change per frame that brings the
     * frames to a safe distance before the deadline. Zeros leave the game on its own clock. */
    synchronized int[] correct() {
        int count = posted;
        posted = 0;
        inStep = false;
        if (period <= 0) return new int[]{0, 0};
        int sixtieth = (int)Math.round(period * perSixtieth);
        if (count < 10) return new int[]{sixtieth, 0};
        // Late frames are more likely than early ones, so aim well before the deadline.
        double wanted = Math.min(5e6, 0.4 * period), sin = 0, cos = 0;
        for (int i = 0; i < count; i++) {
            double angle = 2 * Math.PI * ((posts[i] - deadlines[kept - 1] + wanted) % period) / period;
            sin += Math.sin(angle);
            cos += Math.cos(angle);
        }
        // Frames all over the place belong to a game that misses its rate. Nothing to steer.
        if (Math.hypot(sin, cos) < 0.6 * count) return new int[]{sixtieth, 0};
        double error = Math.atan2(sin, cos) / (2 * Math.PI) * period;
        margin = (wanted - error) / 1e6;
        inStep = true;
        return new int[]{sixtieth, (int)Math.max(-MOST_STEER, Math.min(MOST_STEER, -error / 60))};
    }

    /** Length of a refresh in ms, how far before the deadline frames arrive in ms, and the
     * share of frames that could be shown for the right time in percent. NaN is unknown. */
    synchronized double[] report() {
        double[] result = {period > 0 ? period / 1e6 : Double.NaN, inStep ? margin : Double.NaN, shown == 0 ? Double.NaN : 100.0 * (shown - uneven) / shown};
        shown = uneven = 0;
        return result;
    }
}
