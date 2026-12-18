// SPDX-License-Identifier: GPL-3.0-or-later
// Storage for the companion's inventory screen, and gear a mate may copy.
#include "handheld_items.h"
#include "handheld_mate_rules.h"

#include "common/logging.h"
#include "common/lua.h"
#include "common/settings.h"
#include "map/entities/char_entity.h"
#include "map/item_container.h"
#include "map/items/item_equipment.h"
#include "map/items/item_usable.h"
#include "map/items/item_weapon.h"
#include "map/lua/lua_base_entity.h"
#include "map/packets/c2s/0x029_item_move.h"
#include "map/trait.h"
#include "map/universal_container.h"
#include "map/utils/charutils.h"
#include "map/utils/itemutils.h"
#include "map/utils/moduleutils.h"
#include "map/zone.h"

#include <algorithm>
#include <array>
#include <cctype>
#include <map>
#include <string>

namespace
{
using Json = nlohmann::json;

struct Place
{
    CONTAINER_ID id;
    const char*  name;
};

// Temporary items and the recycle bin belong to the game's own menu.
constexpr std::array<Place, 16> Places{ {
    { LOC_INVENTORY, "Inventory" },
    { LOC_MOGSATCHEL, "Mog Satchel" },
    { LOC_MOGSACK, "Mog Sack" },
    { LOC_MOGCASE, "Mog Case" },
    { LOC_MOGSAFE, "Mog Safe" },
    { LOC_MOGSAFE2, "Mog Safe 2" },
    { LOC_STORAGE, "Storage" },
    { LOC_MOGLOCKER, "Mog Locker" },
    { LOC_WARDROBE, "Wardrobe" },
    { LOC_WARDROBE2, "Wardrobe 2" },
    { LOC_WARDROBE3, "Wardrobe 3" },
    { LOC_WARDROBE4, "Wardrobe 4" },
    { LOC_WARDROBE5, "Wardrobe 5" },
    { LOC_WARDROBE6, "Wardrobe 6" },
    { LOC_WARDROBE7, "Wardrobe 7" },
    { LOC_WARDROBE8, "Wardrobe 8" },
} };

const Place* placeOf(int id)
{
    const auto found = std::ranges::find_if(Places, [&](const Place& place)
                                            {
                                                return place.id == id;
                                            });
    return found == Places.end() ? nullptr : &*found;
}

bool isWardrobe(int id)
{
    return id == LOC_WARDROBE || (id >= LOC_WARDROBE2 && id <= LOC_WARDROBE8);
}

// Why a container cannot be opened here, or an empty string. This mirrors the
// stock handler so the screen can explain itself. The handler still decides.
std::string closedReason(const CCharEntity& player, int id)
{
    const auto* box = player.getStorage(id);
    if (!box || box->GetSize() == 0)
    {
        return "Not unlocked";
    }
    const bool home = player.m_moghouseID == player.id;
    const bool desk = home || player.loc.zone->CanUseMisc(xi::ZoneMisc::Mogmenu);
    switch (id)
    {
        case LOC_MOGSAFE:
            return desk ? "" : "Open it at home or beside a Nomad Moogle";
        case LOC_MOGSAFE2:
            if (!(player.profile.mhflag & 0x20) || !settings::get<bool>("main.ENABLE_MOG_HOUSE_2F"))
            {
                return "Needs the second floor of your Mog House";
            }
            return desk ? "" : "Open it at home or beside a Nomad Moogle";
        case LOC_STORAGE:
            return home ? "" : "Only in your own Mog House";
        case LOC_MOGLOCKER:
            return charutils::hasMogLockerAccess(&player) ? "" : "Needs a current lease and a place that opens the locker";
        default:
            return "";
    }
}

std::string plainName(std::string name)
{
    std::ranges::replace(name, '_', ' ');
    return name;
}

// uid never repeats while the map runs, so a stack that was sold and bought
// back, or swapped by the in-game menu, no longer matches.
std::string stampOf(const CItem& item)
{
    return std::to_string(item.uid()) + "-" + std::to_string(item.getQuantity());
}

const char* heldReason(const CItem& item)
{
    switch (item.state())
    {
        case ItemState::Free:
            return "";
        case ItemState::Equipped:
            return "Equipped";
        case ItemState::Bazaar:
            return "In your bazaar";
        case ItemState::PlacedFurniture:
            return "Placed in your Mog House";
        default:
            return "In use";
    }
}

std::string details(const CItem& item)
{
    std::string out;
    const auto  add = [&](const std::string& text)
    {
        out += (out.empty() ? "" : ", ") + text;
    };
    if (item.hasFlag(ItemFlag::Rare))
    {
        add("Rare");
    }
    if (item.hasFlag(ItemFlag::Exclusive))
    {
        add("Ex");
    }
    if (const auto* gear = dynamic_cast<const CItemEquipment*>(&item))
    {
        bool augmented = false;
        for (uint8 i = 0; i < 4; ++i)
        {
            augmented = augmented || (gear->getAugment(i) & 0x7FF) != 0;
        }
        if (augmented)
        {
            add("Augmented");
        }
    }
    if (item.isType(ITEM_EQUIPMENT) || item.isType(ITEM_WEAPON) || item.isType(ITEM_USABLE))
    {
        if (const auto* usable = dynamic_cast<const CItemUsable*>(&item); usable && usable->getMaxCharges() > 1)
        {
            add("Charges " + std::to_string(usable->getCurrentCharges()) + "/" + std::to_string(usable->getMaxCharges()));
        }
    }
    if (const auto signature = item.getSignature(); !signature.empty())
    {
        const bool plain = std::ranges::all_of(signature, [](unsigned char c)
                                               {
                                                   return c >= 32 && c < 127;
                                               });
        add(plain ? "Signed " + signature : "Signed");
    }
    return out;
}

bool sameContent(const CItem& a, const CItem& b)
{
    return a.getID() == b.getID() && std::equal(std::begin(a.m_extra), std::end(a.m_extra), std::begin(b.m_extra));
}

uint32 countOf(const CItemContainer& box, uint16 item)
{
    uint32 total = 0;
    for (uint8 slot = 1; slot <= box.GetSize(); ++slot)
    {
        if (const auto* other = box.GetItem(slot); other && other->getID() == item)
        {
            total += other->getQuantity();
        }
    }
    return total;
}

Json itemRow(const CItem& item, uint8 slot)
{
    const bool gear = item.isType(ITEM_EQUIPMENT) || item.isType(ITEM_WEAPON);
    return { { "slot", slot }, { "id", item.getID() }, { "name", plainName(item.getName()) }, { "quantity", item.getQuantity() },
             { "stack", item.getStackSize() }, { "equipped", item.state() == ItemState::Equipped }, { "held", heldReason(item) },
             { "note", details(item) }, { "gear", gear }, { "stamp", stampOf(item) } };
}

Json boxSummary(const CCharEntity& player, const Place& place)
{
    const auto* box    = player.getStorage(place.id);
    const auto  reason = closedReason(player, place.id);
    const auto  size   = box ? box->GetSize() : 0;
    return { { "id", place.id }, { "name", place.name }, { "capacity", size }, { "used", box ? size - box->GetFreeSlotsCount() : 0 },
             { "open", reason.empty() }, { "reason", reason }, { "gearOnly", isWardrobe(place.id) } };
}
} // namespace

