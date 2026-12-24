// SPDX-License-Identifier: GPL-3.0-or-later
// One-shot orders, advanced rules and resting for personal squadmates.
// The existing Trust AI tick calls in here. Nothing is scheduled or stored on
// its own, and an ordinary Trust or a mate without a profile returns at once.
#include "handheld_mate_rules.h"
#include "handheld_squad_db.h"

#include "common/logging.h"
#include "common/lua.h"
#include "map/ability.h"
#include "map/ai/ai_container.h"
#include "map/ai/controllers/trust_controller.h"
#include "map/ai/helpers/gambits_container.h"
#include "map/ai/states/ability_state.h"
#include "map/ai/states/magic_state.h"
#include "map/ai/states/mobskill_state.h"
#include "map/ai/states/range_state.h"
#include "map/ai/states/weaponskill_state.h"
#include "map/entities/char_entity.h"
#include "map/entities/trust_entity.h"
#include "map/items/item_weapon.h"
#include "map/lua/lua_base_entity.h"
#include "map/mobskill.h"
#include "map/notoriety_container.h"
#include "map/recast_container.h"
#include "map/spell.h"
#include "map/status_effect_container.h"
#include "map/utils/battleutils.h"
#include "map/utils/charutils.h"
#include "map/utils/moduleutils.h"
#include "map/weapon_skill.h"

#include <algorithm>
#include <array>
#include <string>
#include <tuple>
#include <unordered_map>

namespace handheld
{
// Defined beside the Trust controller, which calls them.
extern bool (*mateTick)(CTrustEntity& mate, timer::time_point tick);
extern bool (*mateEngages)(CTrustEntity& mate, CCharEntity& owner, bool ready);
extern void (*mateActs)(CBattleEntity& mate, const char* situation);
} // namespace handheld

