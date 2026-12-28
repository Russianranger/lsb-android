// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "common/cbasetypes.h"
#include "common/types/fn.h"
#include "data/enums/job.h"

class CTrustEntity;

namespace handheld
{
// Serializes a dispatch, dismissal from the roster, or profile/outfit update
// against other changes to the same character's slot. Work runs in a transaction.
bool withHomeMate(uint32 owner, uint8 slot, FnRef<void(uint8) const> work);

// Returns the resulting level, using the same experience curve for combat and
// ventures. Combat keeps the level-75 limit it has always used: a mate fights at
// no more than its owner's current level, and experience earned beside the owner
// is never taken back. A venture adds nothing above the level its owner has
// unlocked, and leaves a mate that is already past it untouched. The caller
// controls its transaction.
uint8 awardMateXp(uint32 owner, uint8 slot, uint8 job, uint32 gain, bool ventureClaim, uint8 levelCap = 75);

// The jobs and levels that decide what a personal mate knows, called or not.
struct Trained
{
    xi::Job main;
    uint8   level;
    xi::Job sub;
    uint8   subLevel;
};
Trained trainedAs(const CTrustEntity& mate);

// Spells a personal mate may use: its own jobs at its own levels, without spells
// that need a stance, a set or another system this release does not offer.
bool learnsSpell(const Trained& mate, int id);

// The character's own limit-break ceiling, from 1 to 75. Level sync, the current
// job and temporary restrictions do not change it.
uint8 earnedLevelCap(uint32 owner);
}
