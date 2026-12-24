package io.github.russianranger.lsb;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.View;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

import static io.github.russianranger.lsb.CompanionStyle.*;

/** The second display maps only the active local character. Nothing from a previous session is persisted. */
final class CompanionMap extends LinearLayout implements CompanionPanel {
    private final Host host;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Runnable poll = this::refresh;
    private final TextView zone, coordinates, notice;
    private final Chart chart;
    private final LinearLayout controls;
    private final Button game, floors;
    private final android.content.SharedPreferences preferences;
    private ExecutorService worker;
    private Future<?> terrain;
    private String identity = "";
    private int session, mapVersion;
    private boolean active;

    CompanionMap(Context context, Host host) {
        super(context);
        this.host = host;
        setOrientation(VERTICAL);
        setBackgroundColor(BG);
        LinearLayout header = new LinearLayout(context);
        header.setGravity(Gravity.CENTER_VERTICAL);
        zone = title(context, "Map");
        zone.setSingleLine();
        zone.setEllipsize(TextUtils.TruncateAt.END);
        coordinates = text(context, "", 13, BLUE);
        coordinates.setPadding(0, 0, dp(context, 4), 0);
        header.addView(zone, new LayoutParams(0, -2, 1));
        header.addView(coordinates);
        addView(header);

        FrameLayout canvas = new FrameLayout(context);
        chart = new Chart(context);
        canvas.addView(chart, new FrameLayout.LayoutParams(-1, -1));
        notice = text(context, "", 16, MUTED);
        notice.setGravity(Gravity.CENTER);
        notice.setPadding(dp(context, 14), dp(context, 5), dp(context, 14), dp(context, 5));
        canvas.addView(notice, new FrameLayout.LayoutParams(-1, -1));
        addView(canvas, new LayoutParams(-1, 0, 1));

        LinearLayout bar = new LinearLayout(context);
        bar.setPadding(0, dp(context, 4), 0, 0);
        controls = new LinearLayout(context);
        addControl("−", "Zoom out", 1, () -> chart.zoom(.625f));
        addControl("Fit", "Fit whole zone", 1.3f, chart::fit);
        addControl("Center", "Follow your character", 1.8f, chart::center);
        addControl("+", "Zoom in", 1, () -> chart.zoom(1.6f));
        preferences = context.getSharedPreferences("companion", Context.MODE_PRIVATE);
        floors = button(context, "", () -> choose(next()));
        LayoutParams floorSlot = new LayoutParams(0, -2, 1.9f);
        floorSlot.rightMargin = dp(context, 3);
        controls.addView(floors, floorSlot);
        bar.addView(controls, new LayoutParams(0, -2, 1));
        game = button(context, "Game map", this::openMap);
        game.setContentDescription("Open the map in Final Fantasy XI");
        bar.addView(game, new LayoutParams(-2, -2));
        addView(bar);
        unavailable("Waiting for your character…");
    }

    /** Auto, then the whole zone, then every floor from the top down. */
    private int next() {
        int count = chart.mesh == null ? 0 : chart.mesh.floors.count();
        return chart.choice == Chart.AUTO ? Chart.ALL : chart.choice == Chart.ALL ? 0 : chart.choice + 1 < count ? chart.choice + 1 : Chart.AUTO;
    }

    private void choose(int choice) {
        chart.choice = choice;
        // Only the general habit is kept. A single floor means nothing in another zone.
        if (choice < 0) preferences.edit().putBoolean("map_all_floors", choice == Chart.ALL).apply();
        showFloor();
    }

    /** Draws a floor on the worker the first time it is needed. The previous picture stays until it is ready. */
    private void showFloor() {
        CompanionMapMesh mesh = chart.mesh;
        int count = mesh == null ? 1 : mesh.floors.count();
        floors.setVisibility(count > 1 ? VISIBLE : GONE);
        if (count < 2) return;
        int wanted = chart.choice == Chart.AUTO ? chart.current : chart.choice;
        String name = chart.choice == Chart.ALL ? "All floors" : wanted < 0 ? "Auto" : (chart.choice == Chart.AUTO ? "Auto " : "Floor ") + (wanted + 1) + "/" + count;
        floors.setText(name);
        floors.setContentDescription("Map floors, " + name + ". Tap to change");
        if (worker == null || chart.drawn == wanted || chart.choice == Chart.ALL || wanted < 0) { chart.invalidate(); return; }
        int version = mapVersion;
        worker.submit(() -> {
            android.graphics.Bitmap picture;
            try { picture = mesh.floor(wanted); }
            catch (Exception failed) { picture = null; }
            android.graphics.Bitmap result = picture;
            ui.post(() -> {
                boolean latest = active && version == mapVersion && chart.mesh == mesh && wanted == (chart.choice == Chart.AUTO ? chart.current : chart.choice);
                if (latest && result != null) chart.floor(wanted, result);
                else if (result != null) result.recycle();
            });
        });
    }

