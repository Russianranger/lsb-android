package io.github.russianranger.lsb;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import org.json.JSONArray;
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

    private static JSONObject entry(JSONArray list, String key, Object value) throws Exception {
        for (int i = 0; i < list.length(); i++) {
            if (String.valueOf(value).equals(String.valueOf(list.getJSONObject(i).get(key)))) return list.getJSONObject(i);
        }
        return null;
    }

    private static JSONObject box(SquadMenuClient client, int id) throws Exception {
        return success(client.request("storage", "", new JSONObject().put("from", id))).getJSONObject("storage").getJSONObject("container");
    }

    private static int count(JSONObject box, int item) throws Exception {
        int total = 0;
        JSONArray items = box.getJSONArray("items");
        for (int i = 0; i < items.length(); i++) if (items.getJSONObject(i).getInt("id") == item) total += items.getJSONObject(i).getInt("quantity");
        return total;
    }

    private static JSONObject move(JSONObject item, int from, int to, int quantity) throws Exception {
        return new JSONObject().put("from", from).put("slot", item.getInt("slot")).put("item", item.getInt("id"))
            .put("stamp", item.getString("stamp")).put("quantity", quantity).put("to", to);
    }

    /** Moves use the game's own transactions. Nothing may appear, vanish or be moved twice. */
    private static void checkStorage(Path directory, SquadMenuClient client, JSONObject list) throws Exception {
        final int bag = 0, sack = 6, box = 7, safe = 1, wardrobe = 8, crystal = 4096, cap = 12440;
        String context = list.getString("context");
        JSONObject storage = success(client.request("storage", "", new JSONObject())).getJSONObject("storage");
        JSONArray containers = storage.getJSONArray("containers");
        check(storage.getInt("gil") == 3456 && entry(containers, "id", bag).getBoolean("open") && entry(containers, "id", box).getBoolean("open"),
            "Carried containers were not offered");
        JSONObject home = entry(containers, "id", safe);
        check(home == null || !home.getBoolean("open") && !home.getString("reason").isEmpty(), "A Mog Safe was open in the field");
        check(client.request("storage", "", new JSONObject().put("from", 3)).optJSONObject("storage") == null, "Temporary items were listed");

        JSONArray found = success(client.request("storage", "", new JSONObject().put("name", "CRYSTAL"))).getJSONObject("storage").getJSONArray("results");
        check(found.length() == 1 && found.getJSONObject(0).getInt("container") == bag && found.getJSONObject(0).getInt("id") == crystal, "Search missed the stack");

        JSONObject stack = entry(box(client, bag).getJSONArray("items"), "id", crystal);
        int carried = count(box(client, bag), crystal);
        check(carried == 3 && count(box(client, box), crystal) == 0, "Unexpected crystal fixture");
        JSONObject q = new JSONObject().put("session", list.getString("session")).put("context", context)
            .put("id", UUID.randomUUID().toString().replace("-", "")).put("action", "storage_move")
            .put("expires", System.currentTimeMillis() / 1000 + 8).put("args", move(stack, bag, box, 1));
        check(success(replay(directory, q)).getInt("moved") == 1, "The split was not confirmed");
        check(success(replay(directory, q)).getInt("moved") == 1, "A lost reply was not answered again");
        check(count(box(client, bag), crystal) == 2 && count(box(client, box), crystal) == 1, "A repeated tap moved twice");

        JSONObject stale = client.request("storage_move", context, move(stack, bag, box, 1));
        check(!stale.getBoolean("ok") && stale.getInt("moved") == 0, "An old stack was accepted: " + stale.getString("message"));
        stack = entry(box(client, bag).getJSONArray("items"), "id", crystal);
        check(!client.request("storage_move", context, move(stack, bag, safe, 1)).getBoolean("ok"), "Moved into a closed container");
        check(!client.request("storage_move", context, move(stack, bag, wardrobe, 1)).getBoolean("ok"), "Put a crystal into a wardrobe");
        check(!client.request("storage_move", context, move(stack, bag, box, 9)).getBoolean("ok"), "Moved more than the stack holds");
        check(!client.request("storage_move", context, move(stack, bag, bag, 1)).getBoolean("ok"), "Moved an item onto itself");
        check(!client.request("storage_move", "", move(stack, bag, box, 1)).getBoolean("ok"), "Moved without the current zone's token");
        JSONObject merged = success(client.request("storage_move", context, move(stack, bag, box, 2)));
        JSONObject target = merged.getJSONArray("changed").getJSONObject(1);
        check(merged.getInt("moved") == 2 && count(target, crystal) == 3 && entry(target.getJSONArray("items"), "id", crystal).getInt("quantity") == 3,
            "A matching stack was not filled");
        check(count(box(client, bag), crystal) == 0, "A moved stack stayed behind");
        stack = entry(box(client, box).getJSONArray("items"), "id", crystal);
        success(client.request("storage_move", context, move(stack, box, bag, 3)));

        // Two caps with the same ID. One is signed. Each keeps its own identity.
        JSONArray items = box(client, bag).getJSONArray("items");
        JSONObject signed = null, plain = null, worn = null;
        for (int i = 0; i < items.length(); i++) {
            JSONObject item = items.getJSONObject(i);
            if (item.getInt("id") == cap) { if (item.getString("note").contains("Signed")) signed = item; else plain = item; }
            if (item.getBoolean("equipped")) worn = item;
        }
        check(signed != null && plain != null && !signed.getString("stamp").equals(plain.getString("stamp")), "Two items of one kind look the same");
        check(worn != null && !client.request("storage_move", context, move(worn, bag, wardrobe, 1)).getBoolean("ok"), "Moved worn equipment");
        success(client.request("storage_move", context, move(signed, bag, wardrobe, 1)));
        JSONObject kept = entry(box(client, wardrobe).getJSONArray("items"), "id", cap);
        check(kept != null && kept.getString("note").equals(signed.getString("note")), "The signature did not travel with the item");
        check(count(box(client, bag), cap) == 1, "The other cap moved as well");

        // The sack has one slot. A full destination refuses without taking anything.
        success(client.request("storage_move", context, move(plain, bag, sack, 1)));
        check(count(box(client, sack), cap) == 1 && count(box(client, bag), cap) == 0, "The plain cap got lost");
        stack = entry(box(client, bag).getJSONArray("items"), "id", crystal);
        for (int part : new int[]{1, 3}) {
            JSONObject full = client.request("storage_move", context, move(stack, bag, sack, part));
            check(!full.getBoolean("ok") && full.getInt("moved") == 0
                && full.getString("message").contains(part == 3 ? "is full" : "needs one free slot"), "Moved into a full container: " + full);
        }
        check(count(box(client, bag), crystal) == 3 && count(box(client, sack), crystal) == 0, "A refused move changed a stack");
        success(client.request("storage_move", context, move(entry(box(client, sack).getJSONArray("items"), "id", cap), sack, bag, 1)));
        check(count(box(client, bag), cap) == 1 && count(box(client, sack), cap) == 0, "The plain cap did not come back");
    }

    private static void checkPlans(SquadMenuClient client, JSONObject current) throws Exception {
        String context = current.getString("context");
        for (String page : new String[]{"behaviour", "rules", "vocabulary"}) {
            JSONObject data = success(client.request("tactics", context, new JSONObject().put("slot", 1).put("page", page))).getJSONObject("data");
            check(data.getString("page").equals(page), "Wrong tactics page");
        }
        JSONObject words = client.request("tactics", context, new JSONObject().put("slot", 1).put("page", "vocabulary")).getJSONObject("data");
        check(words.getJSONArray("conditions").length() > 10 && words.getJSONArray("spells").length() > 0 && words.getJSONArray("skills").length() == 0,
            "The editor lists are incomplete before a call");
        JSONObject rule = new JSONObject().put("enabled", true).put("target", "party").put("cond1", "hp_below").put("arg1", 60)
            .put("cond2", "").put("arg2", 0).put("action", "cure").put("choice", 0).put("cooldown", 3).put("gear", "");
        JSONObject edit = mutation(current).put("slot", 1).put("edit", "add").put("rule", rule);
        JSONObject saved = success(client.request("rule_edit", context, edit));
        check(saved.getJSONObject("data").getJSONArray("rules").getJSONObject(0).getString("target").equals("party"), "A nested rule did not round-trip");
        JSONObject bad = mutation(saved).put("slot", 1).put("edit", "add").put("rule", new JSONObject(rule.toString()).put("rule", rule));
        check(!client.request("rule_edit", context, bad).getBoolean("ok"), "Map accepted a rule inside a rule");
        check(!client.request("behave", context, mutation(saved).put("slot", 1).put("setting", "join").put("value", 1.5)).getBoolean("ok"), "Map accepted a fraction");
        check(!client.request("behave", context, mutation(saved).put("slot", 1).put("script", "os.exit()")).getBoolean("ok"), "Map accepted an unknown argument");
        JSONObject outfit = success(client.request("outfit", context, new JSONObject().put("slot", 1).put("set", "combat"))).getJSONObject("data");
        check(outfit.getJSONArray("pieces").length() == 16 && outfit.getJSONArray("sets").length() == 5, "Incomplete outfit page");
        JSONObject guilds = success(client.request("guilds", "", new JSONObject())).getJSONObject("data");
        check(guilds.getJSONArray("guilds").length() == 9 && guilds.getJSONArray("ventures").length() == 0, "Incomplete guild page");
        check(success(client.request("list", context, new JSONObject())).getJSONObject("roster").getJSONArray("presets").length() == 0,
            "An empty preset list did not stay a list");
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
            for (String feature : new String[]{"presets", "tactics", "orders", "outfits", "guilds", "storage", "moves", "world_rules"}) {
                check(client.features().optInt(feature) > 0, "Map did not advertise " + feature);
            }
            JSONObject list = success(client.request("list", "", new JSONObject()));
            String context = list.getString("context");
            JSONObject roster = list.getJSONObject("roster");
            check(!context.isEmpty() && roster.getJSONObject("character").getInt("id") == character,
                "The roster was not bound to the signed-in local character");
            check(roster.getJSONArray("slots").length() == 0, "Fixture character started with a mate");
            check(roster.getBoolean("extended") && roster.getJSONArray("tasks").length() > 0, "Missing venture choices");
            checkCompanion(client, context, roster.getJSONObject("character").getString("name"));
            checkStorage(directory, client, list);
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
            checkPlans(client, configured);
            // The supervisor publishes saved world rules by renaming a file into place.
            Path rules = Files.createTempFile(directory, "rules-", ".new");
            Files.writeString(rules, "{}");
            Files.move(rules, directory.resolve("rules.json"), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
            await(signals.resolve("rules-read"));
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
