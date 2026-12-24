-----------------------------------
-- Local Pankration: from a soul plate to an official soul reflector.
--
-- Managers forge, screeners certify and teach, forgers read and rename. Every trade is
-- checked completely before anything is taken. The steps follow retail as collected by
-- XI: Forever Offline (pankration_reflectors.lua, GPL-3.0).
-----------------------------------
require('modules/module_utils')

local module = Module:new('handheld_pit_reflectors')
xi.handheldPit = xi.handheldPit or {}
local pit = xi.handheldPit

local PLATE, REFLECTOR, OFFICIAL = xi.item.SOUL_PLATE, xi.item.SOUL_REFLECTOR, xi.item.OFFICIAL_SOUL_REFLECTOR
local TEACH_FEE = 1

local function traded(trade, item)
    for slot = 0, 7 do
        if trade:getItemId(slot) == item then return trade:getItem(slot) end
    end
end

-- A match compares the reflector with the one that was signed up, so nothing about the
-- monster may change until that match has been paid.
local function settled(player, npc)
    local row = pit.match(player)
    if not row then return true end
    pit.say(player, npc, row.state == 'decided' and 'Collect the result of your match first.' or 'Your monster is signed up for a match. Finish or cancel that first.')
    return false
end

-----------------------------------
-- Managers: a soul plate and an ice crystal
-----------------------------------
local function forge(player, npc, trade)
    if not pit.open(player, npc) then return end
    local plate = trade:getItemCount() == 2 and trade:hasItemQty(xi.item.ICE_CRYSTAL, 1) and traded(trade, PLATE)
    if not plate then return pit.say(player, npc, 'One soul plate and one ice crystal, please. Nothing more, nothing less.') end
    local image = plate:getExData()
    if (image.poolId or 0) == 0 then return pit.say(player, npc, 'There is no image on this plate.') end
    local species = pit.species(image.poolId)
    if not species or xi.pankration.prohibitedFamilies[image.familyId] or xi.pankration.prohibitedFamilies[species.family] then
        return pit.say(player, npc, 'The Pit does not admit this kind of monster. Keep your plate and your crystal.')
    end
    if species.skills == 0 then return pit.say(player, npc, 'This monster knows no way to fight in a cage. Keep your plate and your crystal.') end
    if player:getFreeSlotsCount() == 0 then return pit.say(player, npc, 'Your bags are full. Make room for the reflector first.') end

    -- The captured monster's level decides where its image starts.
    local level = pit.clamp(math.floor((image.level or 0) / 10), 1, pit.LEVEL_CAP)
    local skills = pit.copySkills()
    if (image.feralSkill or 0) > 0 then skills[pit.INNATE_SLOT] = { skillId = image.feralSkill, level = level } end
    local monster =
    {
        nameFirst = math.randomInt(0, 31), nameLast = math.randomInt(0, 31), -- The English names. The others are French and German.
        poolId = image.poolId, level = level, exp = 0, discipline = 0, feralSkills = skills,
        temperament = math.randomInt(0, pit.MAX_TEMPER), aggressiveness = math.randomInt(0, pit.MAX_TEMPER),
    }
    if not player:addItem({ id = REFLECTOR, silent = true, exdata = monster }) then return pit.say(player, npc, 'I cannot hand you the reflector. Keep your plate and your crystal.') end
    player:tradeComplete()
    player:messageSpecial(zones[xi.zone.THE_COLOSSEUM].text.ITEM_OBTAINED, REFLECTOR)
    pit.say(player, npc, string.format('%s, a level %d %s. Take it to an official soul screener before you enter it in the Pit.', pit.monsterName(monster), level, species.name))
end