nlohmann::json handheld::storageList(const CCharEntity& player)
{
    auto boxes = Json::array();
    for (const auto& place : Places)
    {
        // A container that was never unlocked is left out instead of teased.
        if (const auto* box = player.getStorage(place.id); box && box->GetSize() > 0)
        {
            boxes.push_back(boxSummary(player, place));
        }
    }
    return boxes;
}

nlohmann::json handheld::storageItems(const CCharEntity& player, int container)
{
    const auto* place = placeOf(container);
    if (!place)
    {
        return nullptr;
    }
    Json out     = boxSummary(player, *place);
    out["items"] = Json::array();
    const auto* box = player.getStorage(container);
    if (!out["open"].get<bool>() || !box)
    {
        return out;
    }
    for (uint8 slot = 1; slot <= box->GetSize(); ++slot) // Slot 0 holds gil.
    {
        const auto* item = box->GetItem(slot);
        if (!item || item->isType(ITEM_CURRENCY))
        {
            continue;
        }
        out["items"].push_back(itemRow(*item, slot));
    }
    return out;
}

nlohmann::json handheld::storageSearch(const CCharEntity& player, const std::string& text)
{
    const auto lower = [](std::string value)
    {
        std::ranges::transform(value, value.begin(), [](unsigned char c)
                               {
                                   return static_cast<char>(std::tolower(c));
                               });
        return value;
    };
    const auto wanted = lower(text);
    auto       found  = Json::array();
    for (const auto& place : Places)
    {
        const auto* box = player.getStorage(place.id);
        if (!box || !closedReason(player, place.id).empty())
        {
            continue;
        }
        for (uint8 slot = 1; slot <= box->GetSize() && found.size() < 120; ++slot)
        {
            const auto* item = box->GetItem(slot);
            if (item && !item->isType(ITEM_CURRENCY) && lower(plainName(item->getName())).find(wanted) != std::string::npos)
            {
                auto row         = itemRow(*item, slot);
                row["container"] = place.id;
                row["place"]     = place.name;
                found.push_back(std::move(row));
            }
        }
    }
    return found;
}

