// SPDX-License-Identifier: GPL-3.0-or-later
// Saved state of local Pankration.
//
// Lua runs the matches and decides what they are worth. Everything that pays,
// charges or changes a monster happens here in one database transaction, so a crash
// leaves either the old state or the new one. The states of a match only move
// forward, which makes every step safe to repeat.
#include "common/database.h"
#include "common/lua.h"
#include "map/entities/char_entity.h"
#include "map/item_container.h"
#include "map/items/exdata/soul_reflector.h"
#include "map/items/item_usable.h"
#include "map/items/transactions/item_claim.h"
#include "map/lua/lua_base_entity.h"
#include "map/lua/luautils.h"
#include "map/packets/s2c/0x020_item_attr.h"
#include "map/utils/moduleutils.h"
#include "map/zone.h"

#include <memory>
#include <stdexcept>
#include <string>

namespace
{
constexpr uint16 OfficialReflector = 2500;
constexpr uint32 JettonLimit       = 100000000;
constexpr uint32 KeptMatches       = 50;
constexpr uint32 WeekMatches       = 10; // of a week that count in the competition

using Monster = Exdata::SoulReflector;

void require(bool ok, const char* message)
{
    if (!ok)
    {
        throw std::runtime_error(message);
    }
}

CCharEntity* character(CLuaBaseEntity* entity)
{
    return entity ? dynamic_cast<CCharEntity*>(entity->GetBaseEntity()) : nullptr;
}

struct Held
{
    CItem* item = nullptr;
    uint8  slot = 0;