-----------------------------------
-- Screeners: the official seal, and feral skills
-----------------------------------
local function certify(player, npc, plain)
    local monster = plain:getExData()
    if (monster.poolId or 0) == 0 then return pit.say(player, npc, 'This reflector holds no monster.') end
    if not pit.species(monster.poolId) then return pit.say(player, npc, 'The cage cannot show this monster. It fails the inspection.') end
    if player:hasItem(OFFICIAL) then return pit.say(player, npc, 'You may hold only one official soul reflector. Talk to me, and I can take the seal off the other one.') end
    player:tradeComplete()
    -- The traded slot is free now. If the seal still fails, the plain reflector comes back.
    if not player:addItem({ id = OFFICIAL, silent = true, exdata = monster }) then
        player:addItem({ id = REFLECTOR, silent = true, exdata = monster })
        return pit.say(player, npc, 'The seal did not hold. Here is your reflector back.')
    end
    player:messageSpecial(zones[xi.zone.THE_COLOSSEUM].text.ITEM_OBTAINED, OFFICIAL)
    pit.say(player, npc, string.format('%s passes every test. This reflector is now official.', pit.monsterName(monster)))
end

local function teach(player, npc, trade, plate)
    if not settled(player, npc) then return end
    local _, monster = pit.carried(player)
    local id = plate:getExData().feralSkill or 0
    local cost = pit.skillCost(id)
    if not monster then return pit.say(player, npc, 'This reflector holds no monster.') end
    if not cost or not pit.skillEffect(id, 1) then return pit.say(player, npc, string.format('%s is of no use in a cage. Keep your plate.', id > 0 and pit.skillName(id) or 'This image')) end
    local skills, free = pit.copySkills(monster.feralSkills)
    local extra = HandheldPitServices(player:getID()).slot
    for slot, skill in ipairs(skills) do
        if skill.skillId == id then return pit.say(player, npc, string.format('Your monster already knows %s.', pit.skillName(id))) end
        if not free and skill.skillId == 0 and (slot <= pit.EQUIPPED_SLOTS or slot == pit.EXTRA_SLOT and extra) then free = slot end
    end
    if not free then return pit.say(player, npc, 'Every slot is taken. Talk to me to remove a skill first.') end
    local used, capacity = pit.pointsUsed(skills), pit.capacity(monster.level)
    if used + cost > capacity then
        return pit.say(player, npc, string.format('%s needs %d feral points, and your monster has %d of %d free. It gains more as it grows.', pit.skillName(id), cost, capacity - used, capacity))
    end
    skills[free] = { skillId = id, level = pit.skillGrows(id) and pit.clamp(math.floor((plate:getExData().level or 0) / 10), 1, pit.SKILL_CAP) or 0 }
    local answer = HandheldPitPay(player, TEACH_FEE, { monster = { feralSkills = skills } })
    if answer == 'jettons' then return pit.say(player, npc, string.format('My fee is %d jetton, and you have none.', TEACH_FEE)) end
    if answer ~= 'done' then return pit.say(player, npc, 'The lesson failed. Keep your plate and ask again.') end
    trade:confirmItem(PLATE, 1)
    player:confirmTrade()
    pit.say(player, npc, string.format('%s learned %s. %d of %d feral points are in use.', pit.monsterName(monster), pit.skillName(id), used + cost, capacity))
end

local function screen(player, npc, trade)
    if not pit.open(player, npc) then return end
    local plate, official = traded(trade, PLATE), traded(trade, OFFICIAL)
    if trade:getItemCount() == 2 and plate and official then return teach(player, npc, trade, plate) end
    local plain = trade:getItemCount() == 1 and traded(trade, REFLECTOR)
    if plain then return certify(player, npc, plain) end
    pit.say(player, npc, 'Hand me one soul reflector to inspect, or a soul plate together with your official reflector to teach its skill.')
end