namespace
{
using namespace std::chrono_literals;

// HH_PLAN is set by Lua only for a mate with a saved rule, order or behaviour.
constexpr auto PlanVar  = "HH_PLAN";
constexpr auto DrawVar  = "HH_DRAW";  // Join as soon as the owner draws, before the first swing
constexpr auto ReachVar = "HH_REACH"; // Only join a fight within this many yalms
constexpr auto SetsVar  = "HH_SETS";  // Has at least one situational outfit

struct MateState
{
    EntityId          self;
    timer::time_point nextThought{};
    timer::time_point nextRecovery{};
    uint32            restTicks = 0;
    uint8             untilHP   = 0;
    uint8             untilMP   = 0;
    bool              resting   = false;
    bool              midFight  = false;
};

// At most one entry per live mate. A dynamic entity's serial is never reused, so
// an entry left by an earlier mate in the same zone slot is replaced on sight.
std::unordered_map<uint32, MateState> states;

MateState& stateOf(CTrustEntity& mate)
{
    auto& state = states[mate.id];
    if (!(state.self == &mate))
    {
        state      = {};
        state.self = mate.entityId();
    }
    return state;
}

CTrustEntity* mateOf(CLuaBaseEntity* entity)
{
    auto* mate = entity ? dynamic_cast<CTrustEntity*>(entity->GetBaseEntity()) : nullptr;
    return mate && mate->GetLocalVar("HANDHELD_MATE") && mate->PMaster && !mate->released() ? mate : nullptr;
}

bool isBusy(CTrustEntity& mate)
{
    auto& ai = *mate.PAI;
    return ai.IsCurrentState<CMagicState>() || ai.IsCurrentState<CAbilityState>() || ai.IsCurrentState<CWeaponSkillState>() ||
           ai.IsCurrentState<CMobSkillState>() || ai.IsCurrentState<CRangeState>() || !ai.CanChangeState();
}

void stand(CTrustEntity& mate, MateState& state)
{
    if (state.resting)
    {
        state.resting = false;
        if (mate.animation == xi::Animation::Healing)
        {
            mate.animation = mate.PAI->IsEngaged() ? xi::Animation::Attack : xi::Animation::None;
            mate.updatemask |= UPDATE_HP;
        }
    }
}

// Recovery while kneeling follows the /heal effect: the first tick after twenty
// seconds, then every ten, growing with time and the mate's own healing gear.
bool keepResting(CTrustEntity& mate, MateState& state, timer::time_point tick)
{
    // Between fights, an enemy that only just noticed this mate is trouble too.
    const bool hunted   = !state.midFight && mate.PNotorietyContainer && mate.PNotorietyContainer->hasEnmity();
    const bool attacked = hunted || mate.LastAttacked + 5s > tick;
    const bool restored = mate.GetHPP() >= state.untilHP && (mate.GetMaxMP() == 0 || mate.GetMPP() >= state.untilMP);
    const bool behind   = distance(mate.loc.p, mate.PMaster->loc.p) > 18.0f || mate.loc.zone != mate.PMaster->loc.zone;
    if (attacked || restored || behind || !mate.CanRest())
    {
        stand(mate, state);
        return false;
    }
    if (tick >= state.nextRecovery)
    {
        state.nextRecovery = tick + 10s;
        const int level    = mate.GetMLevel();
        mate.addHP(10 + 3 * (level / 10) + static_cast<int>(state.restTicks) * (1 + mate.GetMaxHP() / 300) + mate.getMod(xi::Mod::HPHEAL));
        mate.addMP(12 + static_cast<int>(state.restTicks) * (1 + mate.getMod(xi::Mod::CLEAR_MIND)) + mate.getMod(xi::Mod::MPHEAL));
        mate.updatemask |= UPDATE_HP;
        ++state.restTicks;
    }
    return true;
}

bool onMateTick(CTrustEntity& mate, timer::time_point tick)
{
    if (mate.GetLocalVar(PlanVar) == 0)
    {
        return false;
    }
    auto& state = stateOf(mate);
    if (state.resting && keepResting(mate, state, tick))
    {
        return true;
    }
    // Think twice a second, and never on top of an action that is already running.
    if (tick < state.nextThought || isBusy(mate))
    {
        return false;
    }
    state.nextThought = tick + 500ms;

    const sol::protected_function think = ::lua["xi"]["handheldSquad"]["think"];
    if (!think.valid())
    {
        return false;
    }
    const auto result = think(CLuaBaseEntity(&mate), CLuaBaseEntity(mate.PMaster));
    if (!result.valid())
    {
        // A broken rule must not silence its mate. Fall back to the role's own behaviour until the next call.
        const sol::error error = result;
        ShowWarningFmt("Squad rules stopped for {}: {}", mate.packetName, error.what());
        mate.SetLocalVar(PlanVar, 0);
        return false;
    }
    return result.get_type() == sol::type::boolean && result.get<bool>();
}

bool onMateEngages(CTrustEntity& mate, CCharEntity& owner, bool ready)
{
    const auto reach = mate.GetLocalVar(ReachVar);
    if (!ready && !mate.GetLocalVar(DrawVar))
    {
        return false;
    }
    const auto* target = owner.GetBattleTarget();
    if (!target || (reach && distance(mate.loc.p, target->loc.p) > static_cast<float>(reach)))
    {
        return false;
    }
    if (auto& state = stateOf(mate); state.resting)
    {
        stand(mate, state);
    }
    return true;
}

// A saved outfit for a cast or weapon skill goes on just before it starts. The
// next thought after the action ends puts the normal outfit back.
void onMateActs(CBattleEntity& mate, const char* situation)
{
    if (!mate.GetLocalVar(SetsVar))
    {
        return;
    }
    const sol::protected_function wear = ::lua["xi"]["handheldSquad"]["wear"];
    if (!wear.valid())
    {
        return;
    }
    if (const auto result = wear(CLuaBaseEntity(&mate), situation); !result.valid())
    {
        const sol::error error = result;
        ShowWarningFmt("Squad outfits stopped for {}: {}", mate.packetName, error.what());
        mate.SetLocalVar(SetsVar, 0);
    }
}

uint32 secondsLeft(CBattleEntity& who, RECASTTYPE type, uint16 id)
{
    const auto* recast = who.PRecastContainer->GetRecast(type, static_cast<Recast>(id));
    if (!recast || recast->RecastTime <= 0s)
    {
        return 0;
    }
    const auto left = recast->TimeStamp + recast->RecastTime - timer::now();
    return left > 0s ? static_cast<uint32>(timer::count_seconds(left) + 1) : 0;
}

const gambits::TrustSkill_t* findSkill(CTrustEntity& mate, gambits::G_REACTION kind, int id)
{
    const auto& skills = static_cast<CTrustController*>(mate.PAI->GetController())->m_GambitsContainer->tp_skills;
    const auto  found  = std::ranges::find_if(skills, [&](const auto& skill)
                                              {
                                                  return skill.skill_type == kind && skill.skill_id == static_cast<uint32>(id);
                                              });
    return found == skills.end() ? nullptr : &*found;
}

bool hasAbility(const handheld::Trained& mate, CAbility& ability)
{
    if (ability.isPetAbility() || ability.getLevel() == 0)
    {
        return false;
    }
    return (ability.getJob() == mate.main && ability.getLevel() <= mate.level) ||
           (mate.subLevel && ability.getJob() == mate.sub && ability.getLevel() <= mate.subLevel);
}

// Salvage and Nyzul Isle lock actions by a status power, and a mate shares the locks of their owner.
auto lockPower(CBattleEntity& mate, xi::StatusEffect id) -> uint16
{
    const auto* lock = mate.StatusEffectContainer->GetStatusEffect(id);
    return lock ? lock->GetPower() : 0;
}
constexpr uint16 AbilitiesLocked    = 0x01;
constexpr uint16 WeaponSkillsLocked = 0x02;

using Answer = std::tuple<std::string, uint32>;

// Try one action now. The answer says what stands in the way, and a recast also
// says for how long. Nothing is queued here and no resource is spent on a refusal.
Answer act(CLuaBaseEntity* entity, const std::string& kind, int id, sol::optional<CLuaBaseEntity*> aim, sol::optional<bool> dry)
{
    auto* mate = mateOf(entity);
    if (!mate || mate->isDead() || !mate->loc.zone)
    {
        return { "gone", 0 };
    }
    auto* target = dynamic_cast<CBattleEntity*>(aim && *aim ? (*aim)->GetBaseEntity() : mate->GetBattleTarget());
    if (!target || target->loc.zone != mate->loc.zone || target->PBattlefield != mate->PBattlefield || target->PInstance != mate->PInstance)
    {
        return { "target", 0 };
    }
    if (mate->StatusEffectContainer->HasPreventActionEffect())
    {
        return { "helpless", 0 };
    }
    if (isBusy(*mate))
    {
        return { "busy", 0 };
    }
    auto*       controller = static_cast<CTrustController*>(mate->PAI->GetController());
    const float gap        = distance(mate->loc.p, target->loc.p);
    const auto  go         = [&](auto&& action) -> Answer
    {
        if (dry.value_or(false))
        {
            return { "ready", 0 };
        }
        stand(*mate, stateOf(*mate));
        return { action() ? "ok" : "blocked", 0 };
    };

    if (kind == "spell")
    {
        auto* spell = spell::GetSpell(static_cast<SpellID>(id));
        if (!spell || !handheld::learnsSpell(handheld::trainedAs(*mate), id))
        {
            return { "unknown", 0 };
        }
        if (mate->StatusEffectContainer->HasStatusEffect({ xi::StatusEffect::Silence, xi::StatusEffect::Mute }))
        {
            return { "silenced", 0 };
        }
        if (spell->getSpellGroup() > 0 && lockPower(*mate, xi::StatusEffect::Omerta) & (1 << (spell->getSpellGroup() - 1)))
        {
            return { "locked", 0 };
        }
        if (const auto wait = secondsLeft(*mate, RECAST_MAGIC, static_cast<uint16>(id)))
        {
            return { "recast", wait };
        }
        if (spell->getMPCost() > mate->health.mp)
        {
            return { "mp", 0 };
        }
        if (spell->getValidTarget() == TARGET_SELF)
        {
            target = mate;
        }
        if (!target->ValidTarget(mate, spell->getValidTarget()))
        {
            return { "target", 0 };
        }
        // The engine asks only players for a clear line of sight to cast. A rule must not
        // leave a hurt owner behind a tree uncured when an ordinary Trust would act.
        if (target != mate && gap > 20.5f)
        {
            return { "range", 0 };
        }
        return go([&]()
                  {
                      return controller->Cast(target->entityId(), static_cast<SpellID>(id));
                  });
    }
    if (mate->StatusEffectContainer->HasStatusEffect(xi::StatusEffect::Amnesia))
    {
        return { "amnesia", 0 };
    }
    const auto impairment = lockPower(*mate, xi::StatusEffect::Impairment);
    if ((kind == "ability" && impairment & AbilitiesLocked) || ((kind == "ws" || kind == "ms") && impairment & WeaponSkillsLocked))
    {
        return { "locked", 0 };
    }
    if (kind == "ability")
    {
        auto* ability = ability::GetAbility(static_cast<uint16>(id));
        if (!ability || !hasAbility(handheld::trainedAs(*mate), *ability))
        {
            return { "unknown", 0 };
        }
        if (const auto wait = secondsLeft(*mate, RECAST_ABILITY, ability->getID()))
        {
            return { "recast", wait };
        }
        if (ability->getValidTarget() == TARGET_SELF)
        {
            target = mate;
        }
        if (!target->ValidTarget(mate, ability->getValidTarget()))
        {
            return { "target", 0 };
        }
        if (target != mate && gap > std::max(ability->getRange(), 4.0f) + target->modelHitboxSize)
        {
            return { "range", 0 };
        }
        return go([&]()
                  {
                      return controller->Ability(target->entityId(), ability->getID());
                  });
    }
    if (kind == "ws" || kind == "ms")
    {
        const auto* skill = findSkill(*mate, kind == "ws" ? gambits::G_REACTION::WS : gambits::G_REACTION::MS, id);
        if (!skill)
        {
            return { "unknown", 0 };
        }
        if (mate->health.tp < 1000)
        {
            return { "tp", 0 };
        }
        auto*       weaponSkill = kind == "ws" ? battleutils::GetWeaponSkill(static_cast<uint16>(id)) : nullptr;
        auto*       mobSkill    = kind == "ms" ? battleutils::GetMobSkill(static_cast<uint16>(id)) : nullptr;
        const float range       = weaponSkill ? static_cast<float>(weaponSkill->getRange()) : mobSkill ? mobSkill->getDistance() : 0.0f;
        if (!weaponSkill && !mobSkill)
        {
            return { "unknown", 0 };
        }
        if (skill->valid_targets & (TARGET_SELF | TARGET_PLAYER_PARTY))
        {
            target = mate;
        }
        else if (target->allegiance == mate->allegiance || target->isDead())
        {
            return { "target", 0 };
        }
        else if (gap > std::max(range, 4.0f) + target->modelHitboxSize + mate->modelHitboxSize)
        {
            return { "range", 0 };
        }
        return go([&]()
                  {
                      onMateActs(*mate, "ws");
                      return weaponSkill ? controller->WeaponSkill(target->entityId(), weaponSkill->getID())
                                         : controller->MobSkill(target->entityId(), static_cast<uint16>(id), std::nullopt);
                  });
    }
    if (kind == "shot")
    {
        const auto* ranged = dynamic_cast<const CItemWeapon*>(mate->m_Weapons[SLOT_RANGED]);
        const auto* ammo   = dynamic_cast<const CItemWeapon*>(mate->m_Weapons[SLOT_AMMO]);
        if (!(ranged && ranged->isRanged()) && !(ammo && ammo->isThrowing()))
        {
            return { "unknown", 0 };
        }
        if (target->allegiance == mate->allegiance || target->isDead())
        {
            return { "target", 0 };
        }
        if (gap > 25.0f || !mate->CanSeeTarget(target))
        {
            return { "range", 0 };
        }
        return go([&]()
                  {
                      return controller->RangedAttack(target->entityId());
                  });
    }
    return { "unknown", 0 };
}

std::string plainName(std::string name)
{
    std::ranges::replace(name, '_', ' ');
    return name;
}

sol::table skills(CLuaBaseEntity* entity)
{
    auto out = ::lua.create_table();
    if (auto* mate = mateOf(entity))
    {
        for (const auto& skill : static_cast<CTrustController*>(mate->PAI->GetController())->m_GambitsContainer->tp_skills)
        {
            const bool weapon = skill.skill_type == gambits::G_REACTION::WS;
            auto*      ws     = weapon ? battleutils::GetWeaponSkill(static_cast<uint16>(skill.skill_id)) : nullptr;
            auto*      ms     = weapon ? nullptr : battleutils::GetMobSkill(static_cast<uint16>(skill.skill_id));
            if (!ws && !ms)
            {
                continue;
            }
            auto row    = ::lua.create_table();
            row["kind"] = weapon ? "ws" : "ms";
            row["id"]   = skill.skill_id;
            row["name"] = plainName(ws ? ws->getName() : ms->getName());
            row["opens"] = skill.primary != 0;
            out.add(row);
        }
    }
    return out;
}

const char* spellGroup(CSpell& spell)
{
    if (spell.isCure())
    {
        return "heal";
    }
    if (spell.getValidTarget() & TARGET_PLAYER_DEAD)
    {
        return "raise";
    }
    if (spell.isNa() || spell.getID() == SpellID::Erase)
    {
        return "remove";
    }
    if (spell.getSkillType() == xi::SkillType::ElementalMagic)
    {
        return "nuke";
    }
    if (spell.getValidTarget() & TARGET_ENEMY)
    {
        return "weaken";
    }
    return "support";
}

// Lists come from the saved jobs and levels, so rules can be written before a
// mate is called. A called mate may know less while its level is synced down.
handheld::Trained trainedFrom(int job, int level, int subJob, int subLevel)
{
    const bool valid = handheld::validJobLevel(job, level) && subJob >= 0 && subJob <= handheld::lastEraJob;
    return { static_cast<xi::Job>(valid ? job : 0), static_cast<uint8>(valid ? level : 0), static_cast<xi::Job>(valid ? subJob : 0),
             static_cast<uint8>(valid ? std::clamp(subLevel, 0, 75) : 0) };
}

sol::table spells(int job, int level, int subJob, int subLevel)
{
    auto       out     = ::lua.create_table();
    const auto trained = trainedFrom(job, level, subJob, subLevel);
    for (int id = 1; id < static_cast<int>(MAX_SPELL_ID); ++id)
    {
        auto* spell = spell::GetSpell(static_cast<SpellID>(id));
        if (!spell || !handheld::learnsSpell(trained, id))
        {
            continue;
        }
        auto row     = ::lua.create_table();
        row["id"]    = id;
        row["name"]  = plainName(spell->getName());
        row["mp"]    = spell->getMPCost();
        row["group"] = spellGroup(*spell);
        out.add(row);
    }
    return out;
}

sol::table abilities(int job, int level, int subJob, int subLevel)
{
    auto       out     = ::lua.create_table();
    const auto trained = trainedFrom(job, level, subJob, subLevel);
    for (const auto owner : { trained.main, trained.sub })
    {
        if (owner == xi::Job::NONE || (owner == trained.sub && out.size() > 0 && trained.sub == trained.main))
        {
            continue;
        }
        for (auto* ability : ability::GetAbilities(owner))
        {
            if (ability && ability->getJob() == owner && hasAbility(trained, *ability))
            {
                auto row    = ::lua.create_table();
                row["id"]   = ability->getID();
                row["name"] = plainName(ability->getName());
                out.add(row);
            }
        }
    }
    return out;
}

// The learned elemental spell the target resists least. An element that the
// target absorbs or annuls is never chosen, even when nothing else is ready.
int bestNuke(CLuaBaseEntity* entity, CLuaBaseEntity* aim)
{
    auto* mate   = mateOf(entity);
    auto* target = aim ? dynamic_cast<CBattleEntity*>(aim->GetBaseEntity()) : nullptr;
    if (!mate || !target)
    {
        return 0;
    }
    struct Element
    {
        xi::Mod rank, absorb, annul;
    };
    static constexpr std::array<Element, 6> elements{ {
        { xi::Mod::FIRE_RES_RANK, xi::Mod::FIRE_ABSORB, xi::Mod::FIRE_NULL },
        { xi::Mod::ICE_RES_RANK, xi::Mod::ICE_ABSORB, xi::Mod::ICE_NULL },
        { xi::Mod::WIND_RES_RANK, xi::Mod::WIND_ABSORB, xi::Mod::WIND_NULL },
        { xi::Mod::EARTH_RES_RANK, xi::Mod::EARTH_ABSORB, xi::Mod::EARTH_NULL },
        { xi::Mod::THUNDER_RES_RANK, xi::Mod::LTNG_ABSORB, xi::Mod::LTNG_NULL },
        { xi::Mod::WATER_RES_RANK, xi::Mod::WATER_ABSORB, xi::Mod::WATER_NULL },
    } };
    int best = 0, bestRank = 0, bestCost = 0;
    const auto trained = handheld::trainedAs(*mate);
    for (int id = 1; id < static_cast<int>(MAX_SPELL_ID); ++id)
    {
        auto* spell = spell::GetSpell(static_cast<SpellID>(id));
        if (!spell || spell->getSkillType() != xi::SkillType::ElementalMagic || spell->getRadius() > 0 ||
            !(spell->getValidTarget() & TARGET_ENEMY) || spell->getElement() < 1 || spell->getElement() > elements.size() ||
            spell->getMPCost() > mate->health.mp || !handheld::learnsSpell(trained, id) ||
            secondsLeft(*mate, RECAST_MAGIC, static_cast<uint16>(id)))
        {
            continue;
        }
        const auto& element = elements[spell->getElement() - 1];
        if (target->getMod(element.absorb) > 0 || target->getMod(element.annul) > 0)
        {
            continue;
        }
        const int rank = target->getMod(element.rank);
        const int cost = spell->getMPCost();
        if (!best || rank < bestRank || (rank == bestRank && cost > bestCost))
        {
            best     = id;
            bestRank = rank;
            bestCost = cost;
        }
    }
    return best;
}

// Kneel until the given percentages return. Being attacked, falling behind the
// owner or receiving an order stands the mate up, and a new rest has to wait.
bool rest(CLuaBaseEntity* entity, bool on, sol::optional<int> untilHP, sol::optional<int> untilMP)
{
    auto* mate = mateOf(entity);
    if (!mate || mate->isDead())
    {
        return false;
    }
    auto& state = stateOf(*mate);
    if (!on)
    {
        stand(*mate, state);
        return true;
    }
    const auto now = timer::now();
    const bool hunted = !mate->PMaster->PAI->IsEngaged() && mate->PNotorietyContainer && mate->PNotorietyContainer->hasEnmity();
    if (state.resting || hunted || isBusy(*mate) || !mate->CanRest() || mate->LastAttacked + 10s > now)
    {
        return state.resting;
    }
    mate->PAI->PathFind->Clear();
    state.resting      = true;
    state.midFight     = mate->PMaster->PAI->IsEngaged();
    state.restTicks    = 0;
    state.nextRecovery = now + 20s;
    state.untilHP      = static_cast<uint8>(std::clamp(untilHP.value_or(95), 0, 100));
    state.untilMP      = static_cast<uint8>(std::clamp(untilMP.value_or(95), 0, 100));
    mate->animation    = xi::Animation::Healing;
    mate->updatemask |= UPDATE_HP;
    return true;
}

// The owner's own learned spell, with the job, level, MP and recast it needs.
bool ownerCanCast(CLuaBaseEntity* entity, int id)
{
    auto* owner = entity ? dynamic_cast<CCharEntity*>(entity->GetBaseEntity()) : nullptr;
    auto* spell = id > 0 && id < static_cast<int>(MAX_SPELL_ID) ? spell::GetSpell(static_cast<SpellID>(id)) : nullptr;
    return owner && spell && !owner->isDead() && charutils::hasSpell(owner, static_cast<uint16>(id)) && spell::CanUseSpell(owner, spell) &&
           spell->getMPCost() <= owner->health.mp && !secondsLeft(*owner, RECAST_MAGIC, static_cast<uint16>(id)) &&
           !owner->StatusEffectContainer->HasStatusEffect({ xi::StatusEffect::Silence, xi::StatusEffect::Mute });
}

bool isResting(CLuaBaseEntity* entity)
{
    auto* mate = mateOf(entity);
    return mate && stateOf(*mate).resting;
}

class HandheldTactics final : public CPPModule
{
    void OnInit() override
    {
        ::lua.set_function("HandheldMateAct", act);
        ::lua.set_function("HandheldMateSkills", skills);
        ::lua.set_function("HandheldJobSpells", spells);
        ::lua.set_function("HandheldJobAbilities", abilities);
        ::lua.set_function("HandheldMateBestNuke", bestNuke);
        ::lua.set_function("HandheldMateRest", rest);
        ::lua.set_function("HandheldMateIsResting", isResting);
        ::lua.set_function("HandheldOwnerCanCast", ownerCanCast);
        handheld::mateTick    = onMateTick;
        handheld::mateEngages = onMateEngages;
        handheld::mateActs    = onMateActs;
    }
};
REGISTER_CPP_MODULE(HandheldTactics);
} // namespace
