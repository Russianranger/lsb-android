// Local Android companion requests run on the map thread with a live player.
#include "handheld_items.h"

#include "common/database.h"
#include "common/logging.h"
#include "common/lua.h"
#include "common/timer.h"
#include "map/entities/char_entity.h"
#include "map/lua/lua_base_entity.h"
#include "map/utils/moduleutils.h"
#include "map/utils/zoneutils.h"
#include "map/zone.h"

#include <nlohmann/json.hpp>
#include <algorithm>
#include <array>
#include <cerrno>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <fcntl.h>
#include <random>
#include <stdexcept>
#include <string>
#include <sys/inotify.h>
#include <sys/stat.h>
#include <unistd.h>

namespace
{
using Json = nlohmann::json;
using namespace std::chrono_literals;
constexpr size_t MaxRequestBytes = 4096;
// Android stops reading a reply at 96 KiB. Leave room for the envelope.
constexpr size_t MaxReplyBytes = 92 * 1024;

enum class Kind
{
    Snapshot, // Answered here without arguments. Never changes anything
    Read,     // Never changes anything, so it keeps the menu context and needs no receipt
    Change,   // Handled once per request, even when the reply is lost
};

struct Action
{
    const char* name;
    Kind        kind;
};

// Every request the companion can make. Anything else is refused by name.
constexpr std::array Actions{
    Action{ "map", Kind::Snapshot }, Action{ "inventory", Kind::Snapshot },
    Action{ "storage", Kind::Read }, Action{ "storage_move", Kind::Change },
    Action{ "list", Kind::Change }, Action{ "new", Kind::Change }, Action{ "call", Kind::Change }, Action{ "dismiss", Kind::Change },
    Action{ "dismiss_all", Kind::Change }, Action{ "job", Kind::Change }, Action{ "sub", Kind::Change }, Action{ "role", Kind::Change },
    Action{ "equip", Kind::Change }, Action{ "unequip", Kind::Change }, Action{ "release", Kind::Change },
    Action{ "venture_start", Kind::Change }, Action{ "venture_claim", Kind::Change },
    Action{ "preset_check", Kind::Read }, Action{ "preset_save", Kind::Change }, Action{ "preset_call", Kind::Change },
    Action{ "preset_rename", Kind::Change }, Action{ "preset_delete", Kind::Change }, Action{ "preset_order", Kind::Change },
    Action{ "tactics", Kind::Read }, Action{ "behave", Kind::Change }, Action{ "rule_edit", Kind::Change },
    Action{ "order", Kind::Change }, Action{ "raise", Kind::Change },
    Action{ "outfit", Kind::Read }, Action{ "outfit_edit", Kind::Change },
    Action{ "guilds", Kind::Read },
};

const Action* findAction(const std::string& name)
{
    const auto found = std::ranges::find_if(Actions, [&](const Action& action) { return name == action.name; });
    return found == Actions.end() ? nullptr : &*found;
}

// Advertised one by one, so an app can keep the controls that an older world
// offers and explain the ones it does not.
const Json& features()
{
    static const Json value{ { "presets", 1 }, { "tactics", 1 }, { "orders", 1 }, { "outfits", 1 }, { "guilds", 1 },
                             { "storage", 1 }, { "moves", 1 }, { "world_rules", 1 } };
    return value;
}

std::string textField(const Json& src, const char* key)
{
    auto it = src.find(key);
    return it != src.end() && it->is_string() ? it->get<std::string>() : "";
}

bool isToken(const std::string& s)
{
    return s.size() == 32 && s.find_first_not_of("0123456789abcdef") == std::string::npos;
}

std::string newToken()
{
    std::random_device rng;
    constexpr char digits[] = "0123456789abcdef";
    std::string result;
    for (int i = 0; i < 4; ++i)
    {
        auto bits = rng();
        for (int j = 0; j < 8; ++j)
        {
            result.push_back(digits[bits & 15]);
            bits >>= 4;
        }
    }
    return result;
}

// The Android producer publishes with rename. Never follow symlinks, read a
// pipe or parse an unbounded document, even if a previous install left junk.
Json readObject(int directory, const char* name)
{
    const int fd = openat(directory, name, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return nullptr;
    struct stat st{};
    std::array<char, MaxRequestBytes + 1> data{};
    ssize_t used = 0;
    if (fstat(fd, &st) == 0 && S_ISREG(st.st_mode) && st.st_size > 0 && st.st_size <= static_cast<off_t>(MaxRequestBytes))
    {
        while (used < static_cast<ssize_t>(data.size()))
        {
            const ssize_t n = read(fd, data.data() + used, data.size() - used);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) break;
            used += n;
        }
    }
    close(fd);
    if (used != st.st_size || used == 0 || used > static_cast<ssize_t>(MaxRequestBytes)) return nullptr;
    // Only flat envelopes, one nested args object and short primitive values are expected.
    bool tooDeep = false;
    auto result = Json::parse(data.begin(), data.begin() + used, [&](int depth, Json::parse_event_t, Json&)
    {
        if (depth > 4) tooDeep = true;
        return !tooDeep;
    }, false);
    return !tooDeep && result.is_object() ? result : Json(nullptr);
}

bool publish(int directory, const char* name, const Json& value)
{
    auto bytes = value.dump();
    constexpr char tmp[] = "map-reply.tmp";
    unlinkat(directory, tmp, 0);
    int fd = openat(directory, tmp, O_CREAT | O_EXCL | O_WRONLY | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) return false;
    size_t used = 0;
    while (used < bytes.size())
    {
        ssize_t n = write(fd, bytes.data() + used, bytes.size() - used);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) break;
        used += static_cast<size_t>(n);
    }
    bool closed = close(fd) == 0;
    if (closed && used == bytes.size() && renameat(directory, tmp, directory, name) == 0) return true;
    unlinkat(directory, tmp, 0);
    return false;
}

