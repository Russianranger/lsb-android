package io.github.russianranger.lsb;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;
import org.json.JSONObject;

/** One local game launch. Only the signed-in account name crosses into the map's private run directory. */
final class SquadMenuClient implements AutoCloseable {
    private final File directory;
    private final String session = token();
    private final String account;
    private boolean closed;
    private final Object requests = new Object();

    SquadMenuClient(File directory, String account) {
        this.directory = directory;
        this.account = account;
    }

    private static String token() { return UUID.randomUUID().toString().replace("-", ""); }

    private JSONObject read(String name, int max) throws Exception {
        File file = new File(directory, name);
        if (!file.isFile()) return null;
        if (file.length() > max) throw new IOException("The squad server sent an oversized reply.");
        return new JSONObject(new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8));
    }

    private void write(String name, JSONObject data) throws IOException {
        File target = new File(directory, name);
        File temporary = File.createTempFile("squad-", ".new", directory);
        try {
            Files.write(temporary.toPath(), data.toString().getBytes(StandardCharsets.UTF_8));
            Files.move(temporary.toPath(), target.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } finally { temporary.delete(); }
    }

    /** Publish before the loader authenticates, so the map can bind this launch on actual game-in. */
    synchronized void begin() throws Exception {
        if (closed) throw new IOException("This game session ended.");
        Files.createDirectories(directory.toPath());
        write("session.json", new JSONObject().put("session", session).put("account", account));
    }

    boolean supported() {
        return capability(false);
    }

    boolean supportsCompanion() {
        return capability(true);
    }

    /** Features the running map offers, by name. Empty for a world built by an earlier launcher. */
    JSONObject features() {
        try {
            JSONObject marker = read("capability.json", 2048);
            JSONObject features = marker == null || marker.optInt("protocol") != 1 || marker.optInt("pid") < 1 ? null : marker.optJSONObject("features");
            return features == null ? new JSONObject() : features;
        } catch (Exception e) { return new JSONObject(); }
    }

    private boolean capability(boolean companion) {
        try {
            JSONObject marker = read("capability.json", 2048);
            return marker != null && marker.optInt("protocol") == 1 && marker.optInt("pid") > 0
                && (!companion || marker.optInt("companion") == 1);
        } catch (Exception e) { return false; }
    }

    private synchronized void publish(JSONObject request) throws Exception {
        if (closed) throw new IOException("This game session ended. Reopen Squadmates after signing in.");
        if (!supported()) throw new IOException("The active server does not provide the Squadmates menu. Start a compatible Solo World build.");
        JSONObject current = read("session.json", 2048);
        if (current == null || !session.equals(current.optString("session"))) {
            throw new IOException("This launch is no longer linked to the server. Sign in from Play again.");
        }
        write("request.json", request);
    }

    JSONObject request(String action, String context, JSONObject args) throws Exception {
        return request(action, context, args, () -> true);
    }

    JSONObject request(String action, String context, JSONObject args, BooleanSupplier visible) throws Exception {
        // A reopened viewer can share this launch. Let an outstanding request settle before publishing the next one.
        synchronized (requests) {
            if (!visible.getAsBoolean()) throw new IOException("The companion tab closed.");
            String id = token();
            long expires = System.currentTimeMillis() / 1000 + 8;
            publish(new JSONObject().put("id", id).put("session", session).put("action", action)
                .put("context", context).put("expires", expires).put("args", args));
            long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(10);
            do {
                synchronized (this) {
                    if (closed) throw new IOException("This game session ended. Reopen Squadmates after signing in.");
                }
                JSONObject reply = read("response.json", 96 * 1024);
                if (reply != null && id.equals(reply.optString("id")) && session.equals(reply.optString("session"))) {
                    reply.getBoolean("ok");
                    reply.getString("context");
                    reply.getString("message");
                    return reply;
                }
                Thread.sleep(100);
            } while (System.nanoTime() < deadline);
            if ("map".equals(action) || "inventory".equals(action) || "storage".equals(action) || "guilds".equals(action)) {
                throw new IOException("The server did not respond. Check that your character is in the world.");
            }
            if ("storage_move".equals(action)) {
                throw new IOException("The game did not confirm the move. Check both containers before you try again.");
            }
            throw new IOException("The server did not confirm the request. Refresh the roster to check the result.");
        }
    }

    @Override public synchronized void close() {
        closed = true;
        try {
            JSONObject current = read("session.json", 2048);
            if (current != null && session.equals(current.optString("session"))) Files.deleteIfExists(new File(directory, "session.json").toPath());
        } catch (Exception ignored) { /* A stopped server may already have removed its run files. */ }
    }
}