    private void openMap() {
        game.setText(host.command("/map") ? "Game map" : "Retry map");
    }

    private void addControl(String label, String description, float weight, Runnable action) {
        Button button = button(getContext(), label, action);
        button.setContentDescription(description);
        LayoutParams slot = new LayoutParams(0, -2, weight);
        slot.rightMargin = dp(getContext(), 3);
        controls.addView(button, slot);
    }

    @Override public void start() {
        if (active) return;
        active = true;
        session++;
        refresh();
    }

    @Override public void stop() {
        active = false;
        session++;
        ui.removeCallbacks(poll);
        unavailable("Waiting for your character…");
        if (worker != null) worker.shutdownNow();
        worker = null;
    }

    private void refresh() {
        if (!active) return;
        if (!host.extended()) {
            boolean connected = host.connected();
            unavailable(connected
                ? "Live maps need an updated Solo World server. Use Game map to open the map on the main screen."
                : "Sign in to a managed Solo World for live maps. Game map opens the client map on the main screen.");
            if (!connected) ui.postDelayed(poll, 5000);
            return;
        }
        int requestSession = session;
        host.request("map", "", new JSONObject(), (response, error) -> {
            if (!active || requestSession != session) return;
            JSONObject data = response != null && response.optBoolean("ok") ? response.optJSONObject("map") : null;
            if (data == null) {
                String reason = response != null ? response.optString("message") : error;
                unavailable(TextUtils.isEmpty(reason) ? "Waiting for your character…" : reason);
            } else {
                update(data);
            }
            ui.postDelayed(poll, data == null ? 2200 : 900);
        });
    }

    private void resetZone() {
        mapVersion++;
        if (terrain != null) terrain.cancel(true);
        terrain = null;
        identity = "";
        chart.clear();
        floors.setVisibility(GONE);
    }

    private void unavailable(String message) {
        if (!identity.isEmpty()) resetZone();
        zone.setText("Map");
        coordinates.setText("");
        notice.setText(message);
        notice.setVisibility(VISIBLE);
        controls.setVisibility(GONE);
        ((LayoutParams)game.getLayoutParams()).width = LayoutParams.MATCH_PARENT;
        game.requestLayout();
    }

    private void update(JSONObject data) {
        String name = data.optString("zone"), character = data.optString("character");
        int id = data.optInt("zoneId", -1), rotation = data.optInt("rotation", -1);
        float x = (float)data.optDouble("x"), z = (float)data.optDouble("z"), y = (float)data.optDouble("y", 0);
        if (name.isEmpty() || character.isEmpty() || id < 0 || rotation < 0 || rotation > 255
            || !(Math.abs(x) < 100000 && Math.abs(z) < 100000)) {
            unavailable("Waiting for a valid location…");
            return;
        }
        String key = character + "/" + id + "/" + name;
        if (!key.equals(identity)) {
            resetZone();
            identity = key;
            notice.setVisibility(GONE);
            controls.setVisibility(VISIBLE);
            ((LayoutParams)game.getLayoutParams()).width = LayoutParams.WRAP_CONTENT;
            game.requestLayout();
            zone.setText(name.replace('_', ' '));
            load(name);
        }
        // Stationary characters need no repeated layout, drawing or text formatting.
        if (chart.at(x, -z, rotation, -y)) return;
        coordinates.setText(String.format(Locale.ROOT, "X %.1f    Z %.1f", x, z));
        chart.setContentDescription(name.replace('_', ' ') + ", " + coordinates.getText());
        // LandSandBoat maps world +Z to Detour −Z. North is up on the chart.
        chart.position(x, -z, rotation, -y);
        if (chart.follow()) showFloor();
    }