local function screener(player, npc)
    if not pit.open(player, npc) then return end
    pit.say(player, npc, string.format('Only official soul reflectors enter the Pit. Hand me a reflector to inspect. Hand me a soul plate with your official reflector, and for %d jetton your monster learns its skill.', TEACH_FEE))
    local _, monster = pit.carried(player)
    if not monster then return end
    local function removal(p)
        local _, current = pit.carried(p)
        if not current or not settled(p, npc) then return end
        local skills, options = pit.copySkills(current.feralSkills), {}
        for slot, skill in ipairs(skills) do
            if skill.skillId > 0 and slot ~= pit.INNATE_SLOT then
                options[#options + 1] = { pit.skillName(skill.skillId), function(q)
                    local _, held = pit.carried(q)
                    local list = held and settled(q, npc) and pit.copySkills(held.feralSkills)
                    if not list or list[slot].skillId ~= skill.skillId then return end
                    list[slot] = { skillId = 0, level = 0 }
                    pit.say(q, npc, HandheldPitPay(q, 0, { monster = { feralSkills = list } }) == 'done' and string.format('%s is gone.', pit.skillName(skill.skillId)) or 'It would not let go. Ask again.')
                end }
            end
        end
        if #options == 0 then return pit.say(p, npc, 'It has only its innate skill, and that one stays.') end
        options[#options + 1] = { 'Never mind', function() end }
        pit.say(p, npc, 'A removed skill is gone. Only another plate can teach it again.')
        pit.menu(p, 'Remove which skill?', options)
    end
    local function unseal(p)
        local item, held = pit.carried(p)
        if not item or not settled(p, npc) then return end
        if p:getFreeSlotsCount() == 0 then return pit.say(p, npc, 'Your bags are full. Make room first.') end
        if not p:addItem({ id = REFLECTOR, silent = true, exdata = held }) then return pit.say(p, npc, 'The seal would not come off. Ask again.') end
        p:delItem(OFFICIAL, 1)
        pit.say(p, npc, string.format('%s is back in a plain soul reflector. I can certify another one now.', pit.monsterName(held)))
    end
    pit.menu(player, pit.monsterName(monster), {
        { 'Remove a skill', removal },
        { 'Take off the seal', unseal },
        { 'Never mind', function() end },
    })
end

-----------------------------------
-- Forgers: reading and renaming
-----------------------------------
local function rename(player, npc, enum, field)
    local options = {}
    for value = 0, 31 do
        options[#options + 1] = { pit.word(enum, value), function(p)
            local _, held = pit.carried(p)
            if not held or not settled(p, npc) then return end
            held[field] = value
            pit.say(p, npc, HandheldPitPay(p, 0, { monster = { [field] = value } }) == 'done' and string.format('From now on it answers to %s.', pit.monsterName(held)) or 'The name did not hold. Ask again.')
        end }
    end
    pit.menu(player, 'Choose a name', options)
end

local function forger(player, npc)
    if not pit.open(player, npc) then return end
    local _, monster = pit.carried(player)
    if not monster then return pit.say(player, npc, 'Carry your official soul reflector, and I will read your monster or give it a new name.') end
    for _, line in ipairs(pit.describe(monster)) do pit.say(player, npc, line) end
    pit.menu(player, pit.monsterName(monster), {
        { 'Change first name', function(p) rename(p, npc, xi.pankration.firstName, 'nameFirst') end },
        { 'Change last name', function(p) rename(p, npc, xi.pankration.secondName, 'nameLast') end },
        { 'Keep the name', function() end },
    })
end

for _, cage in ipairs(pit.cages) do
    local npcs = 'xi.zones.The_Colosseum.npcs.'
    module:addOverride(npcs .. cage.manager .. '.onTrigger', function(player, npc)
        if pit.open(player, npc) then pit.say(player, npc, 'Bring me a soul plate and an ice crystal, and I will forge a soul reflector from them.') end
    end)
    module:addOverride(npcs .. cage.manager .. '.onTrade', forge)
    module:addOverride(npcs .. cage.screener .. '.onTrigger', screener)
    module:addOverride(npcs .. cage.screener .. '.onTrade', screen)
    module:addOverride(npcs .. cage.forger .. '.onTrigger', forger)
    module:addOverride(npcs .. cage.forger .. '.onTrade', function(player, npc) forger(player, npc) end)
end

return module
