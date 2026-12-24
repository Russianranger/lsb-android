-- Local Pankration through the Pit's own NPCs, with the client's real menu packets.
local ffi = require('ffi')
pcall(ffi.cdef, [[ typedef struct { uint8_t header[4]; uint8_t unknown04; uint8_t unknown05; uint8_t sName[15]; uint8_t Mes[128]; } HandheldPitAnswer; ]])

local function note(...) if os.getenv('HH_DEBUG') == '1' then print('[pit]', ...) end end

local pit = xi.handheldPit
local PLATE, REFLECTOR, OFFICIAL = xi.item.SOUL_PLATE, xi.item.SOUL_REFLECTOR, xi.item.OFFICIAL_SOUL_REFLECTOR

local function tick(times, seconds)
    for _ = 1, times or 1 do
        if seconds then xi.test.world:skipTime(seconds) end
        xi.test.world:tick()
    end
end

-- The rule is a saved value, so a test that fails must not close the Pit for the others.
local function rule(value)
    SetServerVariable('[HHRule]pankration', value and value + 1 or 0)
    xi.handheldSolo.reloadRules()
end

local function spawn(zone, options)
    options = options or {}
    rule()
    -- The harness removes the last test's character when Lua collects it. In the middle
    -- of an area's tick that would pull it out from under the area.
    collectgarbage()
    collectgarbage()
    return xi.test.world:spawnPlayer({ zone = zone or xi.zone.THE_COLOSSEUM, job = options.job or xi.job.WAR, level = options.level or 75 })
end

