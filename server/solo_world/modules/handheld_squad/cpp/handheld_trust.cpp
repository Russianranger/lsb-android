// SPDX-License-Identifier: GPL-3.0-or-later
#include "handheld_mate_rules.h"
#include "handheld_squad_db.h"

#include "common/lua.h"
#include "map/entities/char_entity.h"
#include "map/entities/trust_entity.h"
#include "map/items/item_weapon.h"
#include "map/lua/lua_base_entity.h"
#include "map/mob_spell_container.h"
#include "map/modifier.h"
#include "map/party.h"
#include "map/utils/itemutils.h"
#include "map/utils/moduleutils.h"
#include "map/utils/trustutils.h"

#include <algorithm>
#include <array>
#include <memory>
#include <optional>

namespace
{
using Outfit = std::array<const CItemEquipment*, 16>;

auto playerOf(CLuaBaseEntity* entity) -> CCharEntity*
{
    return entity ? dynamic_cast<CCharEntity*>(entity->GetBaseEntity()) : nullptr;
}

auto equipment(int itemId, int job, int level, int slot) -> const CItemEquipment*
{
    if (itemId < 1 || itemId >= MAX_ITEMID)
    {
        return nullptr;
    }
    const auto* item = xi::items::lookup<CItemEquipment>(static_cast<uint16>(itemId));
    if (!item || !handheld::canWear(job, level, slot, item->getReqLvl(), item->getJobs(), item->getEquipSlotId()))
    {
        return nullptr;
    }
    return item;
}

// The part of an outfit that can be worn at the same time. A robe with its own
// hood keeps a separate hat off, exactly as it does for a player.
Outfit wearable(const Outfit& gear)
{
    Outfit out{};
    uint16 occupied = 0;
    uint16 blocked  = 0;
    for (unsigned slot = 0; slot < gear.size(); ++slot)
    {
        const auto* item = gear[slot];
        if (!item || (blocked & (1U << slot)) || (occupied & item->getRemoveSlotId()))
        {
            continue;
        }
        occupied |= static_cast<uint16>(1U << slot);
        blocked |= item->getRemoveSlotId();
        out[slot] = item;
    }
    return out;
}

// Which base item supplies the modifiers of each slot of a called mate.
std::string wornVar(unsigned slot)
{
    return "HH_WORN" + std::to_string(slot);
}

void equipMate(CTrustEntity& mate, const Outfit& gear)
{
    for (unsigned slot = 0; slot < gear.size(); ++slot)
    {
        const auto* item = gear[slot];
        if (!item)
        {
            continue;
        }
        for (const auto& mod : item->modList)
        {
            mate.addModifier(mod.getModID(), mod.getModAmount());
        }
        // Mob entities own their four weapon pointers. Copy the complete item so damage,
        // delay, skill and multi-hit use the same data as the player's original weapon.
        if (slot <= SLOT_AMMO)
        {
            if (const auto* weapon = dynamic_cast<const CItemWeapon*>(item))
            {
                auto copy = std::make_unique<CItemWeapon>(*weapon);
                delete mate.m_Weapons[slot];
                mate.m_Weapons[slot] = copy.release();
            }
        }
    }
}

// Armour and accessories only. Changing a weapon would cost the mate its TP, and
// the saved combat outfit returns when the situation ends. Only differences are
// applied, so a repeated call with the same outfit does nothing.
bool wearOutfit(CLuaBaseEntity* entity, const sol::table& items)
{
    auto* mate = entity ? dynamic_cast<CTrustEntity*>(entity->GetBaseEntity()) : nullptr;
    if (!mate || !mate->GetLocalVar("HANDHELD_MATE") || mate->released() || mate->isDead())
    {
        return false;
    }
    const auto job   = static_cast<int>(mate->GetMJob());
    const auto level = static_cast<int>(mate->GetMLevel());
    Outfit     next{};
    for (unsigned slot = 0; slot < next.size(); ++slot)
    {
        next[slot] = equipment(slot <= SLOT_AMMO ? static_cast<int>(mate->GetLocalVar(wornVar(slot))) : items.get_or(static_cast<int>(slot), 0), job, level, slot);
    }
    next         = wearable(next);
    bool changed = false;
    for (unsigned slot = SLOT_HEAD; slot < next.size(); ++slot)
    {
        const auto old = mate->GetLocalVar(wornVar(slot));
        const auto id  = next[slot] ? static_cast<uint32>(next[slot]->getID()) : 0U;
        if (old == id)
        {
            continue;
        }
        if (const auto* before = old ? xi::items::lookup<CItemEquipment>(static_cast<uint16>(old)) : nullptr)
        {
            for (const auto& mod : before->modList)
            {
                mate->delModifier(mod.getModID(), mod.getModAmount());
            }
        }
        if (next[slot])
        {
            for (const auto& mod : next[slot]->modList)
            {
                mate->addModifier(mod.getModID(), mod.getModAmount());
            }
        }
        mate->SetLocalVar(wornVar(slot), id);
        changed = true;
    }
    if (changed)
    {
        mate->UpdateHealth();
        mate->updatemask |= UPDATE_HP;
    }
    return changed;
}

} // namespace

