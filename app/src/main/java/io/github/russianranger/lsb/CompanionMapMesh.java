package io.github.russianranger.lsb;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InterruptedIOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.channels.FileChannel;

import io.github.russianranger.lsb.core.MapFloors;

/** Rasterize one active server zone on a worker. The main thread only scales the resulting bitmap. */
final class CompanionMapMesh {
    private static final int SET_HEADER = 40, TILE_HEADER = 8, MESH_HEADER = 100;
    private static final int VERTEX_BYTES = 12, POLYGON_BYTES = 32;
    private static final int MAX_FILE_BYTES = 24 * 1024 * 1024, MAX_PIXELS = 1536;
    static final int SEA = 0xff0a1429, GROUND = 0xff344e76, EDGE = 0xff91abc8, FADED = 0xff16233f, FADED_EDGE = 0xff30425f;
    final Bitmap image;
    final RectF bounds;
    final MapFloors floors;
    private final File file;

    private CompanionMapMesh(Bitmap image, RectF bounds, MapFloors floors, File file) {
        this.image = image;
        this.bounds = bounds;
        this.floors = floors;
        this.file = file;
    }

    static CompanionMapMesh load(Context context, String zone) throws Exception {
        ServerRuntime server = ServerRuntime.get(context);
        String generation = server.deployment().getString("generation");
        require(generation.matches("[a-f0-9-]{36}") && zone.matches("[a-zA-Z0-9_ .\\[\\]-]{1,100}"));
        File state = server.state.getCanonicalFile();
        File mesh = new File(state, "generations/" + generation + "/server/navmeshes/" + zone + ".nav");
        require(mesh.equals(mesh.getCanonicalFile()) && mesh.isFile());
        return read(mesh);
    }

    static CompanionMapMesh read(File file) throws IOException {
        try (FileInputStream stream = new FileInputStream(file)) {
            FileChannel channel = stream.getChannel();
            require(channel.size() >= SET_HEADER && channel.size() <= MAX_FILE_BYTES);
            ByteBuffer data = channel.map(FileChannel.MapMode.READ_ONLY, 0, channel.size()).order(ByteOrder.LITTLE_ENDIAN);
            require(data.getInt(0) == 0x4d534554 && data.getInt(4) == 1);  // MSET
            int count = data.getInt(8);
            require(count > 0 && count <= 65536);

            RectF bounds = new RectF();
            int offset = SET_HEADER;
            for (int i = 0; i < count; i++) {
                Tile tile = new Tile(data, offset);
                bounds.union(tile.left, tile.top, tile.right, tile.bottom);
                offset = tile.end;
            }
            require(offset == data.limit() && !bounds.isEmpty());
            MapFloors floors = new MapFloors(bounds.left, bounds.top, bounds.right, bounds.bottom);
            Bitmap bitmap = draw(data, count, bounds, floors, -1);
            floors.finish();
            return new CompanionMapMesh(bitmap, bounds, floors, file);
        }
    }

    /** One floor in full colour over the faded rest of the zone. Runs on the same worker as the first drawing. */
    Bitmap floor(int floor) throws IOException {
        try (FileInputStream stream = new FileInputStream(file)) {
            FileChannel channel = stream.getChannel();
            require(channel.size() >= SET_HEADER && channel.size() <= MAX_FILE_BYTES);
            ByteBuffer data = channel.map(FileChannel.MapMode.READ_ONLY, 0, channel.size()).order(ByteOrder.LITTLE_ENDIAN);
            require(data.getInt(0) == 0x4d534554 && data.getInt(4) == 1);
            return draw(data, data.getInt(8), bounds, floors, floor);
        }
    }

    /** With floor -1, draws everything and collects the heights. Otherwise the chosen floor is drawn last and bright. */
    private static Bitmap draw(ByteBuffer data, int count, RectF bounds, MapFloors floors, int floor) throws IOException {
        float scale = MAX_PIXELS / Math.max(bounds.width(), bounds.height());
        Bitmap bitmap = Bitmap.createBitmap(Math.max(1, Math.round(bounds.width() * scale)),
            Math.max(1, Math.round(bounds.height() * scale)), Bitmap.Config.RGB_565);
        Canvas canvas = new Canvas(bitmap);
        canvas.drawColor(SEA);
        canvas.scale(bitmap.getWidth() / bounds.width(), bitmap.getHeight() / bounds.height());
        canvas.translate(-bounds.left, -bounds.top);
        Paint ground = new Paint();
        ground.setStrokeWidth(.5f / scale);
        ground.setStyle(Paint.Style.FILL_AND_STROKE);
        Paint edge = new Paint(Paint.ANTI_ALIAS_FLAG);
        edge.setStyle(Paint.Style.STROKE);
        edge.setStrokeWidth(1.3f / scale);
        Path fill = new Path(), border = new Path();
        boolean drewGround = false;
        for (int pass = floor < 0 ? 1 : 0; pass < 2; pass++) {
            ground.setColor(pass == 1 ? GROUND : FADED);
            edge.setColor(pass == 1 ? EDGE : FADED_EDGE);
            int offset = SET_HEADER;
            for (int i = 0; i < count; i++) {
                Tile tile = new Tile(data, offset);
                fill.rewind();
                border.rewind();
                tile.paths(data, fill, border, floors, floor, pass == 1);
                if (!fill.isEmpty()) {
                    drewGround = true;
                    canvas.drawPath(fill, ground);
                    canvas.drawPath(border, edge);
                }
                offset = tile.end;
            }
        }
        if (!drewGround) bitmap.recycle();
        require(drewGround);
        return bitmap;
    }

