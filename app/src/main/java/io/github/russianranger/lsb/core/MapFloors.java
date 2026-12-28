package io.github.russianranger.lsb.core;

import java.util.Arrays;

/**
 * Splits the walkable surface of one zone into floors that never overlap themselves. Outdoor zones, whose
 * hills rise without covering anything, deliberately report a single floor. Pure arithmetic on a bounded grid.
 */
public final class MapFloors {
    private static final int GRID = 420, MAX_SURFACES = 500000, MAX_FLOORS = 12;
    /** Two surfaces this far apart in one place are different floors. Closer ones are steps or rubble. */
    private static final float GAP = 4f, MERGE = 2f, SPREAD = 5f;
    private final float left, top, cell;
    private final int width, height;
    private final int[] head;
    private int[] next = new int[4096], place = new int[4096];
    private float[] level = new float[4096];
    private byte[] floor;
    private int surfaces;
    private boolean full;
    private float[] heights = new float[0];

    public MapFloors(float left, float top, float right, float bottom) {
        this.left = left;
        this.top = top;
        cell = Math.max(3f, Math.max(right - left, bottom - top) / GRID);
        width = (int) ((right - left) / cell) + 1;
        height = (int) ((bottom - top) / cell) + 1;
        head = new int[width * height];
        Arrays.fill(head, -1);
    }

    private void put(int x, int y, float at) {
        if (x < 0 || y < 0 || x >= width || y >= height || full) return;
        int index = y * width + x;
        for (int i = head[index]; i >= 0; i = next[i]) if (Math.abs(level[i] - at) <= MERGE) return;
        if (surfaces == MAX_SURFACES) { full = true; return; }
        if (surfaces == next.length) {
            next = Arrays.copyOf(next, surfaces * 2);
            place = Arrays.copyOf(place, surfaces * 2);
            level = Arrays.copyOf(level, surfaces * 2);
        }
        next[surfaces] = head[index];
        place[surfaces] = index;
        level[surfaces] = at;
        head[index] = surfaces++;
    }