handheld::Trained handheld::trainedAs(const CTrustEntity& mate)
{
    return { mate.GetMJob(), mate.GetMLevel(), mate.GetSJob(), mate.GetSLevel() };
}

bool handheld::learnsSpell(const Trained& mate, int id)
{
    if (id < 1 || id >= static_cast<int>(MAX_SPELL_ID))
    {
        return false;
    }
    auto* spell = spell::GetSpell(static_cast<SpellID>(id));
    if (!spell)
    {
        return false;
    }
    constexpr std::array blueSet{ 577, 597, 529, 623, 569, 554, 560, 611, 549, 578, 593 };
    const auto group = spell->getSpellGroup();
    const auto requirements = spell->getRequirements();
    constexpr int addendum = SPELLREQ_ADDENDUM_BLACK | SPELLREQ_ADDENDUM_WHITE;
    if (group == SPELLGROUP_TRUST || group == SPELLGROUP_SUMMONING || group == SPELLGROUP_NONE ||
        (group == SPELLGROUP_BLUE && std::ranges::find(blueSet, id) == blueSet.end()) ||
        (requirements & ~(addendum | SPELLREQ_MAIN_JOB_ONLY)))
    {
        return false;
    }
    auto learnsAs = [&](xi::Job job, uint8 level)
    {
        // Addenda unlock these spells for Scholar. Other jobs learn their own
        // versions normally, for example Poisona on White Mage.
        return level && spell->getJob(job) <= level && !(job == xi::Job::SCH && (requirements & addendum));
    };
    return learnsAs(mate.main, mate.level) ||
           (!(requirements & SPELLREQ_MAIN_JOB_ONLY) && learnsAs(mate.sub, mate.subLevel));
}

