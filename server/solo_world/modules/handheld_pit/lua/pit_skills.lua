-----------------------------------
-- Local Pankration: feral skills.
--
-- Costs come from the server's own table (Shoya's Feral Skills Guide). What
-- a skill does in a match was never published. The effects below are XI: Forever
-- Offline's (pankration_skills.lua, GPL-3.0). Job, scroll and dice skills have no
-- effect there or here, so a screener refuses to teach them instead of taking a plate.
-----------------------------------
require('modules/module_utils')

xi.handheldPit = xi.handheldPit or {}
local pit = xi.handheldPit

pit.SKILL_CAP      = 50
pit.EQUIPPED_SLOTS = 5
local LEAST_SHARE  = 50 -- percent of its strength that a growing skill has at level 0
local HIT_CHANCE   = 15 -- percent, for effects added to a hit

local function mods(...)
    local list, args = {}, { ... }
    for i = 1, #args, 2 do list[#list + 1] = { args[i], args[i + 1] } end
    return { kind = 'mods', mods = list }
end

local function buff(effect, power) return { kind = 'buff', effect = effect, power = power } end
local function status(effect, power, duration) return { kind = 'status', effect = effect, power = power, duration = duration } end
local function damage(element, power, drain) return { kind = 'damage', element = element, power = power, drain = drain } end

local effects =
{
    HP_MAX_50 = mods('HP', 50), HP_MAX_BONUS = mods('HP', 150), HP_MAX_15PCT = mods('HPP', 15), HP_MAX_RATE_BONUS = mods('HPP', 25),
    MP_MAX_50 = mods('MP', 50), MP_MAX_BONUS = mods('MP', 100), MP_MAX_15PCT = mods('MPP', 15), MP_MAX_RATE_BONUS = mods('MPP', 25),
    ATTACK_BONUS = mods('ATTP', 25), ATTACK_15PCT = mods('ATTP', 15), DEFENSE_BONUS = mods('DEFP', 25), DEFENSE_15PCT = mods('DEFP', 15),
    MAGIC_ATTACK_BONUS = mods('MATT', 25), MAGIC_ATTACK_15PCT = mods('MATT', 15), MAGIC_DEFENSE_BONUS = mods('MDEF', 25), MAGIC_DEFENSE_15PCT = mods('MDEF', 15),
    NEUTRAL_ATTACK_BONUS = mods('MATT', 25), NEUTRAL_ATTACK_15PCT = mods('MATT', 15),
    ACCURACY_BONUS = mods('ACC', 30), ACCURACY_15PCT = mods('ACC', 15), MAGIC_ACCURACY_BONUS = mods('MACC', 30), MAGIC_ACCURACY_15PCT = mods('MACC', 15),
    EVASION_BONUS = mods('EVA', 30), EVASION_15PCT = mods('EVA', 15), CRITICAL_HIT_RATE_BONUS = mods('CRITHITRATE', 15), CRITICAL_HIT_RATE_10PCT = mods('CRITHITRATE', 10),
    INTERRUPTION_RATE_BONUS = mods('SPELLINTERRUPT', 40), INTERRUPTION_RATE_25PCT = mods('SPELLINTERRUPT', 25),
    AUTO_REGEN = mods('REGEN', 10), AUTO_REGEN_5 = mods('REGEN', 5), AUTO_REFRESH = mods('REFRESH', 8), AUTO_REFRESH_5 = mods('REFRESH', 5),
    AUTO_REGAIN = mods('REGAIN', 50), AUTO_REGAIN_3 = mods('REGAIN', 30), STORE_TP = mods('STORETP', 20), STORE_TP_10PCT = mods('STORETP', 10),
    DOUBLE_ATTACK = mods('DOUBLE_ATTACK', 25), DOUBLE_ATTACK_RATE_15PCT = mods('DOUBLE_ATTACK', 15), TRIPLE_ATTACK = mods('TRIPLE_ATTACK', 20), TRIPLE_ATTACK_RATE_15PCT = mods('TRIPLE_ATTACK', 15),
    SUBTLE_BLOW = mods('SUBTLE_BLOW', 25), SUBTLE_BLOW_RATE_15PCT = mods('SUBTLE_BLOW', 15), ATTACK_SPEED_BONUS = mods('HASTE_GEAR', 2500), ATTACK_SPEED_50 = mods('HASTE_GEAR', 500),
    MAGIC_CASTING_SPEED_BONUS = mods('FASTCAST', 20), MAGIC_CASTING_SPEED_15PCT = mods('FASTCAST', 15),
    DAMAGE_RESISTANCE_BONUS = mods('DMGPHYS', -2000), DAMAGE_RESISTANCE_15PCT = mods('DMGPHYS', -1500),
    MAGIC_DAMAGE_RESISTANCE_BONUS = mods('DMGMAGIC', -2000), MAGIC_DAMAGE_RESISTANCE_15PCT = mods('DMGMAGIC', -1500),
    BREATH_DAMAGE_RESISTANCE_BONUS = mods('DMGBREATH', -2000), BREATH_DAMAGE_RESISTANCE_15PCT = mods('DMGBREATH', -1500),

    INSTANT_PROTECT = buff('PROTECT', 50), INSTANT_SHELL = buff('SHELL', 2000), INSTANT_HASTE = buff('HASTE', 1500), INSTANT_BLINK = buff('BLINK', 3),
    INSTANT_STONESKIN = buff('STONESKIN', 200), INSTANT_PHALANX = buff('PHALANX', 20), INSTANT_AQUAVEIL = buff('AQUAVEIL', 3),
    INSTANT_BLAZE_SPIKES = buff('BLAZE_SPIKES', 15), INSTANT_ICE_SPIKES = buff('ICE_SPIKES', 15), INSTANT_SHOCK_SPIKES = buff('SHOCK_SPIKES', 15), INSTANT_DREAD_SPIKES = buff('DREAD_SPIKES', 50),

    POISONING_ATTACK = status('POISON', 5, 60), SLEEP_ATTACK = status('SLEEP_I', 1, 20), PARALYZING_ATTACK = status('PARALYSIS', 20, 60), BLINDING_ATTACK = status('BLINDNESS', 20, 60),
    BINDING_ATTACK = status('BIND', 1, 20), SILENCING_ATTACK = status('SILENCE', 1, 30), GRAVITY_ATTACK = status('WEIGHT', 25, 30), SLOWING_ATTACK = status('SLOW', 1500, 60),
    STUN_ATTACK = status('STUN', 1, 4), PETRIFYING_ATTACK = status('PETRIFICATION', 1, 10), VIRAL_ATTACK = status('PLAGUE', 5, 60), CURSE_ATTACK = status('CURSE_I', 20, 60),
    AMNESIA_ATTACK = status('AMNESIA', 1, 30), DIA_ATTACK = status('DEFENSE_DOWN', 10, 60), BIO_ATTACK = status('ATTACK_DOWN', 10, 60), TERRORIZING_ATTACK = status('TERROR', 1, 5),
    DISPELLING_ATTACK = { kind = 'dispel' },
    DRAINING_ATTACK = damage('DARK', 20, 'HP'), ASPIR_ATTACK = damage('DARK', 15, 'MP'), TP_DRAIN_ATTACK = damage('DARK', 100, 'TP'),
}

