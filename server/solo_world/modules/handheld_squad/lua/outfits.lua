-----------------------------------
-- Outfits for combat, idling, resting, casting and weapon skills, with a ranked
-- and explained suggestion. Only base item IDs are saved. A mate wears a copy of
-- the item's template, so the original stays with its owner and nothing new is
-- ever created, traded or consumed.
-----------------------------------
require('modules/module_utils')
xi.handheldSquad = xi.handheldSquad or {}
local squad = xi.handheldSquad
squad.actions, squad.reads, squad.chat = squad.actions or {}, squad.reads or {}, squad.chat or {}

local sets =
{
    { id = 'combat', title = 'Combat' },
    { id = 'idle',   title = 'Idle' },
    { id = 'rest',   title = 'Resting' },
    { id = 'cast',   title = 'Casting' },
    { id = 'ws',     title = 'Weapon skills' },
}
local setTitle = {}
for _, entry in ipairs(sets) do setTitle[entry.id] = entry.title end

local pieces = { [0] = 'Main', 'Sub', 'Ranged', 'Ammo', 'Head', 'Body', 'Hands', 'Legs', 'Feet', 'Neck', 'Waist', 'Left ear', 'Right ear', 'Left ring', 'Right ring', 'Back' }
local twins = { [11] = 12, [12] = 11, [13] = 14, [14] = 13 }

-----------------------------------
-- Scoring. Each weight is the worth of one point of that modifier. Haste and
-- damage reduction are stored in hundredths of a percent.
-----------------------------------
local m = xi.mod
local names =
{
    [m.HP] = 'HP', [m.MP] = 'MP', [m.STR] = 'STR', [m.DEX] = 'DEX', [m.VIT] = 'VIT', [m.AGI] = 'AGI', [m.INT] = 'INT', [m.MND] = 'MND', [m.CHR] = 'CHR',
    [m.DEF] = 'DEF', [m.EVA] = 'Evasion', [m.ATT] = 'Attack', [m.ACC] = 'Accuracy', [m.RATT] = 'Ranged attack', [m.RACC] = 'Ranged accuracy',
    [m.MATT] = 'Magic attack', [m.MACC] = 'Magic accuracy', [m.HASTE_GEAR] = 'Haste', [m.DOUBLE_ATTACK] = 'Double attack', [m.TRIPLE_ATTACK] = 'Triple attack',
    [m.CRITHITRATE] = 'Critical hits', [m.STORETP] = 'Store TP', [m.ENMITY] = 'Enmity', [m.FASTCAST] = 'Fast cast', [m.CURE_POTENCY] = 'Cure potency',
    [m.REFRESH] = 'Refresh', [m.REGEN] = 'Regen', [m.MPHEAL] = 'MP while resting', [m.HPHEAL] = 'HP while resting', [m.CLEAR_MIND] = 'Clear Mind',
    [m.ELEM] = 'Elemental skill', [m.HEALING] = 'Healing skill', [m.ENHANCE] = 'Enhancing skill', [m.ENFEEBLE] = 'Enfeebling skill',
    [m.SINGING] = 'Singing', [m.WIND] = 'Wind instrument', [m.STRING] = 'String instrument', [m.SUMMONING] = 'Summoning skill', [m.BLUE] = 'Blue magic skill',
    [m.DMG] = 'Damage taken', [m.DMGPHYS] = 'Physical damage taken', [m.MOVE_SPEED_GEAR_BONUS] = 'Movement speed', [m.SPELLINTERRUPT] = 'Spell interruption',
}
local percent = { [m.HASTE_GEAR] = 100, [m.DMG] = 100, [m.DMGPHYS] = 100 }