// Every argument has one type and one range. Unknown names, nested objects,
// fractions and oversized text are refused before anything reaches Lua.
struct IntegerArgument
{
    const char* name;
    int64_t     lowest;
    int64_t     highest;
};
constexpr std::array IntegerArguments{
    IntegerArgument{ "slot", 0, 99 }, IntegerArgument{ "level", 0, 99 }, IntegerArgument{ "preset", 1, 5 }, IntegerArgument{ "index", 0, 16 },
    IntegerArgument{ "value", 0, 1000 }, IntegerArgument{ "id", 0, 65535 }, IntegerArgument{ "equip", 0, 15 }, IntegerArgument{ "item", 0, 65535 },
    IntegerArgument{ "from", 0, 17 }, IntegerArgument{ "to", 0, 17 }, IntegerArgument{ "quantity", 1, 999999 },
    IntegerArgument{ "arg1", 0, 10000 }, IntegerArgument{ "arg2", 0, 10000 }, IntegerArgument{ "choice", 0, 65535 }, IntegerArgument{ "cooldown", 0, 600 },
};
constexpr std::array TextArguments{ "revision", "name", "job", "role", "task", "page", "setting", "set", "kind", "edit", "stamp", "order",
                                    "target", "cond1", "cond2", "action", "gear" };
constexpr std::array SwitchArguments{ "confirm", "partial", "enabled" };

bool makeArgs(const Json& input, sol::table& args, bool nested = false)
{
    if (!input.is_object() || input.size() > 12) return false;
    for (const auto& [key, value] : input.items())
    {
        if (const auto number = std::ranges::find_if(IntegerArguments, [&](const auto& entry) { return key == entry.name; }); number != IntegerArguments.end())
        {
            if (!value.is_number_integer() || value < number->lowest || value > number->highest) return false;
            args[key] = value.get<int64_t>();
        }
        else if (std::ranges::find_if(TextArguments, [&](const char* name) { return key == name; }) != TextArguments.end())
        {
            if (!value.is_string() || value.get_ref<const std::string&>().size() > 64) return false;
            args[key] = value.get<std::string>();
        }
        else if (std::ranges::find_if(SwitchArguments, [&](const char* name) { return key == name; }) != SwitchArguments.end())
        {
            if (!value.is_boolean()) return false;
            args[key] = value.get<bool>();
        }
        else if (key == "rule" && !nested)
        {
            auto rule = ::lua.create_table();
            if (!makeArgs(value, rule, true)) return false;
            args[key] = rule;
        }
        else return false;
    }
    return true;
}