local stats = set{ 'STR', 'DEX', 'VIT', 'AGI', 'INT', 'MND', 'CHR' }
local elements = { FIRE = 'FIRE', ICE = 'ICE', WIND = 'WIND', EARTH = 'EARTH', LIGHTNING = 'THUNDER', WATER = 'WATER', LIGHT = 'LIGHT', DARKNESS = 'DARK' }
local magic =
{
    HEALING_MAGIC = 'HEALING', DIVINE_MAGIC = 'DIVINE', ENHANCING_MAGIC = 'ENHANCE', ENFEEBLING_MAGIC = 'ENFEEBLE', ELEMENTAL_MAGIC = 'ELEM',
    DARK_MAGIC = 'DARK', SINGING = 'SINGING', NINJUTSU = 'NINJUTSU', SUMMONING_MAGIC = 'SUMMONING', BLUE_MAGIC = 'BLUE',
}
local resists =
{
    POISON = 'POISONRES', SLEEP = 'SLEEPRES', BLIND = 'BLINDRES', SLOW = 'SLOWRES', PARALYSIS = 'PARALYZERES', BIND = 'BINDRES',
    SILENCE = 'SILENCERES', PETRIFICATION = 'PETRIFYRES', GRAVITY = 'GRAVITYRES', VIRUS = 'VIRUSRES',
}

