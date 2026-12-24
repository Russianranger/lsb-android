package io.github.russianranger.lsb;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import org.json.JSONObject;

/** Drive the same client as the in-game Android menu against a running test map. */
public final class SquadMenuWire {
    private static void check(boolean valid, String message) {
        if (!valid) throw new AssertionError(message);
    }

    private static JSONObject success(JSONObject reply) throws Exception {
        check(reply.getBoolean("ok"), reply.getString("message"));
        return reply;
    }

    private static JSONObject mutation(JSONObject reply) throws Exception {
        return new JSONObject().put("revision", reply.getJSONObject("roster").getString("revision"));
    }

    private static void checkCompanion(SquadMenuClient client, String context, String name) throws Exception {
        JSONObject map = success(client.request("map", "", new JSONObject())).getJSONObject("map");
        check(map.getString("character").equals(name) && map.getInt("zoneId") == 100
            && map.getString("zone").equals("West_Ronfaure"), "Map did not identify the active local zone");
        check(map.getDouble("x") == 12.5 && map.getDouble("y") == 1.25 && map.getDouble("z") == -42.75
            && map.getInt("rotation") == 64, "Map lost live coordinates or rotation");
        JSONObject bag = success(client.request("inventory", "", new JSONObject())).getJSONObject("inventory");
        check(bag.getString("character").equals(name) && bag.getInt("gil") == 3456, "Wrong character or gil");
        boolean crystal = false;
        for (int i = 0; i < bag.getJSONArray("items").length(); i++) {
            JSONObject item = bag.getJSONArray("items").getJSONObject(i);
            check(item.getInt("slot") > 0 && item.getInt("slot") <= bag.getInt("capacity"), "Invalid bag slot");
            if (item.getInt("id") == 4096) {
                crystal = item.getString("name").equals("fire crystal") && item.getInt("quantity") >= 3
                    && !item.getBoolean("equipped");
            }
        }
        check(crystal, "Map did not return the live inventory stack");
        check(!client.request("inventory", "", new JSONObject().put("slot", 1)).getBoolean("ok"),
            "Inventory accepted unexpected arguments");
        check(success(client.request("list", "", new JSONObject())).getString("context").equals(context),
            "Opening a second squad panel invalidated the first panel");
    }

    private static void await(Path path) throws Exception {
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(30);
        while (!Files.isRegularFile(path)) {
            check(System.nanoTime() < deadline, "Map did not reach " + path.getFileName());
            Thread.sleep(25);
        }
    }