// Lua has a single table type. Mark our list fields explicitly so an empty
// roster or task list reaches Android as [] as well.
bool isList(const std::string& key)
{
    static constexpr std::array lists{ "slots", "jobs", "tasks", "presets", "members", "missing", "leaving", "settings", "choices", "rules", "starters", "targets",
                                       "conditions", "deeds", "statuses", "elements", "percents", "tps", "skills", "spells", "abilities", "sets", "pieces",
                                       "candidates", "reasons", "guilds", "ventures", "offers" };
    return std::ranges::find_if(lists, [&](const char* name) { return key == name; }) != lists.end();
}

Json toJson(const sol::object& object, const std::string& key = "", int depth = 0)
{
    if (depth > 7) throw std::runtime_error("Unexpected squad menu response");
    switch (object.get_type())
    {
        case sol::type::string: return object.as<std::string>();
        case sol::type::boolean: return object.as<bool>();
        case sol::type::number:
        {
            const double number = object.as<double>();
            if (!std::isfinite(number)) throw std::runtime_error("Unexpected squad menu response");
            return number == std::floor(number) && std::abs(number) < 9.0e15 ? Json(static_cast<int64_t>(number)) : Json(number);
        }
        case sol::type::table:
        {
            auto t = object.as<sol::table>();
            if (isList(key))
            {
                auto array = Json::array();
                for (size_t i = 1; i <= t.size(); ++i) array.push_back(toJson(t.get<sol::object>(i), "", depth + 1));
                return array;
            }
            auto out = Json::object();
            for (const auto& [k, v] : t)
            {
                auto field = k.as<std::string>();
                out[field] = toJson(v, field, depth + 1);
            }
            return out;
        }
        default: throw std::runtime_error("Unexpected squad menu response");
    }
}

bool isLiveLocalPlayer(CCharEntity* player)
{
    if (!player || !player->loc.zone || player->requestedZoneChange || player->isLinkDead) return false;
    const auto* live = player->PSession;
    return live && live->PChar.get() == player && live->charID == player->id && live->accountID != 0 &&
        !live->shuttingDown && !live->forceLinkDead && (ntohl(live->client_ipp.getIP()) >> 24) == 127;
}

// Read the live map entity on its own thread. No inventory SQL, roster lookup
// or background scan is needed while a player is moving around the zone.
Json mapSnapshot(const CCharEntity& player)
{
    return { { "character", player.getName() }, { "zoneId", static_cast<uint16>(player.getZone()) },
             { "zone", player.loc.zone->getName() }, { "x", player.GetXPos() }, { "y", player.GetYPos() },
             { "z", player.GetZPos() }, { "rotation", player.GetRotPos() } };
}

Json inventorySnapshot(const CCharEntity& player)
{
    const auto* bag = player.getStorage(LOC_INVENTORY);
    if (!bag) throw std::runtime_error("Inventory unavailable");
    const auto* currency = bag->GetItem(0);
    const auto gil = currency && currency->isType(ITEM_CURRENCY) ? currency->getQuantity() : 0;
    std::array<bool, MAX_CONTAINER_SIZE + 1> equipped{};
    for (uint8 index = 0; index < EquipSlotCount; ++index)
    {
        if (auto loc = player.equipLocation(index); loc && loc->Container == LOC_INVENTORY && loc->Slot < equipped.size())
            equipped[loc->Slot] = true;
    }
    auto items = Json::array();
    const auto capacity = bag->GetSize(); // Real inventory slots start at 1. Slot 0 is gil.
    for (uint8 slot = 1; slot <= capacity; ++slot)
    {
        const auto* item = bag->GetItem(slot);
        if (!item) continue;
        auto name = item->getName();
        std::replace(name.begin(), name.end(), '_', ' ');
        items.push_back({ { "slot", slot }, { "id", item->getID() }, { "name", name },
                          { "quantity", item->getQuantity() }, { "equipped", equipped.at(slot) } });
    }
    return { { "character", player.getName() }, { "capacity", capacity }, { "gil", gil }, { "items", std::move(items) } };
}