    private static void require(boolean valid) throws IOException {
        if (!valid) throw new IOException("Invalid or unsupported zone navigation data.");
    }

    /** Detour v7, 32-bit tile references. X/Z here are already east and south in map space. */
    private static final class Tile {
        final int vertices, polygons, vertexCount, polygonCount, end;
        final float left, top, right, bottom;

        Tile(ByteBuffer data, int offset) throws IOException {
            if (Thread.currentThread().isInterrupted()) throw new InterruptedIOException();
            require(offset <= data.limit() - TILE_HEADER - MESH_HEADER && data.getInt(offset) != 0);
            int size = data.getInt(offset + 4);
            int header = offset + TILE_HEADER;
            require(size >= MESH_HEADER && size <= data.limit() - header);
            end = header + size;
            require(data.getInt(header) == 0x444e4156 && data.getInt(header + 4) == 7); // DNAV
            polygonCount = data.getInt(header + 24);
            vertexCount = data.getInt(header + 28);
            require(polygonCount > 0 && polygonCount <= 65535 && vertexCount > 0 && vertexCount <= 65535);
            vertices = header + MESH_HEADER;
            polygons = vertices + vertexCount * VERTEX_BYTES;
            require(polygons + polygonCount * POLYGON_BYTES <= end);
            left = data.getFloat(header + 72);
            top = data.getFloat(header + 80);
            right = data.getFloat(header + 84);
            bottom = data.getFloat(header + 92);
            require(left >= -100000 && top >= -100000 && right <= 100000 && bottom <= 100000
                && right - left >= .1f && bottom - top >= .1f);
        }

        /** Detour heights point up. The server's own Y axis points down. */
        void paths(ByteBuffer data, Path fill, Path border, MapFloors floors, int floor, boolean bright) throws IOException {
            for (int i = 0; i < polygonCount; i++) {
                int polygon = polygons + i * POLYGON_BYTES;
                int flags = data.getShort(polygon + 28) & 0xffff;
                int type = data.get(polygon + 31) & 0xc0;
                if (flags == 0 || (flags & 0x10) != 0 || type != 0) continue; // Disabled or off-mesh links.
                int n = data.get(polygon + 30) & 0xff;
                require(n >= 3 && n <= 6);
                if (floor >= 0 && bright != (floorOf(data, polygon, n, floors) == floor)) continue;
                if (floor < 0) collect(data, polygon, n, floors);
                float previousX = 0, previousZ = 0;
                for (int j = 0; j <= n; j++) {
                    int index = data.getShort(polygon + 4 + (j % n) * 2) & 0xffff;
                    require(index < vertexCount);
                    int vertex = vertices + index * VERTEX_BYTES;
                    float x = data.getFloat(vertex);
                    float z = data.getFloat(vertex + 8);
                    require(Math.abs(x) <= 100000 && Math.abs(z) <= 100000);
                    if (j == 0) {
                        fill.moveTo(x, z);
                    } else {
                        fill.lineTo(x, z);
                        // Only outer edges have no neighbor. Tile links must not create grid seams.
                        if (data.getShort(polygon + 16 + (j - 1) * 2) == 0) {
                            border.moveTo(previousX, previousZ);
                            border.lineTo(x, z);
                        }
                    }
                    previousX = x;
                    previousZ = z;
                }
                fill.close();
            }
        }

        private int corner(ByteBuffer data, int polygon, int at) throws IOException {
            int index = data.getShort(polygon + 4 + at * 2) & 0xffff;
            require(index < vertexCount);
            return vertices + index * VERTEX_BYTES;
        }

        private static float height(ByteBuffer data, int vertex) throws IOException {
            float value = data.getFloat(vertex + 4);
            require(Math.abs(value) <= 100000);
            return value;
        }

        private void collect(ByteBuffer data, int polygon, int n, MapFloors floors) throws IOException {
            int a = corner(data, polygon, 0);
            for (int j = 1; j < n - 1; j++) {
                int b = corner(data, polygon, j), c = corner(data, polygon, j + 1);
                floors.add(data.getFloat(a), data.getFloat(a + 8), height(data, a), data.getFloat(b), data.getFloat(b + 8), height(data, b),
                    data.getFloat(c), data.getFloat(c + 8), height(data, c));
            }
        }

        private int floorOf(ByteBuffer data, int polygon, int n, MapFloors floors) throws IOException {
            float x = 0, y = 0, h = 0;
            for (int j = 0; j < n; j++) {
                int vertex = corner(data, polygon, j);
                x += data.getFloat(vertex);
                y += data.getFloat(vertex + 8);
                h += height(data, vertex);
            }
            return floors.at(x / n, y / n, h / n);
        }
    }
}
