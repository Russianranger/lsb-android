package io.github.russianranger.lsb;

import java.util.Random;

/** The game's pacing, the way to the screen and a display with a clock of its own, all
 * simulated. The game side does the arithmetic of windows/frame-rate.c. */
public class DisplayLockTest {
    private static int failures;

    private static void check(boolean ok, String what) {
        System.out.println((ok ? "PASS: " : "FAIL: ") + what);
        if (!ok) failures++;
    }

    /** Frames of one simulated session, seen from the display. */
    private static final class Seen {
        double uneven, fps, margin;
        int longest; // uneven frames in a row, counting short pauses as part of it
        @Override public String toString() {
            return String.format("%.2f%% uneven, worst stretch %d frames, %.3f FPS", uneven, longest, fps);
        }
    }

    /** offset: how much slower the display's refresh is than its name says, in parts per million. */
    private static Seen play(boolean locked, double hz, int fps, double offset, double phase, double stallEvery, int seconds, long seed) {
        Random random = new Random(seed);
        DisplayLock lock = new DisplayLock();
        double refresh = 1e9 / hz * (1 + offset / 1e6), first = phase * refresh;
        double now = 1e9, next = 0, start = now, update = now + 5e8, stall = now + stallEvery * 1e9;
        int[] answer = {0, 0};
        long last = 0, frames = 0, measured = 0, uneven = 0;
        int row = 0, quiet = 0;
        Seen seen = new Seen();
        while (now < start + seconds * 1e9) {
            // The game: its own work, then the wait of the frame rate control.
            now += 6e6 + 3e6 * random.nextDouble() + (random.nextInt(200) == 0 ? 4e6 : 0);
            if (stallEvery > 0 && now >= stall) {
                now += 60e6;
                stall += stallEvery * 1e9;
            }
            double unit = Math.abs(answer[0] - DisplayLock.SIXTIETH) <= 100_000 ? answer[0] : DisplayLock.SIXTIETH;
            double length = unit * (60 / fps) + answer[1];
            if (next == 0) next = now;
            else if (now >= next + length) next += Math.floor((now - next) / length) * length;
            else if (now < next) now = next + 2e4 + 8e4 * random.nextDouble();
            next += length;
            // The picture reaches Android a little later, sometimes a good deal later.
            double post = now + 3.5e6 + 0.8e6 * random.nextDouble() + (random.nextInt(100) == 0 ? 2e6 : 0);
            frames++;
            long shown = (long)Math.ceil((post - first) / refresh);
            if (post > start + 6e9 && last != 0) {
                measured++;
                boolean even = shown - last == Math.round(hz / fps);
                if (!even) {
                    uneven++;
                    row++;
                    quiet = 0;
                    seen.longest = Math.max(seen.longest, row);
                } else if (++quiet > 30) row = 0;
            }
            last = shown;
            if (locked) lock.posted((long)post);
            if (locked && now >= update) {
                update += 5e8;
                double deadline = first + Math.ceil((now + 3e6 - first) / refresh) * refresh;
                lock.refresh((long)(deadline + 3e4 * random.nextGaussian()), hz);
                answer = lock.correct();
            }
        }
        seen.uneven = 100.0 * uneven / measured;
        seen.fps = frames * 1e9 / (now - start);
        double[] report = lock.report();
        seen.margin = report[1];
        return seen;
    }

    public static void main(String[] args) {
        double worst = 0, worstFree = 0;
        int longest = 0, longestFree = 0;
        for (double hz : new double[]{60.000004, 59.94, 120.00001}) for (int fps : new int[]{60, 30}) for (double offset : new double[]{-900, -120, 40, 700}) {
            for (double phase : new double[]{0.05, 0.4, 0.75}) {
                long seed = Math.round(hz * 100 + fps + offset + phase * 7);
                Seen with = play(true, hz, fps, offset, phase, 0, 200, seed), without = play(false, hz, fps, offset, phase, 0, 200, seed);
                worst = Math.max(worst, with.uneven);
                longest = Math.max(longest, with.longest);
                worstFree = Math.max(worstFree, without.uneven);
                longestFree = Math.max(longestFree, without.longest);
                if (args.length > 0) System.out.printf("%.2f Hz, %d FPS, %+.0f ppm, phase %.2f: locked %s, margin %.1f ms | free %s%n", hz, fps, offset, phase, with, with.margin, without);
                if (with.fps < fps * 0.994 || with.fps > fps * 1.006) check(false, "the rate stays within half a percent: " + with);
            }
        }
        check(worst < 0.5 && longest < 6, String.format("frames stay in step with every display: at most %.2f%% uneven, %d in a stretch", worst, longest));
        check(worstFree > 3 && longestFree > 60, String.format("the same session without the lock: up to %.1f%% uneven, %d in a stretch", worstFree, longestFree));

        Seen with = play(true, 60, 60, 200, 0.3, 1, 200, 5), without = play(false, 60, 60, 200, 0.3, 1, 200, 5);
        check(with.uneven < 3.6 && with.uneven < without.uneven, "a stall every second does not lose the step: " + with + ", without the lock " + without);

        DisplayLock lock = new DisplayLock();
        for (int i = 0; i < 20; i++) lock.refresh(1_000_000_000L + i * 500_000_000L, 90);
        check(lock.correct()[0] == 0, "a 90 Hz display has no whole number of refreshes per frame: nothing is changed");
        // Frames without a rhythm, as from a game at 47 FPS: the length is known, but nothing is steered.
        for (int i = 0; i < 8; i++) lock.refresh(20_000_000_000L + i * 500_000_000L, 60);
        for (int i = 0; i < 47; i++) lock.posted(23_500_000_000L + i * 21_276_600L);
        int[] answer = lock.correct();
        check(answer[0] > 16_600_000 && answer[0] < 16_700_000 && answer[1] == 0, "a game that misses its rate is not steered");
        // The display switches to 120 Hz, then the device sleeps for a minute.
        lock.refresh(24_000_000_000L, 120);
        check(lock.correct()[0] == 0, "a new refresh rate is measured from the start");
        lock.refresh(25_500_000_000L, 120);
        check(Math.abs(lock.correct()[0] - 16_666_667) < 2000, "then two refreshes make one frame");
        lock.refresh(85_503_000_000L, 120);
        lock.refresh(85_503_000_000L, 120);
        answer = lock.correct();
        check(answer[0] == 0 || Math.abs(answer[0] - 16_666_667) < 80_000, "a pause leaves no wrong length behind");
        if (failures > 0) System.exit(1);
    }
}