local weights =
{
    melee = { [m.STR] = 1.1, [m.DEX] = 1.0, [m.ATT] = 0.9, [m.ACC] = 1.2, [m.HASTE_GEAR] = 0.05, [m.DOUBLE_ATTACK] = 3.5, [m.TRIPLE_ATTACK] = 5, [m.CRITHITRATE] = 3,
        [m.STORETP] = 1.2, [m.AGI] = 0.2, [m.VIT] = 0.15, [m.DEF] = 0.08, [m.HP] = 0.04, [m.EVA] = 0.05 },
    ranged = { [m.AGI] = 1.1, [m.STR] = 0.9, [m.RACC] = 1.2, [m.RATT] = 0.9, [m.STORETP] = 1.2, [m.DEX] = 0.2, [m.ENMITY] = -0.4, [m.HP] = 0.04, [m.DEF] = 0.05 },
    tank = { [m.VIT] = 1.0, [m.DEF] = 0.45, [m.HP] = 0.16, [m.ENMITY] = 2.4, [m.EVA] = 0.4, [m.DMG] = -0.06, [m.DMGPHYS] = -0.05, [m.HASTE_GEAR] = 0.035,
        [m.ACC] = 0.5, [m.STR] = 0.3, [m.AGI] = 0.3, [m.ATT] = 0.2, [m.MND] = 0.15 },
    nuke = { [m.INT] = 1.5, [m.MATT] = 2.2, [m.MACC] = 1.6, [m.ELEM] = 0.8, [m.FASTCAST] = 1.6, [m.MP] = 0.12, [m.CLEAR_MIND] = 1, [m.MPHEAL] = 0.6,
        [m.REFRESH] = 10, [m.ENMITY] = -0.8, [m.HP] = 0.04, [m.DEF] = 0.04 },
    heal = { [m.MND] = 1.3, [m.HEALING] = 1.0, [m.CURE_POTENCY] = 3, [m.VIT] = 0.4, [m.FASTCAST] = 1.6, [m.MP] = 0.14, [m.MPHEAL] = 0.8, [m.CLEAR_MIND] = 1,
        [m.REFRESH] = 12, [m.ENMITY] = -1, [m.ENHANCE] = 0.3, [m.HP] = 0.05, [m.DEF] = 0.05, [m.SPELLINTERRUPT] = 0.1 },
    support = { [m.CHR] = 1.2, [m.MND] = 0.8, [m.INT] = 0.5, [m.MACC] = 1.1, [m.SINGING] = 0.9, [m.WIND] = 0.9, [m.STRING] = 0.6, [m.ENFEEBLE] = 0.7, [m.ENHANCE] = 0.7,
        [m.FASTCAST] = 1.6, [m.MP] = 0.12, [m.REFRESH] = 12, [m.ENMITY] = -0.6, [m.HP] = 0.05, [m.DEF] = 0.05 },
    idle = { [m.REFRESH] = 25, [m.REGEN] = 18, [m.MOVE_SPEED_GEAR_BONUS] = 1.5, [m.DMG] = -0.04, [m.DMGPHYS] = -0.03, [m.DEF] = 0.35, [m.VIT] = 0.3, [m.HP] = 0.12,
        [m.MP] = 0.08, [m.EVA] = 0.2 },
    rest = { [m.MPHEAL] = 8, [m.HPHEAL] = 5, [m.CLEAR_MIND] = 8, [m.REFRESH] = 15, [m.REGEN] = 8, [m.MP] = 0.05, [m.HP] = 0.04 },
    skill = { [m.STR] = 1.5, [m.DEX] = 1.1, [m.VIT] = 0.6, [m.AGI] = 0.4, [m.INT] = 0.3, [m.MND] = 0.5, [m.CHR] = 0.2, [m.ATT] = 1.2, [m.ACC] = 1.3, [m.CRITHITRATE] = 2,
        [m.DOUBLE_ATTACK] = 2, [m.RATT] = 0.6, [m.RACC] = 0.6 },
}
local styleTitle = { melee = 'melee damage', ranged = 'ranged damage', tank = 'tanking', nuke = 'elemental damage', heal = 'healing', support = 'support magic',
    idle = 'recovery and defence', rest = 'resting', skill = 'weapon skill damage' }

-- What this mate does, from its role first and its job otherwise.
local jobStyle = { [3] = 'heal', [4] = 'nuke', [5] = 'support', [7] = 'tank', [10] = 'support', [11] = 'ranged', [15] = 'support', [17] = 'ranged', [20] = 'nuke' }
local function styleOf(mate, set)
    if set == 'idle' or set == 'rest' then return set end
    if set == 'ws' then return 'skill' end
    local caster = mate.main == 3 or mate.main == 4 or mate.main == 5 or mate.main == 10 or mate.main == 15 or mate.main == 20
    if mate.role == 'tank' then return set == 'cast' and 'heal' or 'tank' end
    if mate.role == 'healer' then return 'heal' end
    if mate.role == 'support' then return 'support' end
    if mate.role == 'damage' then return caster and 'nuke' or jobStyle[mate.main] == 'ranged' and 'ranged' or set == 'cast' and 'nuke' or 'melee' end
    return jobStyle[mate.main] or set == 'cast' and 'nuke' or 'melee'
