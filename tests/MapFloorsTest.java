import io.github.russianranger.lsb.core.MapFloors;

/** Floors are found only where ground really covers ground, and never flicker on a ramp. */
public final class MapFloorsTest {
    private static void check(boolean valid, String message) { if (!valid) throw new AssertionError(message); }

    private static void slab(MapFloors map, float x0, float y0, float x1, float y1, float h0, float h1) {
        map.add(x0, y0, h0, x1, y0, h1, x1, y1, h1);
        map.add(x0, y0, h0, x1, y1, h1, x0, y1, h0);
    }

    public static void main(String[] args) {
        MapFloors flat = new MapFloors(0, 0, 300, 300);
        slab(flat, 0, 0, 300, 300, 5, 5);
        check(flat.finish() == 1 && flat.count() == 1, "A flat field has floors");

        // A long hill rises 60 yalms but covers nothing.
        MapFloors hill = new MapFloors(0, 0, 400, 200);
        slab(hill, 0, 0, 400, 200, 0, 60);
        check(hill.finish() == 1, "A hill was split into floors");

        // Two halls of 200 by 200, ten yalms apart, joined by a ramp beside them.
        MapFloors tower = new MapFloors(0, 0, 260, 200);
        slab(tower, 0, 0, 200, 200, 0, 0);
        slab(tower, 0, 0, 200, 200, 10, 10);
        slab(tower, 200, 0, 220, 100, 0, 0);
        slab(tower, 240, 0, 260, 100, 10, 10);
        slab(tower, 220, 0, 240, 40, 0, 10);
        check(tower.finish() == 2, "Expected two floors, found " + tower.count());
        check(tower.height(0) > tower.height(1), "Floors are not numbered from the top");
        check(tower.at(100, 100, 10) == 0 && tower.at(100, 100, 0) == 1, "A point is on the wrong floor");
        check(tower.at(100, 100, 60) == -1, "A distant height was placed on a floor");
        check(tower.at(-50, 100, 0) == -1, "A point outside the mesh has a floor");

        // Up the ramp, then pacing around its middle. The map may change once per real climb.
        int floor = tower.follow(-1, 205, 20, 0), changes = 0;
        check(floor == 1, "Started on the wrong floor");
        for (float x = 205; x <= 255; x += .5f) {
            int next = tower.follow(floor, x, 20, Math.max(0, Math.min(10, (x - 220) / 2)));
            if (next != floor) changes++;
            floor = next;
        }
        check(floor == 0 && changes == 1, "Climbing changed the floor " + changes + " times");
        floor = tower.follow(-1, 229, 20, 4.5f);
        changes = 0;
        for (int step = 0; step < 200; step++) {
            float x = 230 + (float) Math.sin(step / 3.0) * 1.5f;
            int next = tower.follow(floor, x, 20, (x - 220) / 2);
            if (next != floor) changes++;
            floor = next;
        }
        check(changes <= 1, "Pacing on a ramp flickered " + changes + " times");
        // Falling through unknown space keeps the last floor instead of guessing.
        check(tower.follow(1, -500, -500, 0) == 1, "Lost the floor outside the mesh");
        System.out.println("MapFloorsTest passed");
    }
}