    auto monster() const -> Monster
    {
        return item->exdata<Monster>();
    }
};

// The monster its trainer carries. The item is Rare, so there is at most one.
Held reflector(const CCharEntity& player)
{
    const auto* bag = player.getStorage(LOC_INVENTORY);
    for (uint8 slot = 1; slot <= bag->GetSize(); ++slot)
    {
        auto* item = bag->GetItem(slot);
        if (item && item->getID() == OfficialReflector && item->exdata<Monster>().PoolId != 0)
        {
            return { item, slot };
        }
    }
    return {};
}

bool same(const Monster& a, const Monster& b)
{
    return std::memcmp(&a, &b, sizeof(Monster)) == 0;
}

// Saves changed item data. The caller controls the transaction and calls show() after it.
template <typename T>
void store(const CCharEntity& player, const Held& held, T& data)
{
    require(static_cast<bool>(db::preparedStmt("UPDATE char_inventory SET extra=? WHERE charid=? AND location=? AND slot=? AND itemId=? LIMIT 1",
                                               data, player.id, static_cast<uint8>(LOC_INVENTORY), held.slot, held.item->getID())),
            "Could not save the item");
}

template <typename T>
void show(CCharEntity& player, const Held& held, const T& data)
{
    held.item->exdata<T>() = data;
    held.item->setDirty(false);
    player.pushPacket<GP_SERV_COMMAND_ITEM_ATTR>(held.item, LOC_INVENTORY, held.slot);
}

void payJettons(uint32 owner, uint32 amount)
{
    const auto points = db::preparedStmt("SELECT jetton FROM char_points WHERE charid=? FOR UPDATE", owner);
    require(points && points->next(), "Could not read the jettons");
    require(static_cast<bool>(db::preparedStmt("UPDATE char_points SET jetton=LEAST(jetton+?,?) WHERE charid=?", amount, JettonLimit, owner)),
            "Could not pay the jettons");
}

// The open match, or nil. A character has at most one.
sol::object openMatch(uint32 owner)
{
    const auto row = db::preparedStmt("SELECT id,state,ladder,cage,trainer,monster,own_level,foe_level,outcome,exp,jettons,discipline,temper,aggression "
                                      "FROM handheld_pit_matches WHERE charid=? AND live=1", owner);
    require(static_cast<bool>(row), "The Pit's matches are unavailable");
    if (!row->next())
    {
        return sol::lua_nil;
    }
    Monster monster{};
    db::extractFromBlob(row, "monster", monster);
    auto data = ::lua.create_table();
    monster.toTable(data);
    auto out          = ::lua.create_table();
    out["id"]         = row->get<uint32>("id");
    out["state"]      = row->get<std::string>("state");
    out["ladder"]     = row->get<uint8>("ladder");
    out["cage"]       = row->get<uint8>("cage");
    out["trainer"]    = row->get<uint8>("trainer");
    out["monster"]    = data;
    out["own"]        = row->get<uint8>("own_level");
    out["foe"]        = row->get<uint8>("foe_level");
    out["outcome"]    = row->get<std::string>("outcome");
    out["exp"]        = row->get<uint16>("exp");
    out["jettons"]    = row->get<uint32>("jettons");
    out["discipline"] = row->get<int8>("discipline");
    out["temper"]     = row->get<int8>("temper");
    out["aggression"] = row->get<int8>("aggression");
    return sol::make_object(::lua, out);
}

std::string book(CLuaBaseEntity* entity, uint8 ladder, uint8 cage, uint8 trainer, uint8 own, uint8 foe)
{
    auto* player = character(entity);
    if (!player || ladder > 4 || cage < 1 || cage > 4 || trainer < 1 || own < 1 || foe < 1)
    {
        return "retry";
    }
    const auto held = reflector(*player);
    if (!held.item)
    {
        return "monster";
    }
    auto        monster = held.monster();
    std::string outcome = "open";
    const bool  saved   = db::transaction([&]()
    {
        // The unique key on the open match decides, even if two requests arrive together.
        const auto added = db::preparedStmt("INSERT IGNORE INTO handheld_pit_matches (charid,ladder,cage,trainer,monster,own_level,foe_level,booked_at) "
                                            "VALUES (?,?,?,?,?,?,?,UNIX_TIMESTAMP())", player->id, ladder, cage, trainer, monster, own, foe);
        require(static_cast<bool>(added), "Could not book a match");
        if (added->rowsAffected() != 1)
        {
            return;
        }
        const auto old = db::preparedStmt("SELECT id FROM handheld_pit_matches WHERE charid=? AND live IS NULL ORDER BY id DESC LIMIT 1 OFFSET ?", player->id, KeptMatches);
        if (old && old->next())
        {
            db::preparedStmt("DELETE FROM handheld_pit_matches WHERE charid=? AND live IS NULL AND id<=?", player->id, old->get<uint32>("id"));
        }
        outcome = "booked";
    });
    return saved ? outcome : "retry";
}

std::string start(CLuaBaseEntity* entity, uint32 id)
{
    auto* player = character(entity);
    if (!player)
    {
        return "missing";
    }
    const auto row = db::preparedStmt("SELECT monster FROM handheld_pit_matches WHERE id=? AND charid=? AND state='booked'", id, player->id);
    if (!row || !row->next())
    {
        return "missing";
    }
    Monster monster{};
    db::extractFromBlob(row, "monster", monster);
    const auto held = reflector(*player);
    if (!held.item || !same(held.monster(), monster))
    {
        return "monster";
    }
    const auto started = db::preparedStmt("UPDATE handheld_pit_matches SET state='running',started_at=UNIX_TIMESTAMP() WHERE id=? AND charid=? AND state='booked'", id, player->id);
    return started && started->rowsAffected() == 1 ? "started" : "missing";
}

// A match that was cancelled or cut short. A decided one stays until it is paid.
bool release(uint32 owner, uint32 id)
{
    const auto done = db::preparedStmt("UPDATE handheld_pit_matches SET state='void',live=NULL,closed_at=UNIX_TIMESTAMP() "
                                       "WHERE id=? AND charid=? AND state IN ('booked','running')", id, owner);
    return done && done->rowsAffected() == 1;
}

// Saves the result, the standings and any prize together, exactly once.
bool decide(uint32 owner, uint32 id, const sol::table& result)
{
    const auto outcome = result.get_or<std::string>("outcome", "");
    const bool win     = outcome == "win";
    const bool loss    = outcome == "loss" || outcome == "forfeit";
    const bool unpaid  = outcome == "forfeit";
    if (!win && !loss && outcome != "draw")
    {
        return false;
    }
    return db::transaction([&]()
    {
        const auto match = db::preparedStmt("SELECT ladder FROM handheld_pit_matches WHERE id=? AND charid=? AND state='running' FOR UPDATE", id, owner);
        require(match && match->next(), "This match is not running");
        const uint8  ladder = match->get<uint8>("ladder");
        const uint32 week   = result.get_or("week", 0U);
        const auto   done   = db::preparedStmt("UPDATE handheld_pit_matches SET state=?,live=IF(?,NULL,1),outcome=?,exp=?,jettons=?,discipline=?,temper=?,aggression=?,week=?, "
                                               "decided_at=UNIX_TIMESTAMP(),closed_at=IF(?,UNIX_TIMESTAMP(),0) WHERE id=?",
                                               unpaid ? "paid" : "decided", unpaid ? 1 : 0, outcome, result.get_or("exp", 0), result.get_or("jettons", 0U),
                                               result.get_or("discipline", 0), result.get_or("temper", 0), result.get_or("aggression", 0), week, unpaid ? 1 : 0, id);
        require(done && done->rowsAffected() == 1, "Could not save the result");
        // beaten only moves up by the one trainer who was passed.
        require(static_cast<bool>(db::preparedStmt("INSERT INTO handheld_pit_records (charid,ladder,beaten,wins,draws,losses) VALUES (?,?,?,?,?,?) "
                                                   "ON DUPLICATE KEY UPDATE beaten=GREATEST(beaten,VALUES(beaten)),wins=wins+VALUES(wins),draws=draws+VALUES(draws),losses=losses+VALUES(losses)",
                                                   owner, ladder, result.get_or("beaten", 0), win ? 1 : 0, outcome == "draw" ? 1 : 0, loss ? 1 : 0)),
                "Could not save the record");
        require(static_cast<bool>(db::preparedStmt("INSERT INTO handheld_pit_weeks (charid,week,matches,points) VALUES (?,?,1,?) "
                                                   "ON DUPLICATE KEY UPDATE points=points+IF(matches<?,VALUES(points),0),matches=matches+1",
                                                   owner, week, result.get_or("points", 0), WeekMatches)),
                "Could not save the week");
        if (const auto source = result.get_or<std::string>("source", ""); !source.empty())
        {
            require(static_cast<bool>(db::preparedStmt("INSERT IGNORE INTO handheld_pit_rewards (charid,source,jettons,title) VALUES (?,?,?,?)",
                                                       owner, source, result.get_or("reward", 0U), result.get_or("title", 0))),
                    "Could not save the prize");
        }
    });
}

// Pays a decided match once: experience into the same monster and jettons to its
// trainer. Without the monster's new data only the jettons are paid.
std::string collect(CLuaBaseEntity* entity, uint32 id, const sol::object& after)
{
    auto* player = character(entity);
    if (!player)
    {
        return "missing";
    }
    const bool  grows   = after.is<sol::table>();
    const auto  held    = grows ? reflector(*player) : Held{};
    Monster     data    = held.item ? held.monster() : Monster{};
    std::string outcome = "missing";
    const bool  saved   = db::transaction([&]()
    {
        const auto row = db::preparedStmt("SELECT monster,jettons FROM handheld_pit_matches WHERE id=? AND charid=? AND state='decided' FOR UPDATE", id, player->id);
        require(static_cast<bool>(row), "Could not read the result");
        if (!row->next())
        {
            return;
        }
        if (grows)
        {
            Monster registered{};
            db::extractFromBlob(row, "monster", registered);
            if (!held.item || !same(data, registered))
            {
                outcome = "monster";
                return;
            }
            data.fromTable(after.as<sol::table>());
            store(*player, held, data);
        }
        payJettons(player->id, row->get<uint32>("jettons"));
        const auto done = db::preparedStmt("UPDATE handheld_pit_matches SET state='paid',live=NULL,closed_at=UNIX_TIMESTAMP() WHERE id=? AND state='decided'", id);
        require(done && done->rowsAffected() == 1, "Could not close the match");
        outcome = "paid";
    });
    if (!saved)
    {
        return "retry";
    }
    if (outcome == "paid" && grows)
    {
        show(*player, held, data);
    }
    return outcome;
}

sol::table records(uint32 owner)
{
    auto       out  = ::lua.create_table();
    const auto rows = db::preparedStmt("SELECT ladder,beaten,wins,draws,losses FROM handheld_pit_records WHERE charid=?", owner);
    require(static_cast<bool>(rows), "The Pit's records are unavailable");
    while (rows->next())
    {
        auto row      = ::lua.create_table();
        row["beaten"] = rows->get<uint8>("beaten");
        row["wins"]   = rows->get<uint32>("wins");
        row["draws"]  = rows->get<uint32>("draws");
        row["losses"] = rows->get<uint32>("losses");
        out[static_cast<int>(rows->get<uint8>("ladder"))] = row;
    }
    return out;
}

sol::table weekOf(uint32 owner, uint32 week)
{
    auto       out   = ::lua.create_table();
    const auto row   = db::preparedStmt("SELECT matches,points FROM handheld_pit_weeks WHERE charid=? AND week=?", owner, week);
    const bool found = row && row->next();
    out["matches"]   = found ? row->get<uint16>("matches") : 0;
    out["points"]    = found ? row->get<uint16>("points") : 0;
    return out;
}

// Finished weeks with a match that have no place yet, oldest first. Bounded per visit.
sol::table openWeeks(uint32 owner, uint32 current)
{
    auto       out  = ::lua.create_table();
    const auto rows = db::preparedStmt("SELECT week,points FROM handheld_pit_weeks WHERE charid=? AND week<? AND place=0 ORDER BY week LIMIT 12", owner, current);
    require(static_cast<bool>(rows), "The Pit's weeks are unavailable");
    for (int index = 1; rows->next(); ++index)
    {
        auto row      = ::lua.create_table();
        row["week"]   = rows->get<uint32>("week");
        row["points"] = rows->get<uint16>("points");
        out[index]    = row;
    }
    return out;
}

bool settle(uint32 owner, uint32 week, uint8 place, uint32 jettons)
{
    if (place == 0)
    {
        return false;
    }
    return db::transaction([&]()
    {
        const auto done = db::preparedStmt("UPDATE handheld_pit_weeks SET place=? WHERE charid=? AND week=? AND place=0", place, owner, week);
        require(done && done->rowsAffected() == 1, "This week is already settled");
        require(static_cast<bool>(db::preparedStmt("INSERT IGNORE INTO handheld_pit_rewards (charid,source,jettons) VALUES (?,?,?)",
                                                   owner, "week." + std::to_string(week), jettons)),
                "Could not save the weekly prize");
    });
}

// Pays every waiting prize together. nil if there is none or nothing could be paid.
sol::object claim(CLuaBaseEntity* entity)
{
    auto* player = character(entity);
    if (!player)
    {
        return sol::lua_nil;
    }
    uint32     total  = 0;
    uint32     count  = 0;
    auto       titles = ::lua.create_table();
    const bool saved  = db::transaction([&]()
    {
        const auto rows = db::preparedStmt("SELECT jettons,title FROM handheld_pit_rewards WHERE charid=? AND claimed_at=0 FOR UPDATE", player->id);
        require(static_cast<bool>(rows), "Could not read the prizes");
        while (rows->next())
        {
            ++count;
            total += rows->get<uint32>("jettons");
            if (const auto title = rows->get<uint16>("title"); title != 0)
            {
                titles.add(title);
            }
        }
        if (count == 0)
        {
            return;
        }
        payJettons(player->id, total);
        const auto done = db::preparedStmt("UPDATE handheld_pit_rewards SET claimed_at=UNIX_TIMESTAMP() WHERE charid=? AND claimed_at=0", player->id);
        require(done && done->rowsAffected() == count, "Could not close the prizes");
    });
    if (!saved || count == 0)
    {
        return sol::lua_nil;
    }
    auto out       = ::lua.create_table();
    out["jettons"] = total;
    out["titles"]  = titles;
    return sol::make_object(::lua, out);
}

sol::table services(uint32 owner)
{
    auto       out  = ::lua.create_table();
    const auto rows = db::preparedStmt("SELECT name,value FROM handheld_pit_services WHERE charid=?", owner);
    require(static_cast<bool>(rows), "The Pit's services are unavailable");
    while (rows->next())
    {
        out[rows->get<std::string>("name")] = rows->get<uint32>("value");
    }
    return out;
}

// Takes jettons and hands over one thing for them, or does neither. goods has one of
//   item                 a new item in the bag
//   recharge, charges    a carried item's charges
//   monster              new values for the carried monster
//   service, value       a saved service
std::string pay(CLuaBaseEntity* entity, uint32 price, const sol::table& goods)
{
    auto* player = character(entity);
    if (!player)
    {
        return "retry";
    }
    const auto item     = goods.get_or<uint16>("item", 0);
    const auto recharge = goods.get_or<uint16>("recharge", 0);
    const auto service  = goods.get_or<std::string>("service", "");
    const sol::optional<sol::table> values = goods["monster"];

    Held    held{};
    Monster monster{};
    uint8   timer[CItem::extra_size]{};
    if (values)
    {
        held = reflector(*player);
        if (!held.item)
        {
            return "monster";
        }
        monster = held.monster();
        monster.fromTable(*values);
    }
    else if (recharge != 0)
    {
        auto* bag  = player->getStorage(LOC_INVENTORY);
        held.slot  = bag->SearchItem(recharge);
        held.item  = held.slot == ERROR_SLOTID ? nullptr : bag->GetItem(held.slot);
        auto* worn = dynamic_cast<CItemUsable*>(held.item);
        if (!worn || worn->state() != ItemState::Free)
        {
            return "missing";
        }
        if (worn->getCurrentCharges() >= worn->getMaxCharges())
        {
            return "full";
        }
        std::memcpy(timer, worn->m_extra, sizeof(timer));
        timer[1] = worn->getMaxCharges(); // Exdata::ItemTimerInfo::RemainingCharges
    }
    else if (item != 0 && player->getStorage(LOC_INVENTORY)->GetFreeSlotsCount() == 0)
    {
        return "bag";
    }

    std::string outcome = "retry";
    const bool  saved   = db::transaction([&]()
    {
        const auto points = db::preparedStmt("SELECT jetton FROM char_points WHERE charid=? FOR UPDATE", player->id);
        require(points && points->next(), "Could not read the jettons");
        if (points->get<uint32>("jetton") < price)
        {
            outcome = "jettons";
            return;
        }
        require(static_cast<bool>(db::preparedStmt("UPDATE char_points SET jetton=jetton-? WHERE charid=?", price, player->id)), "Could not take the jettons");
        if (values)
        {
            store(*player, held, monster);
        }
        else if (recharge != 0)
        {
            store(*player, held, timer);
        }
        else if (item != 0)
        {
            // The item transaction keeps the live bag in step. It is undone before the
            // database transaction ends, if anything fails.
            auto gift = ItemClaimTransaction::start(player);
            require(gift && gift->give(LOC_INVENTORY, item, 1) && gift->commit(), "Could not hand over the item");
        }
        else
        {
            require(!service.empty() && service.size() <= 16, "Nothing to pay for");
            require(static_cast<bool>(db::preparedStmt("INSERT INTO handheld_pit_services (charid,name,value) VALUES (?,?,?) ON DUPLICATE KEY UPDATE value=VALUES(value)",
                                                       player->id, service, goods.get_or("value", 0U))),
                    "Could not save the service");
        }
        outcome = "done";
    });
    if (!saved)
    {
        return "retry";
    }
    if (outcome == "done" && values)
    {
        show(*player, held, monster);
    }
    else if (outcome == "done" && recharge != 0)
    {
        std::memcpy(held.item->m_extra, timer, sizeof(timer));
        held.item->setDirty(false);
        player->pushPacket<GP_SERV_COMMAND_ITEM_ATTR>(held.item, LOC_INVENTORY, held.slot);
    }
    return outcome;
}

// Talks to a character again from one of our menus. Its own event needs a real talk:
// the client runs it, and the server answers it, through the character it starts from.
void talk(CLuaBaseEntity* entity, CLuaBaseEntity* npc)
{
    auto* player = character(entity);
    auto* target = npc ? npc->GetBaseEntity() : nullptr;
    if (player && target && target->objtype == TYPE_NPC && !player->isInEvent())
    {
        luautils::OnTrigger(player, target);
    }
}
} // namespace