namespace
{

bool canCast(CLuaBaseEntity* entity, int id)
{
    auto* mate = entity ? dynamic_cast<CTrustEntity*>(entity->GetBaseEntity()) : nullptr;
    return mate && mate->GetLocalVar("HANDHELD_MATE") && handheld::learnsSpell(handheld::trainedAs(*mate), id);
}

void configureJobSpells(CTrustEntity& mate)
{
    const auto mainJob = mate.GetMJob();
    constexpr std::array jobs{ xi::Job::SMN, xi::Job::BLU, xi::Job::DNC, xi::Job::SCH };
    if (std::ranges::find(jobs, mainJob) == jobs.end() || !mate.SpellContainer)
    {
        return;
    }
    // These jobs have custom gambits. Build their spell families from the mate's
    // actual jobs and effective levels, including spells granted by its subjob.
    mate.SpellContainer->ClearSpells();
    const auto trained = handheld::trainedAs(mate);
    for (int id = 1; id < static_cast<int>(MAX_SPELL_ID); ++id)
    {
        if (handheld::learnsSpell(trained, id))
        {
            mate.SpellContainer->AddSpell(static_cast<SpellID>(id));
        }
    }
}

auto spawnMate(CLuaBaseEntity* player, int templateId, const std::string& name, int job, int level,
               int subJob, int subLevel, const sol::table& equipmentIds, sol::optional<int> slot) -> std::optional<CLuaBaseEntity>
{
    auto* owner = playerOf(player);
    const int rosterSlot = slot.value_or(1);
    if (!owner || !owner->loc.zone || owner->isDead() || rosterSlot < 1 || rosterSlot > 6 ||
        owner->PTrusts.size() >= 5 || templateId < 896 || templateId >= MAX_SPELL_ID ||
        !handheld::validProfile(name, job, level, subJob, subLevel))
    {
        return std::nullopt;
    }
    for (auto* member : owner->PTrusts)
    {
        // A released member still occupies its slot until the client's animation
        // completes. Different saved mates may use the same stock combat script.
        const bool personal = member->GetLocalVar("HANDHELD_MATE") == owner->id;
        if ((personal && member->GetLocalVar("HH_SLOT") == static_cast<uint32>(rosterSlot)) ||
            (!personal && member->trustID() == static_cast<uint32>(templateId)))
        {
            return std::nullopt;
        }
    }
    if (const auto* party = owner->PParty)
    {
        if (party->m_PAlliance || owner->PParty->GetLeader() != owner ||
            std::max<std::size_t>(party->members.size(), party->LoadPartySize()) + owner->PTrusts.size() >= 6)
        {
            return std::nullopt;
        }
    }

    Outfit gear{};
    for (int slot = 0; slot < static_cast<int>(gear.size()); ++slot)
    {
        gear[slot] = equipment(equipmentIds.get_or(slot, 0), job, level, slot);
    }
    gear = wearable(gear);
    auto configure = [&gear, rosterSlot](CTrustEntity& trust)
    {
        equipMate(trust, gear);
        configureJobSpells(trust);
        // Base spawn clears local vars. PRESPAWN runs just after that reset and
        // before the stock Trust's onMobSpawn, so the first script sees its slot.
        const sol::function tagSlot = sol::make_object(::lua, sol::as_function([rosterSlot](CLuaBaseEntity* mate)
        {
            mate->setLocalVar("HH_SLOT", rosterSlot);
        }));
        CLuaBaseEntity(&trust).addListener("PRESPAWN", "HANDHELD_SQUAD_SLOT", tagSlot);
    };
    const trustutils::PersonalMate profile{
        name, static_cast<uint8>(job), static_cast<uint8>(level), static_cast<uint8>(subJob), static_cast<uint8>(subLevel), configure
    };
    if (auto* trust = trustutils::SpawnTrust(owner, static_cast<uint32>(templateId), &profile))
    {
        CLuaBaseEntity entity(trust);
        entity.removeListener("HANDHELD_SQUAD_SLOT");
        for (unsigned worn = 0; worn < gear.size(); ++worn)
        {
            if (gear[worn])
            {
                trust->SetLocalVar(wornVar(worn), gear[worn]->getID());
            }
        }
        return entity;
    }
    return std::nullopt;
}

bool wasReleased(CLuaBaseEntity* entity)
{
    auto* mate = entity ? dynamic_cast<CTrustEntity*>(entity->GetBaseEntity()) : nullptr;
    return mate && mate->GetLocalVar("HANDHELD_MATE") && mate->released();
}

bool dismissMate(CLuaBaseEntity* player, sol::optional<int> slot)
{
    auto* owner = playerOf(player);
    if (!owner || (slot && (*slot < 1 || *slot > 6)))
    {
        return false;
    }
    bool removed = false;
    // RemoveTrust erases its entry immediately. Iterate a snapshot so a
    // dismissal of the whole squad preserves every ordinary Trust and player.
    const auto members = owner->PTrusts;
    for (auto* mate : members)
    {
        if (mate->PMaster == owner && mate->GetLocalVar("HANDHELD_MATE") == owner->id && !mate->released() &&
            (!slot || mate->GetLocalVar("HH_SLOT") == static_cast<uint32>(*slot)))
        {
            mate->setReleased(true);
            owner->RemoveTrust(mate);
            removed = true;
        }
    }
    return removed;
}
} // namespace

class HandheldTrustModule final : public CPPModule
{
    void OnInit() override
    {
        // Resolve the running VM here. CPPModule's member reference is captured
        // during static initialization, before other translation units may be ready.
        ::lua.set_function("SpawnHandheldMate", spawnMate);
        ::lua.set_function("HandheldCanCastSpell", canCast);
        ::lua.set_function("DismissHandheldMate", dismissMate);
        ::lua.set_function("HandheldMateWasReleased", wasReleased);
        ::lua.set_function("HandheldMateWear", wearOutfit);
        ::lua.set_function("HandheldCanEquip", [](int id, int job, int level, int slot) { return equipment(id, job, level, slot) != nullptr; });
    }
};

REGISTER_CPP_MODULE(HandheldTrustModule);