-- What the client was told since the last look: plain lines and the newest menu.
local function heard(player)
    local lines, menu = {}, nil
    for _, packet in ipairs(player.packets:getIncoming()) do
        if packet.type == 0x17 then
            local text = {}
            for index = 23, packet.size - 1 do
                if packet.data[index] == 0 then break end
                text[#text + 1] = string.char(packet.data[index])
            end
            text = table.concat(text)
            if packet.data[4] == 12 then
                assert(#text <= 150, 'a menu of ' .. #text .. ' bytes')
                menu = {}
                for part in string.gmatch(text, '"([^"]*)"') do menu[#menu + 1] = part end
            else
                lines[#lines + 1] = text
                note(text)
            end
        end
    end
    player.packets:clear()
    return lines, menu
end

-- Answers the menu that is open, exactly as the client words it.
local function choose(player, label)
    local menu
    for _ = 1, 5 do
        tick(1)
        _, menu = heard(player)
        if menu then break end
    end
    assert(menu, 'no menu to answer with ' .. label)
    note('MENU', table.concat(menu, ' | '))
    local found
    for index = 2, #menu do if menu[index] == label then found = true end end
    if not found then
        for index = 2, #menu do
            if menu[index] == 'More' then
                local answer = ffi.new('HandheldPitAnswer')
                answer.unknown04 = 3
                ffi.copy(answer.sName, '_CUSTOM_MENU')
                ffi.copy(answer.Mes, string.format('GMTELL(_CUSTOM_MENU): Question(%s): Result (More)', menu[1]))
                player.packets:send(0xB6, answer, ffi.sizeof(answer))
                return choose(player, label)
            end
        end
    end
    assert(found, string.format('%s is not offered: %s', label, table.concat(menu, ' | ')))
    local text = string.format('GMTELL(_CUSTOM_MENU): Question(%s): Result (%s)', menu[1], label)
    assert(#text < 128, 'the answer does not fit the client: ' .. text)
    local answer = ffi.new('HandheldPitAnswer')
    answer.unknown04 = 3
    ffi.copy(answer.sName, '_CUSTOM_MENU')
    ffi.copy(answer.Mes, text)
    player.packets:send(0xB6, answer, ffi.sizeof(answer))
    return menu
end

local function talk(player, name)
    heard(player)
    player.entities:gotoAndTrigger(name)
end

-- An official reflector with a known monster, for tests that start after the forging.
local function monster(player, values)
    local data = { nameFirst = 24, nameLast = 9, poolId = 667, exp = 0, discipline = 40, temperament = 9, aggressiveness = 9, level = 10, feralSkills = pit.copySkills() }
    for key, value in pairs(values or {}) do data[key] = value end
    assert(player:addItem({ id = OFFICIAL, silent = true, exdata = data }))
    return data
end

local function held(player)
    local _, data = pit.carried(player)
    return data
end

-- The whole way through a registrar's menus.
local function sign(player, name, ...)
    talk(player, name)
    for _, label in ipairs({ ... }) do choose(player, label) end
    tick(1)
end

local function monsters(match)
    return GetMobByID(match.brains[1].mob), GetMobByID(match.brains[2].mob)
end

local function untilFight(player, match)
    for _ = 1, 40 do
        if match.began then return end
        tick(1)
    end
    error('the countdown never ended')
end

local function fightOut(player, match, outcome)
    for _ = 1, 700 do
        if match.over then break end
        tick(1)
    end
    assert(match.over, 'the match never ended')
    local row = HandheldPitMatch(player:getID())
    assert(row and row.outcome == outcome, 'the match was a ' .. (row and row.outcome or 'nothing'))
    tick(5, 1) -- The way back to the registrar.
end

local function collect(player, name)
    talk(player, name)
    tick(1)
    assert(not HandheldPitMatch(player:getID()), 'the result was not paid')
end

-- A typed command, through the server's own command handler.
local function command(player, text)
    heard(player)
    local words = {}
    for word in string.gmatch(string.sub(text, 2), '%S+') do words[#words + 1] = word end
    xi.commands[words[1]].onTrigger(player, words[2], words[3])
end

describe('Handheld Pankration: the way to an official reflector', function()
    it('enters by Gate: The Pit and leaves by its own gate', function()
        local player = spawn(xi.zone.AHT_URHGAN_WHITEGATE)
        player.entities:gotoAndTrigger('_1e9', { eventId = 133, finishOption = 1 })
        if player:getZoneID() ~= xi.zone.THE_COLOSSEUM then player:gotoZone(xi.zone.THE_COLOSSEUM) end
        tick(2)
        local place = player:getPos()
        assert(math.abs(place.x + 600) < 1 and math.abs(place.z - 40) < 1, string.format('arrived at %.1f %.1f', place.x, place.z))
        player.entities:gotoAndTrigger('_1e9', { eventId = 51, finishOption = 1 })
        if player:getZoneID() ~= xi.zone.AHT_URHGAN_WHITEGATE then player:gotoZone(xi.zone.AHT_URHGAN_WHITEGATE) end
        tick(2)
        place = player:getPos()
        assert(math.abs(place.x - 80) < 1 and math.abs(place.z + 104.9) < 1, string.format('returned to %.1f %.1f', place.x, place.z))
    end)

    it('finds every official, tube and trainer on the supported server', function()
        local player = spawn()
        local zone = player:getZone()
        for _, cage in ipairs(pit.cages) do
            for _, duty in ipairs({ 'registrar', 'official', 'manager', 'screener', 'forger' }) do
                assert(#zone:queryEntitiesByName(cage[duty]) == 1, cage[duty] .. ' is missing')
            end
            -- The monsters stand on walkable ground inside the same cage.
            for _, spot in ipairs({ cage.platform, cage.ally, cage.foe }) do
                assert(zone:isNavigablePoint({ x = spot[1], y = spot[2], z = spot[3] }), cage.name .. ' has no ground there')
            end
        end
        assert(#zone:queryEntitiesByName('Speaking_Tubes') == 8)
        local seen = {}
        for ladder, list in ipairs(pit.trainers) do
            local before = 0
            for index, entry in ipairs(list) do
                local species, level = pit.species(entry.pool), pit.trainerLevel(ladder, index)
                assert(species and species.skills > 0 and not xi.pankration.prohibitedFamilies[species.family], entry.trainer .. ' has no legal monster')
                assert(level >= before and level >= pit.ladders[ladder].low and level <= pit.ladders[ladder].high)
                before = level
                assert(not seen[entry.trainer], entry.trainer .. ' appears twice')
                seen[entry.trainer] = true
                local used = 0
                for _, name in ipairs(entry.skills) do
                    local id = xi.pankration.feralSkill[name]
                    assert(id and pit.skillEffect(id, level), entry.trainer .. ' knows an idle skill: ' .. name)
                    used = used + pit.skillCost(id)
                end
                assert(used <= pit.capacity(level) and #entry.skills <= 5, entry.trainer .. ' knows too much')
            end
            assert(before == pit.ladders[ladder].high)
        end
    end)

    it('gives every teachable skill a working effect or none at all', function()
        local idle, working = 0, 0
        for id, entry in pairs(xi.data.pankration.feralSkills) do
            if pit.skillCost(id) then
                for _, level in ipairs({ 0, 25, 50 }) do
                    local effect = pit.skillEffect(id, level)
                    if not effect then
                        idle = idle + 1
                        local name = pit.skillKey(id)
                        assert(string.find(name, '_JOB_') or string.find(name, 'JOB_TRAIT') or string.find(name, '_SCROLLS') or name == 'CORSAIR_DICE' or name == 'NINJA_TOOL_SUPPLY', name .. ' has no effect')
                        break
                    end
                    working = working + 1
                    for _, mod in ipairs(effect.mods or {}) do assert(xi.mod[mod[1]] and mod[2] ~= 0, pit.skillKey(id) .. ' names no modifier: ' .. mod[1]) end
                    if effect.effect then assert(xi.effect[effect.effect], pit.skillKey(id) .. ' names no effect') end
                    if effect.element then assert(xi.element[effect.element], pit.skillKey(id) .. ' names no element') end
                end
            end
        end
        assert(idle == 62 and working == 3 * (267 - 62), idle .. ' idle, ' .. working)
    end)

    it('turns a real capture into a legal monster and refuses everything else untouched', function()
        local player = spawn(xi.zone.THE_SANCTUARY_OF_ZITAH)
        player:setUnkillable(true)
        player:addItem(xi.item.SOULTRAPPER_2000)
        player:addItem(xi.item.BLANK_SOUL_PLATE, 12)
        player:equipItem(xi.item.SOULTRAPPER_2000)
        player:equipItem(xi.item.BLANK_SOUL_PLATE)
        local chance = xi.znm.SOULTRAPPER_SUCCESS
        xi.znm.SOULTRAPPER_SUCCESS = 100
        local target = player.entities:moveTo('Goobbue_Parasite')
        xi.test.world:skipTime(31)
        player.actions:useItem(target, player:findItem(xi.item.SOULTRAPPER_2000):getSlotID())
        xi.test.world:skipTime(1)
        xi.test.world:tickEntity(player)
        xi.znm.SOULTRAPPER_SUCCESS = chance
        local plate = player:findItem(PLATE)
        assert(plate, 'no soul plate')
        local image = plate:getExData()
        assert(image.poolId == target:getPool() and image.level > 10)
        player:gotoZone(xi.zone.THE_COLOSSEUM)
        tick(2)

        -- Without the crystal, with too much, or with a full bag nothing is taken.
        local function trade(items, name)
            heard(player)
            player.entities:moveTo(name)
            player.actions:tradeNpc(name, items)
            tick(2)
            return heard(player)
        end
        player:addItem(xi.item.ICE_CRYSTAL, 3)
        trade({ PLATE }, 'Abhrem')
        trade({ PLATE, { itemId = xi.item.ICE_CRYSTAL, quantity = 2 } }, 'Abhrem')
        assert(player:getItemCount(PLATE) == 1 and player:getItemCount(xi.item.ICE_CRYSTAL) == 3 and not player:hasItem(REFLECTOR))
        while player:getFreeSlotsCount() > 0 do player:addItem(xi.item.BRONZE_SWORD) end
        trade({ PLATE, xi.item.ICE_CRYSTAL }, 'Abhrem')
        assert(player:getItemCount(PLATE) == 1 and player:getItemCount(xi.item.ICE_CRYSTAL) == 3 and not player:hasItem(REFLECTOR), 'a full bag cost something')
        for _ = 1, 4 do player:delItem(xi.item.BRONZE_SWORD, 1) end
        -- A Goblin's image, a person's and an empty plate stay with their owner.
        for _, wrong in ipairs({ { poolId = 1634, familyId = xi.mobFamily.GOBLIN }, { poolId = 99999, familyId = 1 }, { poolId = 0, familyId = 0 } }) do
            wrong.level = 60
            player:addItem({ id = PLATE, silent = true, exdata = wrong })
            local mine = player:findItem(PLATE)
            -- The first plate is the captured one, so hand over the last.
            local slot
            for index = 1, 80 do
                local item = player:getStorageItem(xi.inv.INVENTORY, index, 255)
                if item and item:getID() == PLATE and item:getExData().poolId == wrong.poolId % 65536 then slot = index end
            end
            assert(slot and mine, 'the prepared plate is gone')
            if slot ~= mine:getSlotID() then
                trade({ { itemId = PLATE, slot = slot }, xi.item.ICE_CRYSTAL }, 'Abhrem')
                assert(player:getItemCount(PLATE) == 2 and player:getItemCount(xi.item.ICE_CRYSTAL) == 3 and not player:hasItem(REFLECTOR), 'an illegal image was taken')
            end
            player:delItemAt(PLATE, 1, xi.inv.INVENTORY, slot)
        end

        trade({ PLATE, xi.item.ICE_CRYSTAL }, 'Abhrem')
        assert(not player:hasItem(PLATE) and player:getItemCount(xi.item.ICE_CRYSTAL) == 2, 'the plate and one crystal are the price')
        local plain = player:findItem(REFLECTOR)
        assert(plain, 'no reflector')
        local forged = plain:getExData()
        assert(forged.poolId == image.poolId and forged.level == math.floor(image.level / 10) and forged.exp == 0 and forged.discipline == 0)
        assert(forged.feralSkills[6].skillId == image.feralSkill and forged.feralSkills[6].level == forged.level and forged.feralSkills[1].skillId == 0)
        assert(forged.nameFirst <= 31 and forged.nameLast <= 31)
        -- It cannot fight before the inspection.
        talk(player, 'Kaheema')
        choose(player, 'Novice ladder')
        tick(2)
        assert(not HandheldPitMatch(player:getID()))
        trade({ REFLECTOR }, 'Kadjayhal')
        assert(not player:hasItem(REFLECTOR) and player:hasItem(OFFICIAL))
        local function equal(a, b)
            for key, value in pairs(a) do
                if key == 'feralSkills' then
                    for slot = 1, 7 do assert(value[slot].skillId == b[key][slot].skillId and value[slot].level == b[key][slot].level, 'skill slot ' .. slot) end
                else
                    assert(value == b[key], key .. ' changed')
                end
            end
        end
        equal(forged, held(player))
        -- A second one waits in a plain reflector until the first loses its seal.
        local second = { nameFirst = 1, nameLast = 2, poolId = 667, level = 5, exp = 3, temperament = 1, aggressiveness = 2, discipline = 16, feralSkills = pit.copySkills() }
        player:addItem({ id = REFLECTOR, silent = true, exdata = second })
        trade({ REFLECTOR }, 'Kadjayhal')
        assert(player:hasItem(REFLECTOR) and held(player).poolId == forged.poolId, 'a second seal was given')
        talk(player, 'Kadjayhal')
        choose(player, 'Take off the seal')
        tick(2)
        assert(player:getItemCount(REFLECTOR) == 2 and not player:hasItem(OFFICIAL))
        -- The monster survives the whole way through a save and a new session.
        player:gotoZone(xi.zone.AHT_URHGAN_WHITEGATE)
        tick(2)
        local found
        for _, item in ipairs(player:findItems(REFLECTOR)) do
            if item:getExData().poolId == forged.poolId then found = item:getExData() end
        end
        assert(found, 'the monster was lost')
        equal(forged, found)
    end)

    it('teaches, removes and renames within its rules', function()
        local player = spawn()
        monster(player, { level = 10 })
        local function plateOf(name, level)
            player:addItem({ id = PLATE, silent = true, exdata = { poolId = 667, familyId = xi.mobFamily.TIGER, level = level or 70, feralSkill = xi.pankration.feralSkill[name], feralPoints = 1 } })
        end
        local function teach(npc)
            player.entities:moveTo(npc or 'Kadjayhal')
            player.actions:tradeNpc(npc or 'Kadjayhal', { PLATE, OFFICIAL })
            tick(2)
            return table.concat((heard(player)), '\n')
        end
        -- No jetton, no lesson. A skill without a use is refused too. Both keep the plate.
        plateOf('ATTACK_BONUS')
        assert(string.find(teach(), 'My fee is 1 jetton', 1, true) and player:hasItem(PLATE))
        player:addCurrency('jetton', 100)
        assert(string.find(teach(), 'learned Attack Bonus', 1, true) and not player:hasItem(PLATE))
        assert(player:getCurrency('jetton') == 99)
        local skills = held(player).feralSkills
        assert(skills[1].skillId == xi.pankration.feralSkill.ATTACK_BONUS and skills[1].level == 7)
        plateOf('ATTACK_BONUS')
        assert(string.find(teach(), 'already knows', 1, true) and player:hasItem(PLATE))
        player:delItem(PLATE, 1)
        plateOf('MAIN_JOB_WARRIOR')
        assert(string.find(teach(), 'no use in a cage', 1, true) and player:hasItem(PLATE))
        player:delItem(PLATE, 1)
        plateOf('AUTO_REGAIN') -- 30 + 70 feral points do not fit into 60.
        assert(string.find(teach('Zhashdi'), 'needs 70 feral points, and your monster has 30 of 60 free', 1, true) and player:hasItem(PLATE))
        player:delItem(PLATE, 1)
        assert(player:getCurrency('jetton') == 99, 'a refusal cost something')
        -- Removing needs a second look at the same skill and costs nothing.
        talk(player, 'Kadjayhal')
        choose(player, 'Remove a skill')
        choose(player, 'Attack Bonus')
        tick(2)
        assert(held(player).feralSkills[1].skillId == 0)
        -- A new name is one of retail's, and only the name changes.
        local before = held(player)
        talk(player, 'Bebo_Jhatabia')
        choose(player, 'Change last name')
        choose(player, 'Howl')
        tick(2)
        local after = held(player)
        assert(after.nameLast == xi.pankration.secondName.HOWL and after.nameFirst == before.nameFirst and after.level == before.level and after.discipline == before.discipline)
        -- A signed-up monster stays exactly as it is.
        sign(player, 'Kaheema', 'Practice match', 'Even match (10)', 'Not yet')
        plateOf('ATTACK_BONUS')
        assert(string.find(teach(), 'signed up for a match', 1, true) and player:hasItem(PLATE) and held(player).feralSkills[1].skillId == 0)
    end)
end)

describe('Handheld Pankration: matches', function()
    it('goes from sign-up to a second match with orders, pays once and moves up the ladder', function()
        local player = spawn()
        local start = monster(player, { level = 10, discipline = 120 })
        sign(player, 'Kaheema', 'Novice ladder', 'Yasheef, level 2', 'To the platform')
        local match = pit.running[player:getID()]
        assert(match and match.row.state == 'booked' and HandheldPitMatch(player:getID()).state == 'running')
        local spot = player:getPos()
        assert(math.abs(spot.x + 554) < 0.1 and math.abs(spot.z - 43) < 0.1, 'not on the platform')
        local ally, foe = monsters(match)
        assert(ally:getMainLvl() == 10 and foe:getMainLvl() == 2 and ally:getPacketName() == 'Savage Fang' and foe:getPacketName() == 'Nimble Critter')
        assert(ally:getModelId() == pit.species(667).model and foe:getModelId() == pit.species(583).model)
        -- No order is taken before the countdown is over, and nobody moves.
        pit.order(player, 8)
        assert(match.orders == 0 and not ally:isEngaged())
        untilFight(player, match)
        assert(ally:isEngaged() or foe:isEngaged() or (function() tick(5) return ally:isEngaged() and foe:isEngaged() end)())
        -- The tube shows the state and the legal actions. Orders need ten seconds between them.
        player.entities:gotoAndTrigger('Speaking_Tubes')
        local menu = choose(player, 'Aggressive')
        assert(string.find(menu[1], '^Savage Fang %d+%%, foe %d+%%, 2:%d%d$') or string.find(menu[1], '3:00'), menu[1])
        choose(player, 'Show no mercy!!!')
        assert(match.orders == 1)
        pit.order(player, 4)
        assert(match.orders == 1, 'two orders at once')
        foe:setUnkillable(true) -- It has to stand long enough for a second one.
        match.discipline = pit.MAX_DISCIPLINE
        tick(30) -- Twelve seconds.
        local obeyed = match.aggression
        command(player, '!pit order 8')
        assert(match.orders == 2, 'the macro order did not arrive')
        foe:setUnkillable(false)
        foe:setHP(math.min(foe:getHP(), 3))
        fightOut(player, match, 'win')
        local row = HandheldPitMatch(player:getID())
        assert(row.state == 'decided' and row.outcome == 'win' and row.exp == 5 and row.jettons == 5 and row.discipline == 4 and row.aggression == math.min(2, math.floor(match.aggression + 0.5)), 'aggression ' .. row.aggression .. ' of ' .. obeyed)
        -- Back in front of the registrar of the same cage, facing them.
        local registrar = player:getZone():queryEntitiesByName('Kaheema')[1]
        assert(player:checkDistance(registrar) < 3 and player:isFacing(registrar), 'returned to the wrong place')
        assert(not ally:isSpawned() and not foe:isSpawned() and not pit.running[player:getID()])
        assert(player:getCurrency('jetton') == 0 and held(player).exp == start.exp, 'paid before the collection')
        talk(player, 'Kaheema')
        tick(1)
        local lines = table.concat((heard(player)), '\n')
        assert(string.find(lines, 'gains 5 experience, and here are 5 jettons', 1, true), lines)
        assert(string.find(lines, 'Prize money: 20 jettons', 1, true) and string.find(lines, 'Next is Tipo%-Ripo'), lines)
        local after = held(player)
        assert(after.exp == 5 and after.level == 10 and after.discipline == 124 and after.aggressiveness == 9 + row.aggression and after.temperament == 9)
        assert(player:getCurrency('jetton') == 25, 'jettons ' .. player:getCurrency('jetton'))
        assert(not HandheldPitMatch(player:getID()))
        -- Asking again pays nothing again, at either desk.
        for _, name in ipairs({ 'Kaheema', 'Salyadh', 'Kaheema' }) do talk(player, name) tick(2) end
        assert(player:getCurrency('jetton') == 25 and held(player).exp == 5)
        local records = HandheldPitRecords(player:getID())
        assert(records[1].beaten == 1 and records[1].wins == 1 and records[1].losses == 0)
        local week = HandheldPitWeek(player:getID(), pit.week())
        assert(week.matches == 1 and week.points == 10)

        -- A second match right away, through the cage official this time. It is lost.
        sign(player, 'Kaheema', 'Novice ladder', 'Tipo-Ripo, level 4', 'Not yet')
        player.entities:gotoAndTrigger('Kanawawa')
        tick(1)
        match = pit.running[player:getID()]
        assert(match, 'the official did not start the match')
        ally, foe = monsters(match)
        assert(foe:getPacketName() == 'The Dancer' and ally:getMod(xi.mod.ATTP) == 0, 'the last match left something behind')
        untilFight(player, match)
        ally:setHP(1)
        fightOut(player, match, 'loss')
        collect(player, 'Kaheema')
        assert(player:getCurrency('jetton') == 30 and held(player).exp == 10, 'a loss pays five')
        records = HandheldPitRecords(player:getID())
        assert(records[1].beaten == 1 and records[1].losses == 1)
        -- The next trainer is still the same one. So is the monster after a new session.
        player:gotoZone(xi.zone.AHT_URHGAN_WHITEGATE)
        tick(2)
        player:gotoZone(xi.zone.THE_COLOSSEUM)
        tick(2)
        assert(held(player).exp == 10 and held(player).discipline == 124 and player:getCurrency('jetton') == 30)
        talk(player, 'Kaheema')
        choose(player, 'Novice ladder')
        menu = choose(player, 'Never mind')
        assert(menu[2] == 'Tipo-Ripo, level 4' and menu[3] == 'Rematch: Yasheef' and string.find(menu[1], '1 of 10 passed', 1, true), table.concat(menu, ' | '))
    end)

    it('keeps the trainer, their spells and their squad out of the cage', function()
        local player = spawn(nil, { job = xi.job.WHM })
        monster(player)
        player:addSpell(xi.magic.spell.CURE)
        player:addSpell(xi.magic.spell.BANISH)
        sign(player, 'Kaheema', 'Practice match', 'Even match (10)', 'To the platform')
        local match = pit.running[player:getID()]
        local ally, foe = monsters(match)
        untilFight(player, match)
        foe:setUnkillable(true)
        ally:setUnkillable(true)
        ally:setHP(50)
        foe:setMobAbilityEnabled(false)
        local mp = player:getMP()
        player.actions:useSpell(foe, xi.magic.spell.BANISH)
        player.actions:useSpell(ally, xi.magic.spell.CURE)
        player.entities:moveTo(foe)
        player.actions:engage(foe)
        tick(10)
        assert(player:getMP() == mp and not player:isEngaged() and not foe:hasEnmity() == false)
        assert(player:getHP() == player:getMaxHP() and not player:hasEnmity(), 'a Pit monster turned on the trainer')
        command(player, '!pit')
        choose(player, 'Give up')
        choose(player, 'Give up')
        tick(1)
        assert(match.over and not HandheldPitMatch(player:getID()), 'giving up left an open match')
        local records = HandheldPitRecords(player:getID())
        assert(records[0].losses == 1 and player:getCurrency('jetton') == 0 and held(player).exp == 0, 'giving up paid something')
        tick(5, 1)
    end)

    it('lets the gong decide by the health that is left', function()
        local player = spawn()
        monster(player)
        for _, case in ipairs({ { 0.8, 0.4, 'win', 100 }, { 0.5, 0.5, 'draw', 50 }, { 0.2, 0.6, 'loss', 5 } }) do
            sign(player, 'Rayeewa', 'Practice match', 'Even match (' .. held(player).level .. ')', 'To the platform')
            local match = pit.running[player:getID()]
            local ally, foe = monsters(match)
            untilFight(player, match)
            local warned
            for second = 1, 185 do
                xi.test.world:skipTime(1)
                for index, mob in ipairs({ ally, foe }) do
                    mob:setUnkillable(true)
                    mob:setHP(math.floor(mob:getMaxHP() * case[index] + 0.5))
                    mob:setTP(0)
                end
                xi.test.world:tick()
                for _, line in ipairs((heard(player))) do warned = warned or string.find(line, 'One minute to the gong', 1, true) end
                if match.over then break end
            end
            assert(match.over and warned, 'no gong')
            local row = HandheldPitMatch(player:getID())
            if row.outcome ~= case[3] then -- One blow between the last second and the gong can tip an exact draw.
                assert(case[3] == 'draw', row.outcome .. ' instead of ' .. case[3])
            else
                assert(row.jettons == case[4], row.jettons)
            end
            tick(5, 1)
            collect(player, 'Rayeewa')
        end
        local records = HandheldPitRecords(player:getID())
        assert(records[0].wins >= 1 and records[0].losses >= 1 and records[0].wins + records[0].draws + records[0].losses == 3)
    end)

    it('survives a walkout, a lost connection, a crash in the fight and a crash before the payment', function()
        local player = spawn()
        monster(player, { level = 10 })
        local owner = player:getID()
        -- Walking out of the Colosseum gives the match away.
        sign(player, 'Kaheema', 'Novice ladder', 'Yasheef, level 2', 'To the platform')
        local match = pit.running[owner]
        local ally, foe = monsters(match)
        untilFight(player, match)
        player:gotoZone(xi.zone.AHT_URHGAN_WHITEGATE)
        tick(2)
        assert(not HandheldPitMatch(owner) and not pit.running[owner] and HandheldPitRecords(owner)[1].losses == 1, 'the walkout was not counted')
        assert(not ally:isSpawned() and not foe:isSpawned())
        -- A lost connection counts as nothing.
        player:gotoZone(xi.zone.THE_COLOSSEUM)
        tick(2)
        sign(player, 'Kaheema', 'Novice ladder', 'Yasheef, level 2', 'To the platform')
        match = pit.running[owner]
        untilFight(player, match)
        pit.left(player, false)
        assert(not HandheldPitMatch(owner) and HandheldPitRecords(owner)[1].losses == 1)
        -- A crash leaves the row behind. The next visit finds it, without a win or a loss.
        sign(player, 'Kaheema', 'Novice ladder', 'Yasheef, level 2', 'To the platform')
        match = pit.running[owner]
        ally, foe = monsters(match)
        match.over = true
        pit.left(player, true) -- The test's stand-in for a process that is gone: the monsters leave, the row stays.
        assert(HandheldPitMatch(owner).state == 'running')
        player:gotoZone(xi.zone.AHT_URHGAN_WHITEGATE)
        player:gotoZone(xi.zone.THE_COLOSSEUM)
        tick(2)
        talk(player, 'Kaheema')
        local text
        choose(player, 'Never mind')
        assert(not HandheldPitMatch(owner))
        local records = HandheldPitRecords(owner)
        assert(records[1].wins == 0 and records[1].losses == 1 and records[1].beaten == 0 and player:getCurrency('jetton') == 0, 'an interrupted match counted')
        -- A crash between the gong and the desk: the result waits and is paid once.
        sign(player, 'Kaheema', 'Novice ladder', 'Yasheef, level 2', 'To the platform')
        match = pit.running[owner]
        ally, foe = monsters(match)
        untilFight(player, match)
        foe:setHP(1)
        fightOut(player, match, 'win')
        player:gotoZone(xi.zone.AHT_URHGAN_WHITEGATE)
        player:gotoZone(xi.zone.THE_COLOSSEUM)
        tick(2)
        assert(HandheldPitMatch(owner).state == 'decided' and player:getCurrency('jetton') == 0)
        -- Nothing else starts before it is collected, and the same result is never decided twice.
        assert(HandheldPitBook(player, 0, 1, 1, 10, 10) == 'open')
        assert(not HandheldPitDecide(owner, HandheldPitMatch(owner).id, { outcome = 'win', exp = 200, jettons = 200, week = pit.week() }))
        assert(not HandheldPitVoid(owner, HandheldPitMatch(owner).id), 'a decided match was thrown away')
        collect(player, 'Kaheema')
        assert(player:getCurrency('jetton') == 25 and held(player).exp == 5 and HandheldPitRecords(owner)[1].beaten == 1)
        assert(HandheldPitCollect(player, match.row.id, nil) == 'missing')
        assert(player:getCurrency('jetton') == 25)
    end)

    it('pays the jettons alone when the monster is gone and refuses another one in its place', function()
        local player = spawn()
        monster(player)
        sign(player, 'Kaheema', 'Novice ladder', 'Yasheef, level 2', 'To the platform')
        local match = pit.running[player:getID()]
        local _, foe = monsters(match)
        untilFight(player, match)
        foe:setHP(1)
        fightOut(player, match, 'win')
        player:delItem(OFFICIAL, 1)
        monster(player, { poolId = 41, nameFirst = 3 })
        talk(player, 'Kaheema')
        choose(player, 'I will bring it')
        tick(1)
        assert(HandheldPitMatch(player:getID()).state == 'decided' and held(player).exp == 0 and player:getCurrency('jetton') == 0)
        talk(player, 'Kaheema')
        choose(player, 'Only the jettons')
        tick(1)
        assert(not HandheldPitMatch(player:getID()) and player:getCurrency('jetton') == 25 and held(player).exp == 0 and held(player).poolId == 41)
        -- A booked match also needs the monster that was signed up. It can be cancelled for free.
        sign(player, 'Kaheema', 'Novice ladder', 'Tipo-Ripo, level 4', 'Not yet')
        player:delItem(OFFICIAL, 1)
        monster(player)
        player.entities:gotoAndTrigger('Kanawawa')
        tick(1)
        assert(not pit.running[player:getID()] and HandheldPitMatch(player:getID()).state == 'booked')
        talk(player, 'Kaheema')
        choose(player, 'Cancel the match')
        tick(1)
        assert(not HandheldPitMatch(player:getID()))
        assert(HandheldPitRecords(player:getID())[1].losses == 0)
    end)

    it('opens each ladder by level, holds a strong monster to its limit and crowns it once', function()
        local player = spawn()
        local owner = player:getID()
        monster(player, { level = 40, discipline = 127 })
        talk(player, 'Salyadh')
        choose(player, 'Champion ladder')
        tick(2)
        assert(not HandheldPitMatch(owner), 'level 40 entered the Champion ladder')
        local title = player:getTitle()
        for index = 1, #pit.trainers[1] do
            local trainer = pit.trainers[1][index].trainer
            local level = pit.trainerLevel(1, index)
            sign(player, 'Kaheema', 'Novice ladder', string.format('%s, level %d', trainer, level), 'To the platform')
            local match = pit.running[owner]
            local ally, foe = monsters(match)
            assert(ally:getMainLvl() == 15 and foe:getMainLvl() == level, 'the ladder limit was ignored')
            untilFight(player, match)
            foe:setHP(1)
            fightOut(player, match, 'win')
            collect(player, 'Kaheema')
            assert(HandheldPitRecords(owner)[1].beaten == index)
        end
        assert(player:getTitle() ~= title and player:hasTitle(xi.title.ANIMAL_TRAINER))
        -- 10 purses of 20, the crown of 500, and what ten matches against weaker trainers pay.
        local earned = 0
        for index = 1, 10 do earned = earned + pit.matchPay(15, pit.trainerLevel(1, index), 'win') end
        assert(player:getCurrency('jetton') == 200 + 500 + earned, player:getCurrency('jetton') .. ' jettons, ' .. earned .. ' earned')
        talk(player, 'Kaheema')
        choose(player, 'Novice ladder')
        local menu = choose(player, 'Rematch: Halmaad')
        assert(menu[1] == 'Novice ladder: you lead it' and menu[3] == 'Never mind')
        choose(player, 'To the platform')
        local match = pit.running[owner]
        local _, foe = monsters(match)
        untilFight(player, match)
        foe:setHP(1)
        fightOut(player, match, 'win')
        local before = player:getCurrency('jetton')
        collect(player, 'Kaheema')
        assert(player:getCurrency('jetton') == before + 100, 'the crown was paid again')
        -- Ten matches of a week count.
        local week = HandheldPitWeek(owner, pit.week())
        assert(week.matches == 11 and week.points == 100, week.points .. ' points')
    end)

    it('grows a monster by its retail limits', function()
        local match = { exp = 200, discipline = 4, temper = 2, aggression = -2 }
        local skills = pit.copySkills()
        skills[1] = { skillId = xi.pankration.feralSkill.ATTACK_BONUS, level = 49 }
        skills[2] = { skillId = xi.pankration.feralSkill.ATTACK_15PCT, level = 0 }
        skills[6] = { skillId = xi.pankration.feralSkill.AUTO_REGEN, level = 50 }
        local after, grown = pit.afterMatch({ level = 9, exp = 100, discipline = 125, temperament = 14, aggressiveness = 1, feralSkills = skills }, match)
        assert(after.level == 11 and after.exp == 300 - 127 - 130 and after.discipline == 127 and after.temperament == 15 and after.aggressiveness == 0)
        assert(grown == 1 and after.feralSkills[1].level == 50 and after.feralSkills[2].level == 0 and after.feralSkills[6].level == 50)
        after = pit.afterMatch({ level = 49, exp = 240, discipline = 0, temperament = 7, aggressiveness = 7, feralSkills = skills }, match)
        assert(after.level == 50 and after.exp == 0)
        assert(pit.matchPay(10, 18, 'win') == 200 and pit.matchPay(10, 18, 'loss') == 100 and pit.matchPay(10, 10, 'draw') == 50 and pit.matchPay(40, 10, 'win') == 5 and pit.matchPay(10, 10, 'forfeit') == 0)
        assert(pit.obeyChance(0) == 25 and pit.obeyChance(127) == 95)
        assert(pit.week(345600) == 0 and pit.week(345600 + 604799) == 0 and pit.week(345600 + 604800) == 1) -- Monday, 1970-01-05 00:00 UTC
    end)
end)

describe('Handheld Pankration: weeks, prizes and the rule', function()
    it('settles a week once, however many boundaries were missed', function()
        local player = spawn()
        local owner, realWeek = player:getID(), pit.week
        monster(player, { level = 10 })
        local function won()
            sign(player, 'Kaheema', 'Practice match', 'Stronger opponent (' .. held(player).level + 3 .. ')', 'To the platform')
            local match = pit.running[owner]
            local _, foe = monsters(match)
            untilFight(player, match)
            foe:setHP(1)
            fightOut(player, match, 'win')
            collect(player, 'Kaheema')
        end
        local now = realWeek()
        won()
        assert(HandheldPitWeek(owner, now).points == 13)
        local list = pit.weekTable(player)
        assert(#list == 10)
        local before = player:getCurrency('jetton')
        -- Two Mondays pass without a visit.
        pit.week = function(at) return realWeek(at) + 2 end
        talk(player, 'Kaheema')
        tick(1)
        local lines = table.concat((heard(player)), '\n')
        assert(string.find(lines, 'An earlier week is settled: place 10 of 10 with 13 points. Prize: 50 jettons.', 1, true), lines)
        assert(player:getCurrency('jetton') == before + 50, 'the weekly prize was ' .. player:getCurrency('jetton') - before)
        for _ = 1, 2 do talk(player, 'Salyadh') tick(1) end
        assert(player:getCurrency('jetton') == before + 50, 'a week paid twice')
        assert(HandheldPitWeek(owner, now + 1).matches == 0 and #HandheldPitOpenWeeks(owner, now + 2) == 0, 'the week without a match left something')
        won() -- This one belongs to the new week.
        assert(HandheldPitWeek(owner, now + 2).points == 13 and HandheldPitWeek(owner, now).points == 13)
        -- The clock can also go back. An old week stays settled.
        pit.week = realWeek
        before = player:getCurrency('jetton')
        talk(player, 'Kaheema')
        tick(1)
        assert(player:getCurrency('jetton') == before)
        -- The same week always has the same rivals, and their scores leave room for everybody.
        local first, again = {}, {}
        for index, row in ipairs((pit.weekTable(player))) do first[index] = row.name .. row.points end
        for index, row in ipairs((pit.weekTable(player))) do again[index] = row.name .. row.points end
        assert(table.concat(first) == table.concat(again))
    end)

    it('sells working prizes for jettons, with their limits', function()
        local player = spawn()
        local owner = player:getID()
        player:addCurrency('jetton', 20000)
        local function zandjarl(...)
            talk(player, 'Zandjarl')
            for _, label in ipairs({ ... }) do choose(player, label) end
            tick(2)
            return table.concat((heard(player)), '\n')
        end
        -- Wins come first.
        assert(string.find(zandjarl('Prizes', 'Chariot Band'), 'Come back with 3 wins in the Pit. You have 0.', 1, true))
        local wins = pit.wins
        pit.wins = function() return 25 end
        zandjarl('Prizes', 'Chariot Band', 'Buy it')
        local band = player:findItem(xi.item.CHARIOT_BAND)
        assert(band and player:getCurrency('jetton') == 19000)
        -- A full bag and an empty purse cost nothing.
        while player:getFreeSlotsCount() > 0 do player:addItem(xi.item.BRONZE_SWORD) end
        assert(string.find(zandjarl('Prizes', 'Empress Band', 'Buy it'), 'Your bags are full', 1, true))
        assert(not player:hasItem(xi.item.EMPRESS_BAND) and player:getCurrency('jetton') == 19000)
        for _ = 1, 4 do player:delItem(xi.item.BRONZE_SWORD, 1) end
        player:delCurrency('jetton', 18900)
        assert(string.find(zandjarl('Prizes', 'Empress Band', 'Buy it'), 'That costs 1500, and you have 100 jettons', 1, true))
        assert(not player:hasItem(xi.item.EMPRESS_BAND) and player:getCurrency('jetton') == 100)
        player:addCurrency('jetton', 19900)

        -- The band works, its time does not stack, and a recharge restores its charges once.
        player:equipItem(xi.item.CHARIOT_BAND)
        xi.test.world:skipTime(10)
        player.actions:useItem(player, band:getSlotID())
        for _ = 1, 10 do tick(1, 1) end
        local dedication = player:getStatusEffect(xi.effect.DEDICATION)
        assert(dedication and dedication:getPower() == 75 and dedication:getSubPower() == 10000, 'the Chariot Band had no effect')
        assert(player:findItem(xi.item.CHARIOT_BAND):getExData().remainingCharges == 6)
        assert(string.find(zandjarl('Prizes', 'Chariot Band', 'Recharge it'), 'take it off first', 1, true))
        player:unequipItem(xi.slot.RING1)
        player:unequipItem(xi.slot.RING2)
        tick(2)
        zandjarl('Prizes', 'Chariot Band', 'Recharge it')
        assert(player:findItem(xi.item.CHARIOT_BAND):getExData().remainingCharges == 7 and player:getCurrency('jetton') == 19500)
        assert(string.find(zandjarl('Prizes', 'Chariot Band', 'Recharge it'), 'still has every charge', 1, true) and player:getCurrency('jetton') == 19500)

        -- Shaper's Shawl raises crafting gains by its own modifier while it is worn.
        zandjarl('Prizes', 'Shaper\'s Shawl', 'Buy it')
        local rate = player:getMod(xi.mod.SYNTH_SKILL_GAIN)
        player:equipItem(xi.item.SHAPERS_SHAWL)
        tick(2)
        assert(player:getMod(xi.mod.SYNTH_SKILL_GAIN) > rate, 'the shawl does nothing')

        -- The course doubles skill gains for its hour, ends cleanly and needs a rest.
        local combat, magic = player:getMod(xi.mod.COMBAT_SKILLUP_RATE), player:getMod(xi.mod.MAGIC_SKILLUP_RATE)
        local before = player:getCurrency('jetton')
        zandjarl('Skill course', 'Take the course')
        assert(player:getMod(xi.mod.COMBAT_SKILLUP_RATE) == combat + 100 and player:getMod(xi.mod.MAGIC_SKILLUP_RATE) == magic + 100 and player:getCurrency('jetton') == before - 300)
        assert(string.find(zandjarl('Skill course'), 'Come back in 20 hours', 1, true) and player:getCurrency('jetton') == before - 300)
        player:delStatusEffect(xi.effect.PROWESS_SKILL_RATE)
        assert(player:getMod(xi.mod.COMBAT_SKILLUP_RATE) == combat and player:getMod(xi.mod.MAGIC_SKILLUP_RATE) == magic)
        player:addStatusEffect(xi.effect.PROWESS_SKILL_RATE, { power = 40, duration = 60, origin = player }) -- Grounds of Valor
        assert(player:getMod(xi.mod.COMBAT_SKILLUP_RATE) == combat, 'the stock effect changed')

        -- Services.
        monster(player, { temperament = 15, aggressiveness = 0, discipline = 90, level = 50 })
        before = player:getCurrency('jetton')
        zandjarl('Monster services', 'Calm its temper (500)')
        zandjarl('Monster services', 'Forget discipline (500)')
        zandjarl('Monster services', 'Extra skill slot (5000)')
        local mine = held(player)
        assert(mine.temperament == 7 and mine.aggressiveness == 7 and mine.discipline == 0 and HandheldPitServices(owner).slot == 1 and player:getCurrency('jetton') == before - 6000)
        talk(player, 'Zandjarl')
        choose(player, 'Monster services')
        local menu = choose(player, 'Never mind')
        for _, label in ipairs(menu) do assert(not string.find(label, 'Extra skill slot', 1, true), 'sold twice') end
        -- His stock exchange is still behind the first choice.
        talk(player, 'Zandjarl')
        choose(player, 'Plates and helms')
        player.events:finish(1900, 1)
        assert(player:hasItem(xi.item.SOULTRAPPER), 'no Soultrapper with ' .. player:getFreeSlotsCount() .. ' free slots')
        assert(player:getCurrency('jetton') == before - 6002, before - player:getCurrency('jetton') .. ' jettons were spent')
        pit.wins = wins
    end)

    it('sells nothing that can become gil', function()
        -- Zandjarl's own exchange, the plates and reflectors, and this project's prizes.
        local goods = { xi.item.SOULTRAPPER, xi.item.SOULTRAPPER_2000, xi.item.BLANK_SOUL_PLATE, xi.item.BLANK_HIGH_SPEED_SOUL_PLATE, PLATE, REFLECTOR, OFFICIAL, 16134, 16135, 16136, 16137 }
        for _, prize in ipairs(pit.prizes) do goods[#goods + 1] = prize.item end
        for _, id in ipairs(goods) do
            local item = GetItemByID(id)
            assert(bit.band(item:getFlag(), xi.itemFlag.NO_AUCTION) ~= 0 and item:getBasePrice() == 0, item:getName() .. ' can be sold')
        end
    end)

    it('closes by its rule without losing anything', function()
        local player = spawn()
        local owner = player:getID()
        monster(player)
        player:addCurrency('jetton', 10)
        sign(player, 'Kaheema', 'Novice ladder', 'Yasheef, level 2', 'To the platform')
        local match = pit.running[owner]
        untilFight(player, match)
        rule(0)
        assert(not pit.running[owner] and not HandheldPitMatch(owner), 'the match went on')
        for _, name in ipairs({ 'Kaheema', 'Kanawawa', 'Abhrem', 'Kadjayhal', 'Bebo_Jhatabia' }) do
            talk(player, name)
            tick(2)
            local lines, menu = heard(player)
            assert(not menu and string.find(table.concat(lines, '\n'), 'The Pit is closed', 1, true), name)
        end
        talk(player, 'Zandjarl')
        player.events:finish(1900, 1)
        assert(player:hasItem(xi.item.SOULTRAPPER), 'the stock exchange closed too')
        rule(1)
        assert(held(player).level == 10 and player:getCurrency('jetton') == 8)
        local records = HandheldPitRecords(owner)
        assert(not records[1], 'a closed match counted')
        sign(player, 'Kaheema', 'Novice ladder', 'Yasheef, level 2', 'Not yet')
        assert(HandheldPitMatch(owner).state == 'booked')
    end)
end)