    private void load(String zoneName) {
        if (worker == null) worker = Executors.newSingleThreadExecutor();
        int version = mapVersion;
        Context application = getContext().getApplicationContext();
        terrain = worker.submit(() -> {
            CompanionMapMesh map;
            try { map = CompanionMapMesh.load(application, zoneName); }
            catch (Exception unavailable) { map = null; }
            if (Thread.currentThread().isInterrupted()) return;
            CompanionMapMesh result = map;
            ui.post(() -> {
                if (!active || version != mapVersion) return;
                chart.choice = preferences.getBoolean("map_all_floors", false) ? Chart.ALL : Chart.AUTO;
                chart.loaded(result);
                chart.follow();
                showFloor();
            });
        });
    }

    /** Touch gestures stay on this display. Position samples and trail are expressed in X, −Z. */
    private static final class Chart extends View {
        static final int AUTO = -1, ALL = -2;
        /** choice is what the player selected, current the floor under the character, drawn the one in picture. */
        int choice = AUTO, current = -1, drawn = -1;
        private android.graphics.Bitmap picture;
        private final float density;
        private final Paint brush = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
        private final Path arrow = new Path(), path = new Path();
        private final RectF rect = new RectF();
        private final ScaleGestureDetector pinch;
        private final float[] track = new float[240];
        private int count;
        private CompanionMapMesh mesh;
        private float x, y, elevation, heading, centerX, centerY, scale;
        private boolean following = true, fitted, loading;
        private float touchX, touchY;

        Chart(Context context) {
            super(context);
            density = getResources().getDisplayMetrics().density;
            setBackgroundColor(CompanionMapMesh.SEA);
            arrow.moveTo(12 * density, 0);
            arrow.lineTo(-8 * density, -7 * density);
            arrow.lineTo(-4 * density, 0);
            arrow.lineTo(-8 * density, 7 * density);
            arrow.close();
            pinch = new ScaleGestureDetector(context, new ScaleGestureDetector.SimpleOnScaleGestureListener() {
                @Override public boolean onScale(ScaleGestureDetector detector) {
                    float before = scale;
                    zoom(detector.getScaleFactor());
                    following = false;
                    centerX += (detector.getFocusX() - getWidth() / 2f) * (1 / before - 1 / scale);
                    centerY += (detector.getFocusY() - getHeight() / 2f) * (1 / before - 1 / scale);
                    return true;
                }
            });
        }

        void clear() {
            count = 0;
            mesh = null;
            if (picture != null) picture.recycle();
            picture = null;
            current = drawn = -1;
            loading = true;
            following = true;
            fitted = false;
            scale = 0;
            setContentDescription(null);
            invalidate();
        }

        void loaded(CompanionMapMesh next) {
            mesh = next;
            loading = false;
            if (fitted) fit();
            invalidate();
        }

        void floor(int floor, android.graphics.Bitmap next) {
            if (picture != null) picture.recycle();
            picture = next;
            drawn = floor;
            invalidate();
        }

        /** True when the character has really reached another floor. */
        boolean follow() {
            if (mesh == null || count == 0 || mesh.floors.count() < 2) return false;
            int before = current;
            current = mesh.floors.follow(current, x, y, elevation);
            return current != before;
        }

        boolean at(float px, float py, int rotation, float up) {
            return count > 0 && x == px && y == py && elevation == up && heading == rotation * 360f / 256f;
        }

        void position(float px, float py, int rotation, float up) {
            x = px; y = py; elevation = up;
            heading = rotation * 360f / 256f;
            if (count == 0 || Math.hypot(px - track[count - 2], py - track[count - 1]) > .5) {
                if (count == track.length) {
                    System.arraycopy(track, 2, track, 0, count - 2);
                    count -= 2;
                }
                track[count++] = px;
                track[count++] = py;
            }
            if (scale == 0) scale = initialScale();
            if (following) center();
            else if (fitted) fit();
            else invalidate();
        }

        private float initialScale() {
            return Math.max(density, Math.min(getWidth(), getHeight()) / 145f);
        }

        @Override protected void onSizeChanged(int width, int height, int oldWidth, int oldHeight) {
            if (fitted) fit();
            else if (oldWidth == 0 || oldHeight == 0) scale = initialScale();
        }

        void fit() {
            if (count == 0) return;
            rect.set(x - 5, y - 5, x + 5, y + 5);
            if (mesh != null) rect.union(mesh.bounds);
            for (int i = 0; i < count; i += 2) rect.union(track[i], track[i + 1]);
            centerX = rect.centerX();
            centerY = rect.centerY();
            scale = Math.min(Math.max(1, getWidth() - 32 * density) / rect.width(),
                Math.max(1, getHeight() - 48 * density) / rect.height());
            following = false;
            fitted = true;
            invalidate();
        }