-- The effect at full strength for a skill name, or nil if the skill does nothing in a match.
local function named(name)
    if effects[name] then return effects[name] end
    local stat, kind = string.match(name, '^(%u%u%u)_(.+)$')
    if stat and stats[stat] and (kind == 'BONUS' or kind == '25') then return mods(stat, kind == 'BONUS' and 30 or 25) end
    if string.match(name, '^%u+_KILLER$') and xi.mod[name] then return mods(name, 10) end
    local resisted = string.match(name, '^RESIST_(%u+)$')
    if resisted and resists[resisted] then return mods(resists[resisted], 20) end
    local bar = string.match(name, '^INSTANT_(BAR%u+)$')
    if bar and xi.effect[bar] then return buff(bar, 60) end
    for prefix, mod in pairs(magic) do
        if name == prefix .. '_BONUS' then return mods(mod, 30) end
        if name == prefix .. '_SKILL_10PCT' then return mods(mod, 10) end
    end
    local strong, weak = string.match(name, '^(%u+)_BONUS_(%u+)_PENALTY$')
    if strong and elements[strong] and elements[weak] then return mods(elements[strong] .. '_MEVA', 30, elements[weak] .. '_MEVA', -30) end
    strong, weak = string.match(name, '^(%u+)_2_(%u+)_2$')
    if strong and elements[strong] and elements[weak] then return mods(elements[strong] .. '_RES_RANK', 2, elements[weak] .. '_RES_RANK', -2) end
    local element, rest = string.match(name, '^(%u+)_([%u%d_]+)$')
    if element and elements[element] then
        local key = elements[element]
        if rest == 'ATTACK_BONUS' then return mods(key .. '_MAB', 25) end
        if rest == 'ATTACK_15PCT' then return mods(key .. '_MAB', 15) end
        if rest == 'RESISTANCE_BONUS' then return mods(key .. '_MEVA', 40) end
        if rest == 'RESISTANCE_2' then return mods(key .. '_RES_RANK', 2) end
    end
    local added, fixed = string.match(name, '^ADDITIONAL_(%u+)_DAMAGE(_?%d*)$')
    if added and elements[added] then return damage(elements[added], fixed == '_25' and 25 or 40) end
end

-----------------------------------
-- Names, costs and levels
-----------------------------------
local names
pit.skillKey = function(id)
    if not names then
        names = {}
        for name, value in pairs(xi.pankration.feralSkill) do names[value] = name end
    end
    return names[id]
end

pit.skillName = function(id)
    return (string.gsub(pit.word(xi.pankration.feralSkill, id), '(%d+)pct', '%1%%'))
end

-- Feral points, or nil for a skill that no plate teaches.
pit.skillCost = function(id)
    local entry = xi.data.pankration.feralSkills[id]
    return entry and entry.fp > 0 and entry.fp < 99 and entry.fp or nil
end

-- The server's table marks no skill as growing yet. On retail all of them do, except
-- those with a number in their name and the job, scroll, dice and supply skills.
pit.skillGrows = function(id)
    local name = pit.skillKey(id)
    if not name or not xi.data.pankration.feralSkills[id] or string.find(name, '%d') then return false end
    return not (string.find(name, 'JOB_', 1, true) or string.find(name, '^RESIST_') or string.find(name, '_SCROLLS$') or name == 'CORSAIR_DICE' or name == 'NINJA_TOOL_SUPPLY')
end

local function round(value)
    return value < 0 and -math.floor(-value + 0.5) or math.floor(value + 0.5)
end