class HandheldPit final : public CPPModule
{
    void OnInit() override
    {
        ::lua.set_function("HandheldPitMatch", openMatch);
        ::lua.set_function("HandheldPitBook", book);
        ::lua.set_function("HandheldPitStart", start);
        ::lua.set_function("HandheldPitVoid", release);
        ::lua.set_function("HandheldPitDecide", decide);
        ::lua.set_function("HandheldPitCollect", collect);
        ::lua.set_function("HandheldPitRecords", records);
        ::lua.set_function("HandheldPitWeek", weekOf);
        ::lua.set_function("HandheldPitOpenWeeks", openWeeks);
        ::lua.set_function("HandheldPitSettle", settle);
        ::lua.set_function("HandheldPitClaim", claim);
        ::lua.set_function("HandheldPitServices", services);
        ::lua.set_function("HandheldPitPay", pay);
        ::lua.set_function("HandheldPitTalk", talk);
    }

    // A match needs its trainer. A lost connection and a logout end the character's
    // session, while an ordinary walk to another area names where it leads.
    void OnCharZoneOut(CCharEntity* player) override
    {
        if (player->getZone() != xi::ZoneId::TheColosseum)
        {
            return;
        }
        const sol::protected_function left = ::lua["xi"]["handheldPit"]["left"];
        if (left.valid())
        {
            const bool walked = player->status != xi::Status::Shutdown && player->loc.destination != xi::ZoneId::Unknown;
            if (const auto result = left(player, walked); !result.valid())
            {
                const sol::error error = result;
                ShowErrorFmt("handheld_pit: {}", error.what());
            }
        }
    }
};
REGISTER_CPP_MODULE(HandheldPit);