nlohmann::json handheld::moveItem(CCharEntity& player, const ItemMove& move)
{
    uint32     moved = 0;
    const auto done  = [&](bool ok, const std::string& message) -> Json
    {
        Json out{ { "ok", ok }, { "message", message }, { "moved", moved } };
        if (placeOf(move.from) && placeOf(move.to))
        {
            out["changed"] = Json::array({ storageItems(player, move.from), storageItems(player, move.to) });
        }
        return out;
    };

    const auto* fromPlace = placeOf(move.from);
    const auto* toPlace   = placeOf(move.to);
    if (!fromPlace || !toPlace || move.from == move.to)
    {
        return done(false, "Choose a different container.");
    }
    for (const auto* place : { fromPlace, toPlace })
    {
        if (const auto reason = closedReason(player, place->id); !reason.empty())
        {
            return done(false, std::string(place->name) + ": " + reason + ".");
        }
    }
    if (player.isDead() || player.isInEvent() || player.isCrafting() || player.isFishing() || player.requestedZoneChange ||
        player.UContainer->GetType() != UCONTAINER_EMPTY)
    {
        return done(false, "Finish the current action in the game first.");
    }
    auto&       source = *player.getStorage(move.from);
    auto&       target = *player.getStorage(move.to);
    const auto* item   = move.slot >= 1 && move.slot <= source.GetSize() ? source.GetItem(static_cast<uint8>(move.slot)) : nullptr;
    if (!item || item->getID() != move.item || stampOf(*item) != move.stamp)
    {
        return done(false, "That stack changed in the game. Check the refreshed list.");
    }
    if (item->isType(ITEM_CURRENCY) || item->isBusy())
    {
        return done(false, std::string(heldReason(*item)) + ". Free this item in the game first.");
    }
    if (isWardrobe(move.to) && !item->isType(ITEM_EQUIPMENT) && !item->isType(ITEM_WEAPON))
    {
        return done(false, "Wardrobes only hold equipment.");
    }
    if (move.quantity < 1 || move.quantity > item->getQuantity())
    {
        return done(false, "Choose an amount that is in this stack.");
    }

    const uint16 id     = item->getID();
    const uint32 before = countOf(source, id) + countOf(target, id);
    const uint32 held   = countOf(source, id);
    const auto   send   = [&](uint32 quantity, uint8 slot) -> bool
    {
        GP_CLI_COMMAND_ITEM_MOVE packet{};
        packet.ItemNum    = quantity;
        packet.Category1  = static_cast<uint8>(move.from);
        packet.Category2  = static_cast<uint8>(move.to);
        packet.ItemIndex1 = static_cast<uint8>(move.slot);
        packet.ItemIndex2 = slot;
        if (!packet.validate(player.PSession, &player).valid())
        {
            return false;
        }
        packet.process(player.PSession, &player);
        moved = held - countOf(source, id);
        return true;
    };
    constexpr uint8 AnyFreeSlot = 82; // The client's own value for a move without a chosen slot

    bool allowed = true;
    if (move.quantity < item->getQuantity())
    {
        if (target.GetFreeSlotsCount() == 0)
        {
            return done(false, std::string(toPlace->name) + " needs one free slot for a split stack.");
        }
        allowed = send(move.quantity, AnyFreeSlot);
    }
    else
    {
        // Fill matching stacks first. Each step is the game's own transaction.
        for (uint8 slot = 1; allowed && item && item->getStackSize() > 1 && slot <= target.GetSize(); ++slot)
        {
            const auto* other = target.GetItem(slot);
            if (other && !other->isBusy() && other->getQuantity() < other->getStackSize() && sameContent(*item, *other))
            {
                allowed = send(item->getQuantity(), slot);
                item    = source.GetItem(static_cast<uint8>(move.slot));
            }
        }
        if (allowed && item && item->getID() == id)
        {
            if (target.GetFreeSlotsCount() > 0)
            {
                allowed = send(item->getQuantity(), AnyFreeSlot);
            }
            else if (moved == 0)
            {
                return done(false, std::string(toPlace->name) + " is full.");
            }
        }
    }
    if (countOf(source, id) + countOf(target, id) != before)
    {
        // Never expected. The stock handler moves rows and memory together.
        ShowErrorFmt("Companion move changed the item count: player {} item {} from {} to {}", player.id, id, move.from, move.to);
    }
    if (moved == 0)
    {
        return done(false, allowed ? "The game did not move this item. Check the refreshed lists." : "The game does not allow this move here.");
    }
    const auto amount = moved == 1 ? std::string("1 item") : std::to_string(moved) + " items";
    return done(true, moved < move.quantity ? "Moved " + amount + ". The rest stays because " + toPlace->name + " is full."
                                            : "Moved " + amount + " to " + toPlace->name + ".");
}