int64_t unixNow()
{
    return std::chrono::system_clock::to_time_t(std::chrono::system_clock::now());
}

struct Receipt
{
    Json request;
    Json response;
    int64_t expires;
};

class HandheldMenu final : public CPPModule
{
public:
    void OnInit() override
    {
        const char* overrideDir = std::getenv("XI_HANDHELD_MENU_DIR");
        const char* path = overrideDir ? overrideDir : "/server-run/squad-ui";
        // Unmanaged upstream and test servers usually have no /server-run.
        if (mkdir(path, 0700) != 0 && errno != EEXIST) return;
        directory_ = open(path, O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC | O_RDONLY);
        if (directory_ < 0) return;
        unlinkat(directory_, "request.json", 0);
        unlinkat(directory_, "response.json", 0);
        unlinkat(directory_, "handling.json", 0);
        watcher_ = inotify_init1(IN_NONBLOCK | IN_CLOEXEC);
        if (watcher_ >= 0 && inotify_add_watch(watcher_, path, IN_MOVED_TO) < 0)
        {
            close(watcher_);
            watcher_ = -1;
        }
        publish(directory_, "capability.json", { { "protocol", 1 }, { "companion", 1 }, { "pid", getpid() }, { "features", features() } });
    }

    void OnZoneTick(CZone*) override { pump(); }
    void OnTimeServerTick() override { pump(); }
    void OnCharZoneOut(CCharEntity* player) override { invalidate(player); }
    void OnCharZoneIn(CCharEntity* player) override
    {
        invalidate(player);
        // A fresh launch cannot adopt a previously connected character, even if
        // it supplied the same account. Only a new authenticated login may bind
        // the launch file. Normal zone changes retain that original binding.
        if (directory_ < 0 || player->arrivedByZoning) return;
        if (owner_ == player->id) owner_ = 0;
        if (!isLiveLocalPlayer(player)) return;
        auto session = readObject(directory_, "session.json");
        auto nonce = textField(session, "session");
        auto login = textField(session, "account");
        if (!isToken(nonce) || login.empty() || login.size() > 16) return;
        const auto rows = db::preparedStmt(
            "SELECT a.id FROM accounts a JOIN accounts_sessions s ON s.accid=a.id "
            "JOIN chars c ON c.charid=s.charid AND c.accid=a.id "
            "WHERE a.login=? AND a.id=? AND s.charid=? LIMIT 1", login, player->PSession->accountID, player->id);
        if (!rows || !rows->next()) return;
        launch_ = std::move(nonce);
        login_ = std::move(login);
        owner_ = player->id;
        accountId_ = player->PSession->accountID;
        context_.clear();
    }

private:
    void invalidate(CCharEntity* player)
    {
        if (player->id == owner_) context_.clear();
    }

    bool pending()
    {
        bool found = false;
        if (watcher_ < 0) return true; // A PRoot/kernel without watches probes at most once per second.
        alignas(inotify_event) std::array<char, 4096> events;
        ssize_t count = read(watcher_, events.data(), events.size());
        for (ssize_t i = 0; i + static_cast<ssize_t>(sizeof(inotify_event)) <= count;)
        {
            auto* ev = reinterpret_cast<const inotify_event*>(events.data() + i);
            if ((ev->mask & IN_Q_OVERFLOW) || (ev->len && std::strcmp(ev->name, "request.json") == 0)) found = true;
            if ((ev->mask & IN_Q_OVERFLOW) || (ev->len && std::strcmp(ev->name, "rules.json") == 0)) rulesChanged_ = true;
            i += static_cast<ssize_t>(sizeof(inotify_event) + ev->len);
        }
        return found;
    }

