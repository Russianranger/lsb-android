// SPDX-License-Identifier: GPL-3.0-or-later
#include "handheld_squad_db.h"

#include "common/database.h"
#include "common/lua.h"
#include "common/settings.h"
#include "map/utils/moduleutils.h"

#include <algorithm>
#include <array>
#include <stdexcept>
#include <string>

namespace
{
struct Venture
{
    const char* name;
    uint32 seconds;
    uint32 xp;
    uint32 gil;
    uint16 item;
    uint16 quantity;
};

constexpr std::array catalogue{
    Venture{ "forage",    3600,  300,   0, 833, 2 }, // Moko Grass
    Venture{ "survey",   14400, 1000, 200,   0, 0 },
    Venture{ "caravan",  28800, 1800, 600, 736, 1 }, // Silver Ore
};

sol::table tasks()
{
    auto out = ::lua.create_table();
    int index = 1;
    for (const auto& task : catalogue)
    {
        auto row = ::lua.create_table();
        row["task"] = task.name;
        row["seconds"] = task.seconds;
        row["xp"] = task.xp;
        row["gil"] = task.gil;
        row["item"] = task.item;
        row["quantity"] = task.quantity;
        out[index++] = row;
    }
    return out;
}

bool start(uint32 owner, uint8 slot, const std::string& name)
{
    const auto task = std::ranges::find(catalogue, name, &Venture::name);
    if (task == catalogue.end() || !owner || slot < 1 || slot > 6)
    {
        return false;
    }
    return handheld::withHomeMate(owner, slot, [&](uint8 job)
    {
        if (!db::preparedStmt("INSERT INTO handheld_squad_ventures (charid,slot,job,task,ready_at,xp,gil,itemid,quantity) "
                              "VALUES (?,?,?,?,UNIX_TIMESTAMP()+?,?,?,?,?)",
                              owner, slot, job, name, task->seconds, task->xp, task->gil, task->item, task->quantity))
        {
            throw std::runtime_error("Could not start squad venture");
        }
    });
}

sol::table assignments(uint32 owner)
{
    auto out = ::lua.create_table();
    const auto rows = db::preparedStmt("SELECT v.slot,m.name,v.job,v.task,v.xp,v.gil,v.itemid,v.quantity, "
                                       "GREATEST(CAST(v.ready_at AS SIGNED)-UNIX_TIMESTAMP(),0) AS seconds "
                                       "FROM handheld_squad_ventures v JOIN handheld_squad_mates m USING (charid,slot) "
                                       "WHERE v.charid=? ORDER BY v.slot", owner);
    if (!rows)
    {
        throw std::runtime_error("Could not read squad ventures");
    }
    while (rows->next())
    {
        auto row = ::lua.create_table();
        row["name"] = rows->get<std::string>("name");
        row["task"] = rows->get<std::string>("task");
        row["job"] = rows->get<uint8>("job");
        row["seconds"] = rows->get<uint64>("seconds");
        row["xp"] = rows->get<uint32>("xp");
        row["gil"] = rows->get<uint32>("gil");
        row["item"] = rows->get<uint16>("itemid");
        row["quantity"] = rows->get<uint16>("quantity");
        out[static_cast<int>(rows->get<uint8>("slot"))] = row;
    }
    return out;
}

void sendParcel(uint32 owner, uint16 item, uint32 quantity)
{
    // The normal delivery_box_insert trigger puts each reward in the incoming
    // queue. The player can make bag space before collecting at the delivery NPC.
    const auto sent = db::preparedStmt("INSERT INTO delivery_box (charid,charname,box,itemid,quantity,sender) "
                                       "SELECT charid,charname,1,?,?,'Squad Office' FROM chars WHERE charid=?",
                                       item, quantity, owner);
    if (!sent || sent->rowsAffected() != 1)
    {
        throw std::runtime_error("Could not deliver squad venture reward");
    }
}

std::string claim(uint32 owner, uint8 slot)
{
    std::string outcome = "missing";
    const bool committed = db::transaction([&]()
    {
        // Serialize simultaneous claims for the same owner's delivery queue.
        const auto player = db::preparedStmt("SELECT charid FROM chars WHERE charid=? FOR UPDATE", owner);
        if (!player || !player->next())
        {
            return;
        }
        const auto row = db::preparedStmt("SELECT job,xp,gil,itemid,quantity,ready_at<=UNIX_TIMESTAMP() AS due "
                                          "FROM handheld_squad_ventures WHERE charid=? AND slot=? FOR UPDATE", owner, slot);
        if (!row)
        {
            throw std::runtime_error("Could not read squad venture");
        }
        if (!row->next())
        {
            return;
        }
        if (!row->get<uint8>("due"))
        {
            outcome = "away";
            return;
        }
        const uint32 gil = row->get<uint32>("gil");
        const uint16 item = row->get<uint16>("itemid");
        const uint16 quantity = row->get<uint16>("quantity");
        const auto waiting = db::preparedStmt("SELECT COUNT(CASE WHEN sender='Squad Office' THEN 1 END) AS parcels, "
                                              "COUNT(CASE WHEN slot>=8 THEN 1 END) AS inflight FROM delivery_box WHERE charid=? AND box=1", owner);
        if (!waiting || !waiting->next())
        {
            throw std::runtime_error("Could not read squad delivery queue");
        }
        const uint32 parcels = (gil ? 1U : 0U) + (quantity ? 1U : 0U);
        if (waiting->get<uint32>("parcels") + parcels > 32 ||
            waiting->get<uint32>("inflight") + parcels > settings::get<uint32>("map.DELIVERY_BOX_MAX_INFLIGHT"))
        {
            outcome = "mailbox";
            return;
        }
        // The job was recorded at departure. Changing jobs while a mate is away changes neither it nor the ceiling.
        const uint8 levelCap = handheld::earnedLevelCap(owner);
        const uint8 level    = handheld::awardMateXp(owner, slot, row->get<uint8>("job"), row->get<uint32>("xp"), true, levelCap);
        if (!level)
        {
            throw std::runtime_error("Could not grant squad venture experience");
        }
        if (gil)
        {
            sendParcel(owner, 65535, gil);
        }
        if (quantity)
        {
            sendParcel(owner, item, quantity);
        }
        const auto removed = db::preparedStmt("DELETE FROM handheld_squad_ventures WHERE charid=? AND slot=?", owner, slot);
        if (!removed || removed->rowsAffected() != 1)
        {
            throw std::runtime_error("Could not finish squad venture");
        }
        outcome = level >= levelCap && levelCap < 75 ? "capped" : "claimed";
    });
    return committed ? outcome : "retry";
}
}

class HandheldVentures final : public CPPModule
{
    void OnInit() override
    {
        ::lua.set_function("HandheldVentureTasks", tasks);
        ::lua.set_function("HandheldVentureStart", start);
        ::lua.set_function("HandheldVentures", assignments);
        ::lua.set_function("HandheldVentureClaim", claim);
    }
};
REGISTER_CPP_MODULE(HandheldVentures);