    // Exercise delivery outcomes the normal Android client deliberately never sends.
    private static JSONObject replay(Path directory, JSONObject request) throws Exception {
        Path reply = directory.resolve("response.json");
        Files.deleteIfExists(reply); // Require a new server acknowledgment, even for the same ID.
        Path tmp = Files.createTempFile(directory, "retry-", ".tmp");
        Files.writeString(tmp, request.toString());
        Files.move(tmp, directory.resolve("request.json"), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        await(reply);
        JSONObject result = new JSONObject(Files.readString(reply));
        check(result.getString("id").equals(request.getString("id")) &&
              result.getString("session").equals(request.getString("session")), "Reply did not identify the retried request");
        return result;
    }

    private static void checkRetry(Path directory, SquadMenuClient client, JSONObject current) throws Exception {
        long now = System.currentTimeMillis() / 1000;
        String context = current.getString("context");
        JSONObject q = new JSONObject().put("session", current.getString("session")).put("context", context)
            .put("id", UUID.randomUUID().toString().replace("-", "")).put("action", "new").put("expires", now - 1)
            .put("args", mutation(current).put("name", "Nora").put("job", "WAR"));
        check(!replay(directory, q).getBoolean("ok"), "Map executed an expired recruitment");
        q.put("id", UUID.randomUUID().toString().replace("-", "")).put("expires", System.currentTimeMillis() / 1000 + 8);
        JSONObject first = success(replay(directory, q));
        JSONObject duplicate = success(replay(directory, q));
        check(first.getJSONObject("roster").getString("revision").equals(duplicate.getJSONObject("roster").getString("revision")),
            "Lost recruitment reply did not return its original result");
        q.put("args", mutation(first).put("name", "Leon").put("job", "WAR"));
        check(!replay(directory, q).getBoolean("ok"), "Map reused a recruitment ID with a different payload");
        JSONObject finalRoster = success(client.request("list", context, new JSONObject())).getJSONObject("roster");
        check(finalRoster.getJSONArray("slots").length() == 2 &&
              finalRoster.getJSONArray("slots").getJSONObject(1).getString("name").equals("Nora"),
              "Expiry, retry or ID collision changed the wrong roster");
    }

    public static void main(String[] argv) throws Exception {
        Path directory = Path.of(argv[0]);
        Path signals = Path.of(argv[1]);
        try (SquadMenuClient remote = new SquadMenuClient(directory.toFile(), argv[2])) {
            remote.begin();
            Files.createFile(signals.resolve("start-remote"));
            await(signals.resolve("remote-in"));
            JSONObject denied = remote.request("list", "", new JSONObject());
            check(!denied.getBoolean("ok") && !denied.has("roster"), "A remote peer received a roster");
            for (String action : new String[]{"map", "inventory"}) {
                JSONObject snapshot = remote.request(action, "", new JSONObject());
                check(!snapshot.getBoolean("ok") && !snapshot.has(action), "A remote peer received " + action);
            }
        }
        try (SquadMenuClient client = new SquadMenuClient(directory.toFile(), argv[3])) {
            client.begin();
            Files.createFile(signals.resolve("start-local"));
            await(signals.resolve("owner-in"));
            int character = Integer.parseInt(Files.readString(signals.resolve("owner-in")));
            check(client.supported(), "Map did not publish its menu capability");
            check(new JSONObject(Files.readString(directory.resolve("capability.json"))).getInt("companion") == 1,
                "Map did not publish its companion capability");
            JSONObject list = success(client.request("list", "", new JSONObject()));
            String context = list.getString("context");
            JSONObject roster = list.getJSONObject("roster");
            check(!context.isEmpty() && roster.getJSONObject("character").getInt("id") == character,
                "The roster was not bound to the signed-in local character");
            check(roster.getJSONArray("slots").length() == 0, "Fixture character started with a mate");
            check(roster.getBoolean("extended") && roster.getJSONArray("tasks").length() > 0, "Missing venture choices");
            checkCompanion(client, context, roster.getJSONObject("character").getString("name"));
            JSONObject recruited = success(client.request("new", context,
                mutation(list).put("name", "Mira").put("job", "WHM").put("level", 12)));
            JSONObject slot = recruited.getJSONObject("roster").getJSONArray("slots").getJSONObject(0);
            check(slot.getInt("slot") == 1 && slot.getString("name").equals("Mira") &&
                slot.getString("mainJob").equals("WHM") && slot.getInt("level") == 12, "Recruitment changed the chosen details");
            JSONObject stale = client.request("new", context, mutation(list).put("name", "Twice").put("job", "WAR"));
            check(!stale.getBoolean("ok"), "Map accepted an obsolete roster revision");
            JSONObject configured = success(client.request("role", context, mutation(recruited).put("slot", 1).put("role", "healer")));
            JSONObject profile = configured.getJSONObject("roster").getJSONArray("slots").getJSONObject(0);
            check(profile.getString("role").equals("healer") && profile.getString("levels").contains("WHM")
                && !profile.getString("gear").isEmpty(), "Extended squad profile did not round-trip");
            JSONObject called = success(client.request("call", context, mutation(configured).put("slot", 1)));
            check(called.getJSONObject("roster").getJSONArray("slots").getJSONObject(0).getString("state").equals("active"),
                "Call did not return an active mate");
            Files.createFile(signals.resolve("called"));
            await(signals.resolve("party-checked"));
            JSONObject dismissed = success(client.request("dismiss", context, mutation(called).put("slot", 1)));
            Files.createFile(signals.resolve("dismissed"));
            await(signals.resolve("zoned"));
            JSONObject oldZone = client.request("call", context, mutation(dismissed).put("slot", 1));
            check(!oldZone.getBoolean("ok"), "An old zone's menu could call a mate");
            check(success(client.request("map", "", new JSONObject())).getJSONObject("map").getInt("zoneId") == 101,
                "Companion retained the previous zone after zoning");
            JSONObject current = success(client.request("list", "", new JSONObject()));
            check(!context.equals(current.getString("context")), "Zoning retained the original menu token");
            check(current.getJSONObject("roster").getJSONArray("slots").length() == 1, "Stale request created a mate");
            check(current.getJSONObject("roster").getJSONArray("slots").getJSONObject(0).getString("state").equals("ready"),
                "The dismissed mate was still active after zoning");
            checkRetry(directory, client, current);
        }
        check(!Files.exists(directory.resolve("session.json")), "Closing the Android client retained its active session");
        try (SquadMenuClient reopened = new SquadMenuClient(directory.toFile(), argv[3])) {
            reopened.begin();
            JSONObject oldLogin = reopened.request("list", "", new JSONObject());
            check(!oldLogin.getBoolean("ok") && !oldLogin.has("roster"), "New launch took over an older signed-in character");
            check(!reopened.request("inventory", "", new JSONObject()).getBoolean("ok"), "New launch read the old bag");
        }
        Files.createFile(signals.resolve("finished"));
    }
}