    // The manager saved new world rules. Rules that apply at once are read again
    // here. The others wait for the moment named beside them in the app.
    void refreshRules()
    {
        if (watcher_ < 0)
        {
            // Without watches, a changed file is found by its time.
            struct stat st{};
            if (fstatat(directory_, "rules.json", &st, AT_SYMLINK_NOFOLLOW) != 0 || st.st_mtime == rulesTime_) return;
            rulesTime_ = st.st_mtime;
        }
        else if (!rulesChanged_) return;
        rulesChanged_ = false;
        const sol::protected_function reload = ::lua["xi"]["handheldSolo"]["reloadRules"];
        if (!reload.valid()) return;
        if (const auto result = reload(); !result.valid())
        {
            const sol::error error = result;
            ShowWarningFmt("World rules were not reloaded: {}", error.what());
        }
    }

    void pump()
    {
        if (directory_ < 0) return;
        auto now = timer::now();
        if (now < nextPoll_) return;
        nextPoll_ = now + (watcher_ >= 0 ? 250ms : 1000ms);
        const bool asked = pending();
        refreshRules();
        if (!asked || renameat(directory_, "request.json", directory_, "handling.json") != 0) return;
        auto q = readObject(directory_, "handling.json");
        unlinkat(directory_, "handling.json", 0);
        if (!q.is_object()) return;
        const auto id = textField(q, "id");
        const auto session = textField(q, "session");
        if (!isToken(id) || !isToken(session)) return;
        Json reply{ { "id", id }, { "session", session }, { "context", "" }, { "ok", false } };
        bool started = false;
        try
        {
            dispatch(q, reply, started);
        }
        catch (const std::exception&)
        {
            // The action could already have completed in Lua. Cache this answer
            // as well so a lost reply never calls the gameplay operation again.
            reply["ok"] = false;
            reply["message"] = "The map could not return a squad result. Refresh the roster.";
        }
        if (started)
        {
            receipts_.push_back({q, reply, q["expires"].get<int64_t>()});
        }
        if (reply.dump().size() > MaxReplyBytes)
        {
            // Never cut a document in half. The action itself already happened.
            for (const char* field : { "data", "storage", "changed" }) reply.erase(field);
            if (!started) reply["ok"] = false;
            reply["message"] = "This list is too long to show here. Use the in-game menu.";
        }
        publish(directory_, "response.json", reply);
    }