    /** One triangle of the mesh: east, south and height of each corner. */
    public void add(float ax, float ay, float ah, float bx, float by, float bh, float cx, float cy, float ch) {
        float area = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay);
        int x0 = (int) ((Math.min(ax, Math.min(bx, cx)) - left) / cell), x1 = (int) ((Math.max(ax, Math.max(bx, cx)) - left) / cell);
        int y0 = (int) ((Math.min(ay, Math.min(by, cy)) - top) / cell), y1 = (int) ((Math.max(ay, Math.max(by, cy)) - top) / cell);
        boolean any = false;
        if (Math.abs(area) > .0001f) for (int y = y0; y <= y1; y++) for (int x = x0; x <= x1; x++) {
            float px = left + (x + .5f) * cell, py = top + (y + .5f) * cell;
            float b = ((px - ax) * (cy - ay) - (cx - ax) * (py - ay)) / area, c = ((bx - ax) * (py - ay) - (px - ax) * (by - ay)) / area;
            if (b < 0 || c < 0 || b + c > 1) continue;
            put(x, y, ah + b * (bh - ah) + c * (ch - ah));
            any = true;
        }
        // A sliver between two sample points still carries stairs and narrow walks.
        if (!any) put((int) (((ax + bx + cx) / 3 - left) / cell), (int) (((ay + by + cy) / 3 - top) / cell), (ah + bh + ch) / 3);
    }

    /** Returns the number of floors. One means that the zone is shown as a whole. */
    public int finish() {
        floor = new byte[surfaces];
        Arrays.fill(floor, (byte) -1);
        int covered = 0, stacked = 0;
        for (int first : head) {
            if (first < 0) continue;
            covered++;
            float low = Float.MAX_VALUE, high = -Float.MAX_VALUE;
            for (int i = first; i >= 0; i = next[i]) { low = Math.min(low, level[i]); high = Math.max(high, level[i]); }
            if (high - low >= GAP) stacked++;
        }
        if (full || covered == 0 || stacked < 25 || stacked < covered * .04f) return 1;
        int count = 0, least = Math.max(30, covered / 50);
        int[] queue = new int[surfaces];
        float[] found = new float[MAX_FLOORS];
        while (count < MAX_FLOORS) {
            float seed = peak();
            if (Float.isNaN(seed)) break;
            int size = flood(seed, (byte) count, queue);
            if (size == 0) break;
            if (size < least) {
                // Too small to choose by name. It stays visible as terrain outside every floor.
                for (int i = 0; i < size; i++) floor[queue[i]] = -2;
                continue;
            }
            float sum = 0;
            for (int i = 0; i < size; i++) sum += level[queue[i]];
            found[count++] = sum / size;
        }
        if (count < 2) { Arrays.fill(floor, (byte) -1); return 1; }
        sort(found, count);
        return heights.length;
    }

    /** The height at which most of the unassigned ground lies. */
    private float peak() {
        float low = Float.MAX_VALUE, high = -Float.MAX_VALUE;
        for (int i = 0; i < surfaces; i++) if (floor[i] == -1) { low = Math.min(low, level[i]); high = Math.max(high, level[i]); }
        if (low > high) return Float.NaN;
        int[] bins = new int[(int) Math.min(4000, high - low + 1)];
        for (int i = 0; i < surfaces; i++) if (floor[i] == -1) bins[Math.min(bins.length - 1, (int) (level[i] - low))]++;
        int best = 0;
        long most = -1;
        for (int i = 0; i < bins.length; i++) {
            long sum = 0;
            for (int j = Math.max(0, i - 2); j <= Math.min(bins.length - 1, i + 2); j++) sum += bins[j];
            if (sum > most) { most = sum; best = i; }
        }
        return low + best + .5f;
    }

    /** Everything near one height joins this floor, connected or not, as long as it never covers itself. */
    private int flood(float seed, byte id, int[] members) {
        int size = 0;
        for (int first : head) {
            int chosen = -1;
            for (int i = first; i >= 0; i = next[i]) {
                if (floor[i] == -1 && Math.abs(level[i] - seed) <= SPREAD && (chosen < 0 || Math.abs(level[i] - seed) < Math.abs(level[chosen] - seed))) chosen = i;
            }
            if (chosen >= 0) { floor[chosen] = id; members[size++] = chosen; }
        }
        return size;
    }

    /** Number the floors from the top down, the way a building is read. */
    private void sort(float[] found, int count) {
        byte[] rank = new byte[count];
        heights = Arrays.copyOf(found, count);
        Arrays.sort(heights);
        for (int i = 0; i < count / 2; i++) { float swap = heights[i]; heights[i] = heights[count - 1 - i]; heights[count - 1 - i] = swap; }
        boolean[] taken = new boolean[count];
        for (int i = 0; i < count; i++) for (int j = 0; j < count; j++) if (!taken[j] && heights[j] == found[i]) { rank[i] = (byte) j; taken[j] = true; break; }
        for (int i = 0; i < surfaces; i++) floor[i] = floor[i] >= 0 ? rank[floor[i]] : -1;
    }

    public int count() { return Math.max(1, heights.length); }
    public float height(int floor) { return heights[floor]; }

    /** The floor under a point, or -1 where no floor is known within reach. */
    public int at(float x, float y, float h) {
        int column = (int) ((x - left) / cell), row = (int) ((y - top) / cell), best = -1;
        float distance = 8f;
        for (int radius = 0; radius <= 2 && best < 0; radius++) {
            for (int dy = -radius; dy <= radius; dy++) for (int dx = -radius; dx <= radius; dx++) {
                int cx = column + dx, cy = row + dy;
                if (Math.max(Math.abs(dx), Math.abs(dy)) != radius || cx < 0 || cy < 0 || cx >= width || cy >= height) continue;
                for (int i = head[cy * width + cx]; i >= 0; i = next[i]) {
                    if (floor[i] >= 0 && Math.abs(level[i] - h) < distance) { distance = Math.abs(level[i] - h); best = floor[i]; }
                }
            }
        }
        return best;
    }

    /**
     * The floor to show for a moving character. The current one stays while it is still close by, so standing
     * on a ramp or walking along its edge cannot flip the map back and forth.
     */
    public int follow(int current, float x, float y, float h) {
        if (current >= 0) {
            int column = (int) ((x - left) / cell), row = (int) ((y - top) / cell);
            for (int cy = Math.max(0, row - 1); cy <= Math.min(height - 1, row + 1); cy++) for (int cx = Math.max(0, column - 1); cx <= Math.min(width - 1, column + 1); cx++) {
                for (int i = head[cy * width + cx]; i >= 0; i = next[i]) if (floor[i] == current && Math.abs(level[i] - h) <= 3f) return current;
            }
        }
        int next = at(x, y, h);
        return next < 0 ? current : next;
    }
}
