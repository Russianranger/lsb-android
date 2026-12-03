// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "common/cbasetypes.h"
#include "common/types/fn.h"

namespace handheld
{
// Serializes a dispatch, dismissal from the roster, or profile/outfit update
// against other changes to the same character's slot. Work runs in a transaction.
bool withHomeMate(uint32 owner, uint8 slot, FnRef<void(uint8) const> work);

// Returns the resulting level, using the same experience curve and level-75 cap
// for combat and ventures. The caller controls its transaction.
uint8 awardMateXp(uint32 owner, uint8 slot, uint8 job, uint32 gain, bool ventureClaim);
}
