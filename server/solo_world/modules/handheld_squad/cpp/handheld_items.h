// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "common/cbasetypes.h"

#include <nlohmann/json.hpp>
#include <string>

class CCharEntity;

namespace handheld
{
// Everything below runs on the map thread with the live character. Moves go
// through the same packet handler as a drag and drop in the game's own menu.
nlohmann::json storageList(const CCharEntity& player);
nlohmann::json storageItems(const CCharEntity& player, int container); // null for a container that is not offered
nlohmann::json storageSearch(const CCharEntity& player, const std::string& text); // open containers only, at most 120 rows

struct ItemMove
{
    int         from;
    int         slot;
    int         item;
    std::string stamp; // Identifies one stack and its quantity, as last shown to the player
    uint32      quantity;
    int         to;
};
// Returns ok, message, moved and the two containers that changed.
nlohmann::json moveItem(CCharEntity& player, const ItemMove& move);
} // namespace handheld