-- The effect at the given skill level, or nil.
pit.skillEffect = function(id, level)
    local name = pit.skillKey(id)
    local full = name and named(name)
    if not full then return nil end
    local percent = 100
    if pit.skillGrows(id) then percent = LEAST_SHARE + (100 - LEAST_SHARE) * pit.clamp(level or 0, 0, pit.SKILL_CAP) / pit.SKILL_CAP end
    local function scale(value)
        local scaled = round(value * percent / 100)
        return scaled ~= 0 and scaled or value > 0 and 1 or -1
    end
    local effect = { kind = full.kind, effect = full.effect, element = full.element, drain = full.drain, duration = full.duration }
    if full.mods then
        effect.mods = {}
        for _, entry in ipairs(full.mods) do effect.mods[#effect.mods + 1] = { entry[1], scale(entry[2]) } end
    end
    if full.power then effect.power = full.kind == 'status' and full.power or scale(full.power) end
    if full.kind == 'status' or full.kind == 'dispel' or full.kind == 'damage' then effect.chance = scale(HIT_CHANCE) end
    return effect
end

-- One formula for every family: 42 feral points at level 1, 140 at level 50.
pit.capacity = function(level)
    return 40 + 2 * level
end

pit.copySkills = function(skills)
    local copy = {}
    for slot = 1, pit.FERAL_SLOTS do
        local skill = (skills or {})[slot] or {}
        copy[slot] = { skillId = skill.skillId or 0, level = skill.level or 0 }
    end
    return copy
end

-- The skill a monster was captured with costs nothing.
pit.pointsUsed = function(skills)
    local used = 0
    for slot, skill in ipairs(skills) do
        if slot ~= pit.INNATE_SLOT and skill.skillId > 0 then used = used + (pit.skillCost(skill.skillId) or 0) end
    end
    return used
end

pit.skillLines = function(monster)
    local lines, skills = {}, pit.copySkills(monster.feralSkills)
    for slot, skill in ipairs(skills) do
        if skill.skillId > 0 then
            local where = slot == pit.INNATE_SLOT and 'Innate' or slot == pit.EXTRA_SLOT and 'Extra slot' or 'Slot ' .. slot
            lines[#lines + 1] = string.format('%s: %s%s%s.', where, pit.skillName(skill.skillId),
                pit.skillGrows(skill.skillId) and ', level ' .. skill.level or '', pit.skillEffect(skill.skillId, skill.level) and '' or ', no use in a match')
        end
    end
    lines[#lines + 1] = string.format('Feral points: %d of %d used.', pit.pointsUsed(skills), pit.capacity(monster.level))
    return lines
end

-----------------------------------
-- In a match
-----------------------------------
local added = {} -- effects added to a Pit monster's hits, by its entity ID
local health = set{ 'HP', 'HPP', 'MP', 'MPP' }

-- Puts the skills on a monster. The result tells removeSkills what to take off again,
-- because the next match uses the same two entities.
pit.applySkills = function(mob, skills, seconds)
    local applied, hits, fill = { mods = {}, buffs = {} }, {}, false
    for _, skill in ipairs(skills or {}) do
        local effect = skill.skillId > 0 and pit.skillEffect(skill.skillId, skill.level)
        if effect and effect.kind == 'mods' then
            for _, entry in ipairs(effect.mods) do
                mob:addMod(xi.mod[entry[1]], entry[2])
                applied.mods[#applied.mods + 1] = entry
                fill = fill or health[entry[1]] ~= nil
            end
        elseif effect and effect.kind == 'buff' then
            mob:addStatusEffect(xi.effect[effect.effect], { power = effect.power, duration = seconds, origin = mob })
            applied.buffs[#applied.buffs + 1] = effect.effect
        elseif effect then
            hits[#hits + 1] = effect
        end
    end
    if fill then
        mob:updateHealth()
        mob:setHP(mob:getMaxHP())
        mob:setMP(mob:getMaxMP())
    end
    added[mob:getID()] = #hits > 0 and hits or nil
    mob:setMobMod(xi.mobMod.ADD_EFFECT, #hits > 0 and 1 or 0)
    return applied
end

pit.removeSkills = function(mob, applied)
    added[mob:getID()] = nil
    mob:setMobMod(xi.mobMod.ADD_EFFECT, 0)
    for _, entry in ipairs(applied and applied.mods or {}) do mob:delMod(xi.mod[entry[1]], entry[2]) end
    for _, name in ipairs(applied and applied.buffs or {}) do mob:delStatusEffect(xi.effect[name]) end
    mob:updateHealth()
end

local module = Module:new('handheld_pit_skills')

module:addOverride('xi.zones.The_Colosseum.mobs.Pit_Monster.onAdditionalEffect', function(mob, target, damageDealt)
    local hits = added[mob:getID()]
    if not hits then return 0, 0, 0 end
    local effect = hits[math.randomInt(1, #hits)]
    if effect.kind == 'status' then
        return xi.combat.action.executeAddEffectEnfeeblement(mob, target,
            { chance = effect.chance, effectId = xi.effect[effect.effect], power = effect.power, duration = effect.duration })
    elseif effect.kind == 'dispel' then
        return xi.combat.action.executeAddEffectDispel(mob, target, { chance = effect.chance })
    end
    local hit = { chance = effect.chance, basePower = effect.power, attackType = xi.attackType.MAGICAL, magicalElement = xi.element[effect.element], canResist = true, lowestResist = 0.5 }
    if effect.drain then
        hit['drain' .. effect.drain] = true
        hit.animation = xi.subEffect[effect.drain .. '_DRAIN']
    end
    return xi.combat.action.executeAddEffectDamage(mob, target, hit)
end)

return module