        void center() {
            centerX = x;
            centerY = y;
            if (fitted) scale = initialScale();
            following = true;
            fitted = false;
            invalidate();
        }

        void zoom(float factor) {
            if (count == 0 || !Float.isFinite(factor) || factor <= 0) return;
            fitted = false;
            scale = Math.max(.025f * density, Math.min(18 * density, scale * factor));
            invalidate();
        }

        @Override public boolean onTouchEvent(MotionEvent event) {
            if (count == 0) return false;
            pinch.onTouchEvent(event);
            if (event.getActionMasked() == MotionEvent.ACTION_POINTER_UP) {
                int remaining = event.getActionIndex() == 0 ? 1 : 0;
                touchX = event.getX(remaining);
                touchY = event.getY(remaining);
                return true;
            }
            if (event.getActionMasked() == MotionEvent.ACTION_MOVE && event.getPointerCount() == 1 && !pinch.isInProgress()) {
                centerX -= (event.getX() - touchX) / scale;
                centerY -= (event.getY() - touchY) / scale;
                following = fitted = false;
                invalidate();
            }
            touchX = event.getX();
            touchY = event.getY();
            return true;
        }

        private float screenX(float value) { return getWidth() * .5f + (value - centerX) * scale; }
        private float screenY(float value) { return getHeight() * .5f + (value - centerY) * scale; }

        @Override protected void onDraw(Canvas c) {
            if (count == 0 || scale <= 0) return;
            int width = getWidth(), height = getHeight();
            brush.setStyle(Paint.Style.FILL);
            brush.setColor(TEXT);
            if (mesh != null) {
                RectF b = mesh.bounds;
                rect.set(screenX(b.left), screenY(b.top), screenX(b.right), screenY(b.bottom));
                boolean one = choice != ALL && picture != null && drawn == (choice == AUTO ? current : choice);
                c.drawBitmap(one ? picture : mesh.image, null, rect, brush);
            }
            float unit = 1;
            while (unit * scale < 45 * density) unit *= 2;
            float spacing = unit * scale;
            brush.setColor(0x29619ed5);
            brush.setStrokeWidth(density);
            for (float gx = screenX(0) % spacing; gx < width; gx += spacing) c.drawLine(gx, 0, gx, height, brush);
            for (float gy = screenY(0) % spacing; gy < height; gy += spacing) c.drawLine(0, gy, width, gy, brush);
            path.rewind();
            for (int i = 0; i < count; i += 2) {
                float tx = screenX(track[i]), ty = screenY(track[i + 1]);
                if (i == 0 || Math.hypot(track[i] - track[i - 2], track[i + 1] - track[i - 1]) > 65) path.moveTo(tx, ty);
                else path.lineTo(tx, ty);
            }
            brush.setStyle(Paint.Style.STROKE);
            brush.setStrokeWidth(2 * density);
            brush.setColor(BLUE);
            c.drawPath(path, brush);
            float markerX = screenX(x), markerY = screenY(y);
            c.save();
            c.rotate(heading, markerX, markerY);
            c.translate(markerX, markerY);
            brush.setColor(BG);
            brush.setStrokeWidth(3 * density);
            c.drawPath(arrow, brush);
            brush.setStyle(Paint.Style.FILL);
            brush.setColor(GOLD);
            c.drawPath(arrow, brush);
            c.restore();
            brush.setTextSize(12 * density);
            brush.setShadowLayer(3 * density, 0, density, BG);
            c.drawText("N ↑", width - 34 * density, 20 * density, brush);
            brush.setColor(TEXT);
            c.drawText(loading ? "Loading terrain…" : mesh == null ? "Coordinate trail only" : "Walkable terrain · " + floorName(),
                8 * density, height - 8 * density, brush);
            brush.clearShadowLayer();
        }

        private String floorName() {
            int shown = choice == AUTO ? current : choice;
            if (choice == ALL || shown < 0 || mesh.floors.count() < 2) return "all floors";
            return "floor " + (shown + 1) + " of " + mesh.floors.count() + (choice == AUTO || shown == current ? "" : current < 0 ? "" : ", you are on " + (current + 1));
        }
    }
}