    void dispatch(const Json& q, Json& reply, bool& started)
    {
        const auto now = unixNow();
        auto expiry = q.find("expires");
        if (expiry == q.end() || !expiry->is_number_integer() || *expiry <= now || *expiry > now + 12)
        {
            reply["message"] = "This squad request expired. Refresh the roster.";
            return;
        }
        auto session = readObject(directory_, "session.json");
        const auto launch = textField(session, "session");
        if (launch.empty() || launch != textField(q, "session"))
        {
            reply["message"] = "This game session has ended. Reopen Squad in the active local game.";
            return;
        }
        auto* player = owner_ != 0 && launch_ == launch && login_ == textField(session, "account")
            ? zoneutils::GetChar(owner_) : nullptr;
        if (!isLiveLocalPlayer(player) || player->PSession->accountID != accountId_)
        {
            reply["message"] = "Enter a zone with the signed-in local character, then refresh.";
            return;
        }
        const auto context = textField(q, "context");
        const auto action = textField(q, "action");
        const auto id = textField(q, "id");
        std::erase_if(receipts_, [&](const Receipt& receipt) { return receipt.expires <= now; });
        for (const auto& receipt : receipts_)
        {
            if (textField(receipt.request, "id") != id || textField(receipt.request, "session") != launch) continue;
            if (receipt.request == q && !context_.empty() && textField(receipt.response, "context") == context_)
                reply = receipt.response;
            else
                reply["message"] = "This squad request is stale. Refresh the roster.";
            return;
        }
        const auto* known = findAction(action);
        if (!known)
        {
            reply["message"] = "This version cannot perform that squad action.";
            return;
        }
        const bool snapshot = known->kind == Kind::Snapshot;
        const bool reads    = snapshot || known->kind == Kind::Read;
        if (!((action == "list" || reads) && context.empty()) && (context_.empty() || context != context_))
        {
            reply["message"] = "Your character, zone or menu changed. Refresh Squad.";
            return;
        }
        auto arg = q.find("args");
        if (arg == q.end() || !arg->is_object() || (snapshot && !arg->empty()))
        {
            reply["message"] = "The squad request contains invalid arguments.";
            return;
        }
        // The app may end/switch the game while this explicit request is resolving.
        if (unixNow() >= expiry->get<int64_t>() || readObject(directory_, "session.json") != session)
        {
            reply["message"] = "The local game session changed. Reopen Squad.";
            return;
        }
        // Read-only screens must not rotate the squad context or cache a stale
        // bag/position in the mutation replay queue.
        if (snapshot)
        {
            reply[action] = action == "map" ? mapSnapshot(*player) : inventorySnapshot(*player);
            reply["ok"] = true;
            reply["message"] = "";
            return;
        }
        auto args = ::lua.create_table();
        if (!makeArgs(*arg, args))
        {
            reply["message"] = "The squad request contains invalid arguments.";
            return;
        }
        // The game menu and the companion may both be open for this owner.
        // Character changes and zone transitions invalidate their shared token.
        if ((action == "list" || reads) && context_.empty()) context_ = newToken();
        reply["context"] = context_;
        if (action == "storage")
        {
            Json storage{ { "character", player->getName() }, { "gil", inventorySnapshot(*player)["gil"] }, { "containers", handheld::storageList(*player) } };
            if (arg->contains("from"))
            {
                storage["container"] = handheld::storageItems(*player, args.get<int>("from"));
                if (storage["container"].is_null())
                {
                    reply["message"] = "Choose a listed container.";
                    return;
                }
            }
            if (const auto text = args.get_or<std::string>("name", ""); !text.empty()) storage["results"] = handheld::storageSearch(*player, text);
            reply["storage"] = std::move(storage);
            reply["ok"] = true;
            reply["message"] = "";
            return;
        }
        if (!reads)
        {
            // At most 4 requests/sec and a 12-second maximum lease: 64 receipts cover
            // the entire replay window without evicting an unexpired mutation.
            if (receipts_.size() >= 64)
            {
                reply["message"] = "Squad is busy. Refresh in a moment.";
                return;
            }
            started = true;
        }
        if (action == "storage_move")
        {
            const handheld::ItemMove move{ args.get_or("from", -1), args.get_or("slot", 0), args.get_or("item", 0), args.get_or<std::string>("stamp", ""),
                                           args.get_or<uint32>("quantity", 0), args.get_or("to", -1) };
            const auto result = handheld::moveItem(*player, move);
            for (const auto& [key, value] : result.items()) reply[key] = value;
            return;
        }
        sol::protected_function menu = ::lua["xi"]["handheldSquad"]["menuRequest"];
        auto result = menu(CLuaBaseEntity(player), action, args);
        if (!result.valid())
        {
            const sol::error error = result;
            ShowWarningFmt("Companion action {} failed: {}", action, error.what());
            throw std::runtime_error("Menu unavailable");
        }
        auto body = toJson(result.get<sol::object>());
        reply["ok"] = body.at("ok").get<bool>();
        reply["message"] = body.at("message").get<std::string>();
        for (const char* field : { "roster", "data" })
        {
            if (body.contains(field)) reply[field] = body[field];
        }
    }

    int directory_ = -1;
    int watcher_ = -1;
    timer::time_point nextPoll_{};
    uint32 owner_ = 0;
    uint32 accountId_ = 0;
    std::string login_;
    std::string launch_;
    std::string context_;
    std::deque<Receipt> receipts_;
    bool rulesChanged_ = false;
    time_t rulesTime_ = 0;
};
}
REGISTER_CPP_MODULE(HandheldMenu);
