// SPDX-License-Identifier: GPL-3.0-or-later
// Saved party presets, behaviour, situational outfits and advanced rules.
// Lua decides what is meaningful. This file keeps each change in one transaction
// on the owner's rows and never touches another character's data.
#include "common/database.h"
#include "common/lua.h"
#include "map/utils/moduleutils.h"
#include "handheld_mate_rules.h"
#include "handheld_squad_db.h"

#include <algorithm>
#include <array>
#include <stdexcept>
#include <string>

namespace
{
constexpr int MaxPresets = 5;
constexpr int MaxMembers = 5;
constexpr int MaxRules   = 16;

void require(bool ok, const char* message)
{
    if (!ok)
    {
        throw std::runtime_error(message);
    }
}

bool validSlot(int slot)
{
    return slot >= 1 && slot <= 6;
}

// Lowercase identifiers only. Every stored word comes from a fixed list in Lua.
bool validWord(const std::string& word, std::size_t limit)
{
    return word.size() <= limit && std::ranges::all_of(word, [](char c)
                                                       {
                                                           return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_';
                                                       });
}

sol::table presets(uint32 owner)
{
    auto       out  = ::lua.create_table();
    const auto rows = db::preparedStmt("SELECT preset, name FROM handheld_squad_presets WHERE charid=? ORDER BY preset", owner);
    const auto mates = db::preparedStmt("SELECT preset, position, slot, main_job, sub_job, role, use_gear, use_rules "
                                        "FROM handheld_squad_preset_mates WHERE charid=? ORDER BY preset, position", owner);
    require(rows && mates, "Squad presets are unavailable");
    while (rows->next())
    {
        auto row       = ::lua.create_table();
        row["name"]    = rows->get<std::string>("name");
        row["members"] = ::lua.create_table();
        out[static_cast<int>(rows->get<uint8>("preset"))] = row;
    }
    while (mates->next())
    {
        const int preset = mates->get<uint8>("preset");
        auto      row    = ::lua.create_table();
        row["slot"]      = mates->get<uint8>("slot");
        row["main"]      = mates->get<uint8>("main_job");
        row["sub"]       = mates->get<uint8>("sub_job");
        row["role"]      = mates->get<std::string>("role");
        row["gear"]      = mates->get<uint8>("use_gear") != 0;
        row["rules"]     = mates->get<uint8>("use_rules") != 0;
        sol::table members = out[preset]["members"];
        members.add(row); // Positions can have gaps after a permanent release. Order is what matters.
    }
    return out;
}

bool savePreset(uint32 owner, int preset, const std::string& name, const sol::table& members)
{
    if (preset < 1 || preset > MaxPresets || name.empty() || name.size() > 20 || members.empty() || members.size() > MaxMembers)
    {
        return false;
    }
    return db::transaction([&]()
    {
        require(static_cast<bool>(db::preparedStmt("INSERT INTO handheld_squad_presets (charid, preset, name) VALUES (?,?,?) "
                                                   "ON DUPLICATE KEY UPDATE name=VALUES(name)", owner, preset, name)),
                "Could not save the preset");
        require(static_cast<bool>(db::preparedStmt("DELETE FROM handheld_squad_preset_mates WHERE charid=? AND preset=?", owner, preset)),
                "Could not replace the preset");
        for (std::size_t i = 1; i <= members.size(); ++i)
        {
            const sol::table row  = members[i];
            const int        slot = row.get_or("slot", 0);
            const int        main = row.get_or("main", 0);
            const int        sub  = row.get_or("sub", 0);
            const auto       role = row.get_or<std::string>("role", "auto");
            require(validSlot(slot) && main >= 1 && main <= handheld::lastEraJob && sub >= 0 && sub <= handheld::lastEraJob &&
                        sub != main && validWord(role, 12), "Invalid preset member");
            // The composite foreign key rejects a slot that no longer has a saved mate.
            require(static_cast<bool>(db::preparedStmt(
                        "INSERT INTO handheld_squad_preset_mates (charid, preset, position, slot, main_job, sub_job, role, use_gear, use_rules) "
                        "VALUES (?,?,?,?,?,?,?,?,?)", owner, preset, i, slot, main, sub, role,
                        row.get_or("gear", true) ? 1 : 0, row.get_or("rules", true) ? 1 : 0)), "Could not save a preset member");
        }
    });
}

bool renamePreset(uint32 owner, int preset, const std::string& name)
{
    if (name.empty() || name.size() > 20)
    {
        return false;
    }
    const auto found = db::preparedStmt("SELECT preset FROM handheld_squad_presets WHERE charid=? AND preset=?", owner, preset);
    return found && found->next() &&
           db::preparedStmt("UPDATE handheld_squad_presets SET name=? WHERE charid=? AND preset=?", name, owner, preset);
}

bool deletePreset(uint32 owner, int preset)
{
    const auto result = db::preparedStmt("DELETE FROM handheld_squad_presets WHERE charid=? AND preset=?", owner, preset);
    return result && result->rowsAffected() == 1;
}

sol::table behaviour(uint32 owner)
{
    auto       out  = ::lua.create_table();
    const auto rows = db::preparedStmt("SELECT slot, setting, value FROM handheld_squad_settings WHERE charid=?", owner);
    require(static_cast<bool>(rows), "Squad behaviour is unavailable");
    while (rows->next())
    {
        const int slot = rows->get<uint8>("slot");
        if (!out[slot].valid())
        {
            out[slot] = ::lua.create_table();
        }
        out[slot][rows->get<std::string>("setting")] = rows->get<int32>("value");
    }
    return out;
}

// A missing value returns that setting to the role's own behaviour.
bool saveSetting(uint32 owner, int slot, const std::string& name, sol::optional<int> value)
{
    if (!validSlot(slot) || name.empty() || !validWord(name, 24))
    {
        return false;
    }
    if (!value)
    {
        return static_cast<bool>(db::preparedStmt("DELETE FROM handheld_squad_settings WHERE charid=? AND slot=? AND setting=?", owner, slot, name));
    }
    return static_cast<bool>(db::preparedStmt("INSERT INTO handheld_squad_settings (charid, slot, setting, value) VALUES (?,?,?,?) "
                                              "ON DUPLICATE KEY UPDATE value=VALUES(value)", owner, slot, name, *value));
}

constexpr std::array<std::string_view, 4> Situations{ "idle", "rest", "cast", "ws" };

sol::table gearSets(uint32 owner, int slot, int job)
{
    auto       out  = ::lua.create_table();
    const auto rows = db::preparedStmt("SELECT situation, equip_slot, itemid FROM handheld_squad_gear_sets WHERE charid=? AND slot=? AND job=?",
                                       owner, slot, job);
    require(static_cast<bool>(rows), "Squad outfits are unavailable");
    while (rows->next())
    {
        const auto situation = rows->get<std::string>("situation");
        if (std::ranges::find(Situations, situation) == Situations.end())
        {
            continue; // An unknown situation cannot be worn. Keep the row for a later release.
        }
        if (!out[situation].valid())
        {
            out[situation] = ::lua.create_table();
        }
        out[situation][static_cast<int>(rows->get<uint8>("equip_slot"))] = rows->get<uint16>("itemid");
    }
    return out;
}

// Weapons, ammunition and the combat outfit stay in handheld_squad_gear.
// Changing a weapon mid-fight would also have to discard TP.
bool saveGearSet(uint32 owner, int slot, int job, const std::string& situation, const sol::table& items)
{
    if (!validSlot(slot) || job < 1 || job > handheld::lastEraJob || std::ranges::find(Situations, situation) == Situations.end())
    {
        return false;
    }
    return handheld::withHomeMate(owner, static_cast<uint8>(slot), [&](uint8)
    {
        require(static_cast<bool>(db::preparedStmt("DELETE FROM handheld_squad_gear_sets WHERE charid=? AND slot=? AND job=? AND situation=?",
                                                   owner, slot, job, situation)), "Could not replace the outfit");
        for (int equipSlot = 4; equipSlot < 16; ++equipSlot)
        {
            const int item = items.get_or(equipSlot, 0);
            if (item > 0)
            {
                require(static_cast<bool>(db::preparedStmt("INSERT INTO handheld_squad_gear_sets (charid, slot, job, situation, equip_slot, itemid) "
                                                           "VALUES (?,?,?,?,?,?)", owner, slot, job, situation, equipSlot, item)),
                        "Could not save the outfit");
            }
        }
    });
}

sol::table rules(uint32 owner, int slot, int job)
{
    auto       out  = ::lua.create_table();
    const auto rows = db::preparedStmt("SELECT position, enabled, target, cond1, arg1, cond2, arg2, action, choice, cooldown, gear "
                                       "FROM handheld_squad_rules WHERE charid=? AND slot=? AND job=? ORDER BY position LIMIT 16", owner, slot, job);
    require(static_cast<bool>(rows), "Squad rules are unavailable");
    while (rows->next())
    {
        auto row        = ::lua.create_table();
        row["enabled"]  = rows->get<uint8>("enabled") != 0;
        row["target"]   = rows->get<std::string>("target");
        row["cond1"]    = rows->get<std::string>("cond1");
        row["arg1"]     = rows->get<int32>("arg1");
        row["cond2"]    = rows->get<std::string>("cond2");
        row["arg2"]     = rows->get<int32>("arg2");
        row["action"]   = rows->get<std::string>("action");
        row["choice"]   = rows->get<int32>("choice");
        row["cooldown"] = rows->get<uint16>("cooldown");
        row["gear"]     = rows->get<std::string>("gear");
        out.add(row);
    }
    return out;
}

// The complete list is replaced at once. An interrupted edit leaves the old one.
bool saveRules(uint32 owner, int slot, int job, const sol::table& list)
{
    if (!validSlot(slot) || job < 1 || job > handheld::lastEraJob || list.size() > MaxRules)
    {
        return false;
    }
    return db::transaction([&]()
    {
        const auto mate = db::preparedStmt("SELECT slot FROM handheld_squad_mates WHERE charid=? AND slot=? FOR UPDATE", owner, slot);
        require(mate && mate->next(), "This squadmate is no longer saved");
        require(static_cast<bool>(db::preparedStmt("DELETE FROM handheld_squad_rules WHERE charid=? AND slot=? AND job=?", owner, slot, job)),
                "Could not replace the rules");
        for (std::size_t i = 1; i <= list.size(); ++i)
        {
            const sol::table row    = list[i];
            const auto       target = row.get_or<std::string>("target", "");
            const auto       cond1  = row.get_or<std::string>("cond1", "");
            const auto       cond2  = row.get_or<std::string>("cond2", "");
            const auto       action = row.get_or<std::string>("action", "");
            const auto       gear   = row.get_or<std::string>("gear", "");
            require(!target.empty() && !cond1.empty() && !action.empty() && validWord(target, 12) && validWord(cond1, 16) &&
                        validWord(cond2, 16) && validWord(action, 12) && validWord(gear, 8), "Invalid squad rule");
            require(static_cast<bool>(db::preparedStmt(
                        "INSERT INTO handheld_squad_rules (charid, slot, job, position, enabled, target, cond1, arg1, cond2, arg2, action, choice, cooldown, gear) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", owner, slot, job, i, row.get_or("enabled", true) ? 1 : 0, target, cond1,
                        row.get_or("arg1", 0), cond2, row.get_or("arg2", 0), action, row.get_or("choice", 0),
                        std::clamp(row.get_or("cooldown", 0), 0, 600), gear)), "Could not save a squad rule");
        }
    });
}
} // namespace

class HandheldPlans final : public CPPModule
{
    void OnInit() override
    {
        ::lua.set_function("HandheldSquadPresets", presets);
        ::lua.set_function("HandheldSquadSavePreset", savePreset);
        ::lua.set_function("HandheldSquadRenamePreset", renamePreset);
        ::lua.set_function("HandheldSquadDeletePreset", deletePreset);
        ::lua.set_function("HandheldSquadSettings", behaviour);
        ::lua.set_function("HandheldSquadSaveSetting", saveSetting);
        ::lua.set_function("HandheldSquadGearSets", gearSets);
        ::lua.set_function("HandheldSquadSaveGearSet", saveGearSet);
        ::lua.set_function("HandheldSquadRules", rules);
        ::lua.set_function("HandheldSquadSaveRules", saveRules);
    }
};
REGISTER_CPP_MODULE(HandheldPlans);