end

local function scored(player, mate, level, style, row, equip)
    local item = GetItemByID(row.id)
    local total, parts = 0, {}
    for mod, weight in pairs(weights[style]) do
        local value = item and item:getMod(mod) or 0
        if value ~= 0 then
            local worth = value * weight
            total = total + worth
            local shown = percent[mod] and value / percent[mod] or value
            parts[#parts + 1] = { math.abs(worth), string.format('%s %s%s%s', names[mod], shown > 0 and '+' or '', tostring(shown), percent[mod] and '%' or '') }
        end
    end
    -- Weapons are ranked by their own damage per second and the job's skill with them.
    if equip <= 3 and row.damage and row.damage > 0 and row.delay and row.delay > 0 and item then
        local skill = player:getMaxSkillLevel(level, mate.main, item:getSkillType())
        local rate = row.damage * 60 / row.delay
        local martial = style == 'melee' or style == 'tank' or style == 'ranged'
        local worth = (rate * 2 + row.damage * 0.5) * math.min(1, skill / 200) * (martial and 1 or 0.25)
        if worth > 0 then
            total = total + worth
            parts[#parts + 1] = { worth, string.format('%d damage, skill %d', row.damage, skill) }
        end
    end
    table.sort(parts, function(a, b) return a[1] > b[1] end)
    local reasons = {}
    for i = 1, math.min(3, #parts) do reasons[i] = parts[i][2] end
    return total, reasons
end

local function fits(row, equip) return bit.band(row.slots, bit.lshift(1, equip)) ~= 0 end

-- Candidates for one piece, best first. Equal scores keep the lower item level
-- last so the order never depends on how storage happens to be sorted.
local function ranking(player, mate, level, style, owned, equip)
    local out = {}
    for _, row in ipairs(owned) do
        if fits(row, equip) then
            local score, reasons = scored(player, mate, level, style, row, equip)
            out[#out + 1] = { item = row.id, name = row.name, level = row.level, count = row.count, rare = row.rare, score = math.floor(score * 10 + 0.5) / 10, reasons = reasons }
        end
    end
    table.sort(out, function(a, b)
        if a.score ~= b.score then return a.score > b.score end
        if a.level ~= b.level then return a.level > b.level end
        return a.item < b.item
    end)
    return out
end

local function subLevelOf(mate, level) return mate.sub > 0 and math.min(squad.api.progress(mate, mate.sub).level, math.floor(level / 2)) or 0 end

local function problem(mate, level, items)
    return HandheldOutfitProblem(items, mate.main, level, mate.sub, subLevelOf(mate, level))
end

-- Two rings or earrings of the same kind need two owned copies.
local function affordable(entry, items, equip)
    local twin = twins[equip]
    return not twin or items[twin] ~= entry.item or (not entry.rare and entry.count >= 2)
end

-- Picks piece by piece and keeps only combinations the job can really wear.
local function recommend(player, mate, level, set, owned, base)
    local style = styleOf(mate, set)
    local items, picks = {}, {}
    local first = set == 'combat' and 0 or 4
    if first == 4 then
        for equip = 0, 3 do items[equip] = base[equip] end
    end
    for equip = first, 15 do
        for _, entry in ipairs(ranking(player, mate, level, style, owned, equip)) do
            if (entry.score > 0 or equip == 0) and affordable(entry, items, equip) then
                items[equip] = entry.item
                if problem(mate, level, items) == '' then
                    picks[equip] = entry
                    break
                end
                items[equip] = nil
            end
        end
    end
    return picks, style
end

-----------------------------------
-- Wearing. Called just before an action, and from think() at most twice a second.
-----------------------------------
squad.wear = function(mate, situation)
    local data = mate:getData().handheldOutfits
    if not data then return end
    local wanted = data.forced or situation
    if not data[wanted] then wanted = 'combat' end
    if data.worn ~= wanted then
        data.worn, data.pending = wanted, nil
        HandheldMateWear(mate, data[wanted])
    end
end

-- Chooses the lasting outfit. Walking, kneeling and drawing a weapon have to last
-- for three seconds before they change anything, so short steps never flicker.
squad.settle = function(mate, engaged)
    local data = mate:getData().handheldOutfits
    if not data then return end
    local state = engaged and 'combat' or HandheldMateIsResting(mate) and 'rest' or 'idle'
    if not data[state] then state = 'combat' end
    if data.worn == state then data.pending = nil return end
    if state ~= 'combat' and (data.worn == 'combat' or data.worn == 'idle' or data.worn == 'rest') then
        local now = GetSystemTime()
        if data.pending ~= state then data.pending, data.since = state, now return end
        if now - data.since < 3 then return end
    end
    squad.wear(mate, state)
end

squad.prepareOutfits = function(player, slot, mate, trust, outfit, level)
    local data = { combat = outfit, worn = 'combat' }
    local any = 0
    if mate.useGear ~= false then
        for situation, items in pairs(HandheldSquadGearSets(player:getID(), slot, mate.main)) do
            local merged, changed = {}, false
            for equip = 0, 15 do merged[equip] = outfit[equip] end
            for equip, id in pairs(items) do
                -- Items above a synced level or the area's cap stay in the wardrobe for now.
                if equip >= 4 and HandheldCanEquip(id, mate.main, level, equip) and not squad.slotLocked(player, equip) then merged[equip], changed = id, true end
            end
            if changed then data[situation], any = merged, 1 end
        end
    end
    local before = trust:getData().handheldOutfits
    trust:getData().handheldOutfits = any == 1 and data or nil
    trust:setLocalVar('HH_SETS', any)
    if any == 1 then
        trust:setLocalVar('HH_PLAN', 1)
    elseif before and before.worn ~= 'combat' then
        HandheldMateWear(trust, outfit)
    end
end

local function refresh(player, slot, mate)
    local trust = squad.api.activeMate(player, slot)
    if not trust then return end
    mate.useGear = squad.memberFlags(player, slot)
    local level, outfit = trust:getMainLvl(), {}
    for equip, id in pairs(mate.useGear and mate.gear or {}) do
        if HandheldCanEquip(id, mate.main, level, equip) and not squad.slotLocked(player, equip) then outfit[equip] = id end
    end
    squad.prepareOutfits(player, slot, mate, trust, outfit, level)
    squad.refreshPlan(player, slot, mate)
    return outfit
end

-- A Salvage cell has opened more equipment slots. Armor goes on at once.
squad.unlockOutfit = function(player, trust)
    local slot = trust:getLocalVar('HH_SLOT')
    local mate = HandheldSquadRoster(player:getID())[slot]
    if not mate then return end
    local outfit = refresh(player, slot, mate)
    local data = trust:getData().handheldOutfits
    HandheldMateWear(trust, data and data[data.worn] or outfit)
end

-----------------------------------
-- Menu
-----------------------------------
local function savedItems(player, slot, mate, set)
    if set == 'combat' then return mate.gear end
    return HandheldSquadGearSets(player:getID(), slot, mate.main)[set] or {}
end

local function itemName(id)
    local item = GetItemByID(id)
    return item and item:getName():gsub('_', ' ') or 'Item ' .. id
end

local function levelOf(player, mate) return math.min(75, squad.api.progress(mate, mate.main).level) end

squad.reads.outfit = true
squad.actions.outfit = function(player, roster, args)
    local mate = roster[args.slot or 0]
    local set = args.set or 'combat'
    if not mate or not setTitle[set] then return false, 'Choose an occupied squad slot and an outfit.' end
    local level = levelOf(player, mate)
    local items = savedItems(player, args.slot, mate, set)
    local owned = HandheldOwnedGear(player, mate.main, level)
    local style = styleOf(mate, set)
    local data = { slot = args.slot, name = mate.name, job = squad.api.jobs[mate.main], level = level, set = set, title = setTitle[set], style = styleTitle[style] }
    if args.equip then
        if set ~= 'combat' and args.equip < 4 then return false, 'Weapons belong to the combat outfit. Changing them in a fight would cost TP.' end
        data.equip, data.piece, data.item, data.candidates = args.equip, pieces[args.equip], items[args.equip] or 0, {}
        for _, entry in ipairs(ranking(player, mate, level, style, owned, args.equip)) do
            if #data.candidates >= 40 then break end
            local trial = {}
            for equip = 0, 15 do trial[equip] = set == 'combat' and items[equip] or equip < 4 and mate.gear[equip] or items[equip] or mate.gear[equip] end
            trial[args.equip] = entry.item
            local why = affordable(entry, trial, args.equip) and problem(mate, level, trial) or 'You own only one of these.'
            entry.problem, entry.rare = why, nil
            data.candidates[#data.candidates + 1] = entry
        end
        return true, '', data
    end
    local saved = HandheldSquadGearSets(player:getID(), args.slot, mate.main)
    data.sets, data.pieces = {}, {}
    for _, entry in ipairs(sets) do
        local count = 0
        for _ in pairs(entry.id == 'combat' and mate.gear or saved[entry.id] or {}) do count = count + 1 end
        data.sets[#data.sets + 1] = { id = entry.id, title = entry.title, count = count }
    end
    local picks = recommend(player, mate, level, set, owned, mate.gear)
    for equip = set == 'combat' and 0 or 4, 15 do
        local id, pick = items[equip] or 0, picks[equip]
        local row = { equip = equip, title = pieces[equip], item = id, name = id > 0 and itemName(id) or '', problem = '' }
        if id > 0 and not HandheldCanEquip(id, mate.main, level, equip) then row.problem = 'Not wearable at this job and level' end
        if pick and pick.item ~= id then
            row.best, row.bestName, row.reasons = pick.item, pick.name, pick.reasons
        end
        data.pieces[#data.pieces + 1] = row
    end
    return true, '', data
end

squad.actions.outfit_edit = function(player, roster, args)
    local slot, set = args.slot or 0, args.set or ''
    local mate = roster[slot]
    if not mate or not setTitle[set] then return false, 'Choose an occupied squad slot and an outfit.' end
    if squad.api.away(player, slot) then return false, 'This mate is away on a venture.' end
    if set == 'combat' and squad.isCalled(player, slot) then return false, 'Dismiss this mate before changing the combat outfit.' end
    local level, first = levelOf(player, mate), set == 'combat' and 0 or 4
    local items = {}
    for equip, id in pairs(savedItems(player, slot, mate, set)) do items[equip] = id end
    if args.edit == 'piece' then
        local equip, id = args.equip or -1, args.item or 0
        if equip < first or equip > 15 then return false, 'Choose a piece of this outfit.' end
        if id == 0 then
            items[equip] = nil
        else
            local entry
            for _, row in ipairs(HandheldOwnedGear(player, mate.main, level)) do
                if row.id == id and fits(row, equip) then entry = { item = id, rare = row.rare, count = row.count } end
            end
            if not entry then return false, 'You no longer own this item, or the mate cannot wear it.' end
            if not affordable(entry, items, equip) then return false, 'You own only one of these.' end
            items[equip] = id
        end
    elseif args.edit == 'best' then
        for equip, pick in pairs((recommend(player, mate, level, set, HandheldOwnedGear(player, mate.main, level), mate.gear))) do items[equip] = pick.item end
    elseif args.edit == 'worn' then
        items = {}
        for equip = first, 15 do
            local id = player:getEquipID(equip)
            if id > 0 and HandheldCanEquip(id, mate.main, level, equip) then items[equip] = id end
        end
        if next(items) == nil then return false, 'No worn items are eligible for this job and level.' end
    elseif args.edit == 'clear' then
        items = {}
    else
        return false, 'Unknown outfit change.'
    end
    -- A situational outfit is worn over the combat one, so check them together.
    local whole = {}
    for equip = 0, 15 do whole[equip] = items[equip] or (set ~= 'combat' and mate.gear[equip] or nil) end
    local why = problem(mate, level, whole)
    if why ~= '' and args.edit ~= 'clear' and not (args.edit == 'piece' and args.item == 0) then return false, why end
    local ok
    if set == 'combat' then
        ok = HandheldSquadSetGear(player:getID(), slot, mate.main, items)
        mate.gear = items
    else
        ok = HandheldSquadSaveGearSet(player:getID(), slot, mate.main, set, items)
    end
    if not ok then return false, 'The outfit could not be saved.' end
    if set ~= 'combat' then refresh(player, slot, mate) end
    local _, _, data = squad.actions.outfit(player, roster, { slot = slot, set = set })
    return true, 'Saved the ' .. setTitle[set]:lower() .. ' outfit.', data
end

squad.outfits = { styleOf = styleOf, ranking = ranking, recommend = recommend }