namespace
{
const CItemEquipment* gearItem(int id)
{
    return id > 0 && id < MAX_ITEMID ? xi::items::lookup<CItemEquipment>(static_cast<uint16>(id)) : nullptr;
}

// Equipment the character owns anywhere and a mate could copy. Reading another
// container never moves or equips the original.
sol::table ownedGear(CLuaBaseEntity* entity, int job, int level)
{
    auto        out    = ::lua.create_table();
    const auto* player = entity ? dynamic_cast<CCharEntity*>(entity->GetBaseEntity()) : nullptr;
    if (!player || !handheld::validJobLevel(job, level))
    {
        return out;
    }
    std::map<uint16, int> owned;
    for (const auto& place : Places)
    {
        const auto* box = player->getStorage(place.id);
        for (uint8 slot = 1; box && slot <= box->GetSize(); ++slot)
        {
            if (const auto* item = box->GetItem(slot); item && (item->isType(ITEM_EQUIPMENT) || item->isType(ITEM_WEAPON)))
            {
                ++owned[item->getID()];
            }
        }
    }
    for (const auto& [id, count] : owned)
    {
        const auto* item = gearItem(id);
        if (!item || level < item->getReqLvl() || !(item->getJobs() & (1U << (job - 1))))
        {
            continue;
        }
        auto row     = ::lua.create_table();
        row["id"]    = id;
        row["name"]  = plainName(item->getName());
        row["slots"] = item->getEquipSlotId();
        row["count"] = count;
        row["rare"]  = item->hasFlag(ItemFlag::Rare);
        row["level"] = item->getReqLvl();
        if (const auto* weapon = dynamic_cast<const CItemWeapon*>(item))
        {
            row["damage"] = weapon->getDamage();
            row["delay"]  = weapon->getDelay();
        }
        out.add(row);
    }
    return out;
}

bool hasDualWield(int job, int level, int subJob, int subLevel)
{
    const auto learns = [](int id, int atLevel)
    {
        if (id < 1 || id > handheld::lastEraJob)
        {
            return false;
        }
        return std::ranges::any_of(*traits::GetTraits(static_cast<xi::Job>(id)), [&](const auto& trait)
                                   {
                                       return trait->getID() == TRAIT_DUAL_WIELD && trait->getLevel() <= atLevel;
                                   });
    };
    return learns(job, level) || learns(subJob, subLevel);
}

// The same restrictions as the character's own equipment screen. Returns an
// empty string for an outfit that a mate of these jobs can wear.
std::string outfitProblem(const sol::table& items, int job, int level, int subJob, int subLevel)
{
    std::array<const CItemEquipment*, 16> gear{};
    for (int slot = 0; slot < static_cast<int>(gear.size()); ++slot)
    {
        const int id = items.get_or(slot, 0);
        if (id == 0)
        {
            continue;
        }
        gear[slot] = gearItem(id);
        if (!gear[slot] || !handheld::canWear(job, level, slot, gear[slot]->getReqLvl(), gear[slot]->getJobs(), gear[slot]->getEquipSlotId()))
        {
            return "One item cannot be worn by this job and level.";
        }
        for (int other = 0; other < slot; ++other)
        {
            if (gear[other] == gear[slot] && gear[slot]->hasFlag(ItemFlag::Rare))
            {
                return plainName(gear[slot]->getName()) + " is Rare and can only be worn once.";
            }
        }
    }
    for (int slot = 0; slot < static_cast<int>(gear.size()); ++slot)
    {
        for (int other = 0; gear[slot] && other < static_cast<int>(gear.size()); ++other)
        {
            if (other != slot && gear[other] && (gear[slot]->getRemoveSlotId() & (1U << other)))
            {
                return plainName(gear[slot]->getName()) + " leaves no room for " + plainName(gear[other]->getName()) + ".";
            }
        }
    }
    const auto* main = dynamic_cast<const CItemWeapon*>(gear[SLOT_MAIN]);
    if (const auto* off = gear[SLOT_SUB])
    {
        const auto* weapon = dynamic_cast<const CItemWeapon*>(off);
        const bool  shield = off->IsShield();
        const bool  grip   = weapon && !shield && weapon->getSkillType() == xi::SkillType::None;
        if (main && main->isHandToHand())
        {
            return "Hand-to-hand weapons use both hands.";
        }
        if (main && main->isTwoHanded() ? !grip : grip)
        {
            return grip ? "A grip needs a two-handed weapon." : "A two-handed weapon only leaves room for a grip.";
        }
        if (!shield && !grip && (!main || !hasDualWield(job, level, subJob, subLevel)))
        {
            return "A second weapon needs Dual Wield at this level.";
        }
    }
    const auto* ranged = dynamic_cast<const CItemWeapon*>(gear[SLOT_RANGED]);
    const auto* ammo   = dynamic_cast<const CItemWeapon*>(gear[SLOT_AMMO]);
    if (ranged && ammo && (ranged->getSkillType() != ammo->getSkillType() ||
                           (ammo->getSkillType() != xi::SkillType::Archery && ranged->getSubSkillType() != ammo->getSubSkillType())))
    {
        return "This ammunition does not fit the ranged weapon.";
    }
    return "";
}

class HandheldItems final : public CPPModule
{
    void OnInit() override
    {
        ::lua.set_function("HandheldOwnedGear", ownedGear);
        ::lua.set_function("HandheldOutfitProblem", outfitProblem);
    }
};
REGISTER_CPP_MODULE(HandheldItems);
} // namespace
