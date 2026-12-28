-- Assault, Nyzul Isle, Salvage, Dynamis and Aht Urhgan mission instances with a solo
-- player and their personal mates. Every step goes through the zone's own NPC scripts.
local function note(...) if os.getenv('HH_DEBUG') == '1' then print('[instances]', ...) end end

local function tick(times, seconds)
    for _ = 1, times or 1 do
        if seconds then xi.test.world:skipTime(seconds) end
        xi.test.world:tick()
    end
end

local function spawn(zone, level, job)
    local player = xi.test.world:spawnPlayer({ zone = zone, job = job or xi.job.WAR, level = level or 75 })
    for _, mission in ipairs({ { xi.mission.log_id.ROV, xi.mission.id.rov.RHAPSODIES_OF_VANADIEL }, { xi.mission.log_id.ASA, xi.mission.id.asa.A_SHANTOTTO_ASCENSION } }) do
        player:addMission(mission[1], mission[2])
    end
    return player
end

local function pass(seconds) tick(seconds, 1) end

-- A script asked the client to change areas. Follow it like the client does.
local function follow(player, zone)
    player:setHP(player:getMaxHP()) -- An unkillable owner may have one point left.
    if player:getZoneID() ~= zone then
        assert(player:isPendingZone(), 'the script did not ask for an area change')
        player:gotoZone(zone)
    end
    player:setUnkillable(true)
    tick(2)
    assert(player:getZoneID() == zone)
end

local names = { 'Mira', 'Tarn', 'Osk', 'Lune', 'Brio' }
local function recruit(player, count, level, job)
    for slot = 1, count do
        assert(HandheldSquadCreate(player:getID(), slot, names[slot], job or xi.job.WAR, 12), 'mate was not saved')
        if level == 75 then HandheldSquadGainXp(player:getID(), slot, job or xi.job.WAR, 10000000) end
    end
end

local function mates(player)
    local list = {}
    for _, member in pairs(player:getPartyWithTrusts()) do
        if member:getObjType() == xi.objType.TRUST and member:getLocalVar('HANDHELD_MATE') == player:getID() then list[#list + 1] = member end
    end
    return list
end

local function call(player, slot)
    local roster = HandheldSquadRoster(player:getID())
    return xi.handheldSquad.api.callMate(player, slot, roster[slot], true)
end

local function callAll(player, count)
    for slot = 1, count do
        local ok, message = call(player, slot)
        assert(ok, message)
    end
end

local function assertSquad(player, count, level)
    local list = mates(player)
    assert(#list == count, string.format('%d of %d mates are here: area %d, order %s, alive %s, event %s, enmity %s, GM %d', #list, count, player:getZoneID(),
        xi.handheldSquad.api.recallOrder(player), tostring(player:isAlive()), tostring(player:isInEvent()), tostring(player:hasEnmity()), player:getGMLevel()))
    for _, mate in ipairs(list) do
        assert(mate:getZoneID() == player:getZoneID(), 'a mate is in another area')
        local theirs, ours = mate:getInstance(), player:getInstance()
        assert((theirs and theirs:getID()) == (ours and ours:getID()), 'a mate is outside the instance')
        if level then assert(mate:getMainLvl() == level, 'mate level ' .. mate:getMainLvl()) end
    end
    return list
end

-- Equipment belongs to other tests, so every enemy is tired here. The owner starts
-- each fight and the squad does its share through its ordinary AI.
local function defeat(player, mobs)
    player:setUnkillable(true)
    local joined = false
    for _, mob in ipairs(mobs) do
        -- Their spells and special moves belong to the stock server's own tests.
        mob:setMagicCastingEnabled(false)
        mob:setMobAbilityEnabled(false)
        for _ = 1, 60 do
            if not mob:isAlive() then break end
            if not mob:getUntargetable() then -- Worms hide between their walks.
                local target = player:getTarget()
                if not player:isEngaged() or not target or target:getID() ~= mob:getID() then
                    if player:isEngaged() then player:disengage() tick(1) end
                    player.entities:moveTo(mob)
                    tick(1)
                    player.actions:engage(mob)
                end
                if player:checkDistance(mob) > 2 then player.entities:moveTo(mob) end
                player:lookAt(mob:getPos()) -- A statue never turns the owner around by itself, and mates wait for a swing.
                -- A single blow must not end it before it fights back and a mate has drawn:
                -- some chariots call the enemies their floor counts when their fight begins.
                if mob:isEngaged() and (joined or _ > 45) then mob:setHP(math.min(mob:getHP(), 15)) else mob:setHP(mob:getMaxHP()) end
            end
            for _, mate in ipairs(mates(player)) do
                mate:setUnkillable(true)
                joined = joined or mate:isEngaged()
            end
            tick(3) -- Mates draw within a second of the owner's swing, so time must not jump here.
        end
        -- A worm that stays down or a mage behind a pillar must not hold up the route.
        if mob:isAlive() then player:claimAndKillMob(mob) end
    end
    pass(3) -- The last defeat is reported a moment later.
    return joined
end

describe('Handheld instances: Assault', function()
    local area, mission = xi.zone.LEUJAOAM_SANCTUM, xi.assault.mission.LEUJAOAM_CLEANSING

    -- Tag, orders and armband through the real NPCs.
    local function enlist(player)
        player:addMission(xi.mission.log_id.TOAU, xi.mission.id.toau.PRESIDENT_SALAHEEM)
        player:addKeyItem(xi.keyItem.PSC_WILDCAT_BADGE)
        player.entities:gotoAndTrigger('Rytaal', { eventId = 268, finishOption = 1 })
        assert(player:hasKeyItem(xi.keyItem.IMPERIAL_ARMY_ID_TAG), 'no ID tag')
        player.entities:gotoAndTrigger('Yahsra', { eventId = 273, finishOption = 1 + bit.lshift(mission, 4) })
        assert(player:hasKeyItem(xi.keyItem.LEUJAOAM_ASSAULT_ORDERS) and player:getCurrentAssault() == mission, 'no orders')
        assert(not player:hasKeyItem(xi.keyItem.IMPERIAL_ARMY_ID_TAG), 'the tag was not used')
        player:gotoZone(xi.zone.CAEDARVA_MIRE)
        tick(2)
    end

    local function armband(player)
        player.entities:gotoAndTrigger('Nareema', { eventId = 149, finishOption = 1 })
        assert(player:hasKeyItem(xi.keyItem.ASSAULT_ARMBAND), 'no armband')
    end

    local function enter(player, cap)
        player.entities:gotoAndTrigger('_272')
        player.events:update(140, cap or 0)
        xi.test.world:tick(xi.tick.TIME)
        assert(player:getInstance() and player:getInstance():getID() == 6900, 'no instance was made')
        player.events:finish(140, 4)
        follow(player, area)
        pass(8)
        return player:getInstance()
    end

    local function points(player) return player:getAssaultPoint(xi.assault.assaultArea.LEUJAOAM_SANCTUM) end

    it('runs one Assault from its tag to its points with two mates and pays once', function()
        local player = spawn(xi.zone.AHT_URHGAN_WHITEGATE)
        recruit(player, 2, 75)
        enlist(player)
        armband(player)
        callAll(player, 2)
        local instance = enter(player)
        assertSquad(player, 2, 75)
        assert(points(player) == 100 and player:getCharVar('assaultEntered') == mission, 'entry was not counted once')
        local worms = {}
        for _, mob in pairs(instance:getMobs()) do if mob:getName() == 'Leujaoam_Worm' then worms[#worms + 1] = mob end end
        assert(#worms == 15)
        assert(defeat(player, worms), 'the mates never joined a fight')
        assert(instance:completed() and instance:getProgress() == 15, 'progress ' .. instance:getProgress())
        for _ = 1, 2 do player.entities:gotoAndTrigger('Ancient_Lockbox') tick(2) end
        local prizes = player:getItemCount(xi.item.UNAPPRAISED_RING) + player:getItemCount(xi.item.UNAPPRAISED_BOX)
        assert(prizes == 1, 'unappraised items: ' .. prizes)
        player.entities:gotoAndTrigger('Rune_of_Release', { eventId = 100, finishOption = 1 })
        -- 1,000 base points, 10% for the leader and 50% for the first clear. 100 of them came on entry.
        assert(points(player) == 1650, 'points ' .. points(player))
        assert(player:getCharVar('AssaultPromotion') == 5 and player:getCharVar('AssaultComplete') == 1)
        player.events:finish(102, 0)
        follow(player, xi.zone.CAEDARVA_MIRE)
        assert(not player:getInstance(), 'the owner kept the instance')
        pass(8)
        assertSquad(player, 2, 75)
        player:gotoZone(xi.zone.AHT_URHGAN_WHITEGATE)
        tick(2)
        assert(#mates(player) == 0, 'the city admits no Trusts')
        player.entities:gotoAndTrigger('Rytaal')
        assert(player:hasCompletedAssault(mission) and player:getCurrentAssault() == 0 and points(player) == 1650, 'the report was not filed once')
    end)

    it('holds the mates to the chosen level cap, fails by time and reports the failure once', function()
        local player = spawn(xi.zone.AHT_URHGAN_WHITEGATE)
        recruit(player, 1, 75)
        -- Nothing opens without orders, and nothing starts without the armband.
        player:gotoZone(xi.zone.CAEDARVA_MIRE)
        tick(2)
        player.entities:gotoAndTrigger('_272')
        player.events:expectNotInEvent()
        player:gotoZone(xi.zone.AHT_URHGAN_WHITEGATE)
        tick(2)
        enlist(player)
        player.entities:gotoAndTrigger('_272')
        player.events:expectNotInEvent()
        assert(not player:getInstance() and points(player) == 0, 'an unprepared owner got in')
        armband(player)
        player:setUnkillable(true)
        callAll(player, 1)
        local instance = enter(player, 3)
        assertSquad(player, 1, 50)
        assert(player:getMainLvl() == 50 and instance:getLevelCap() == 50)
        tick(1, 30 * 60 + 5)
        tick(3, 1)
        assert(player:getCharVar('AssaultFailed') == 1 and points(player) == 100, 'a failed run paid')
        player.events:finish(102, 0)
        follow(player, xi.zone.CAEDARVA_MIRE)
        pass(10)
        assertSquad(player, 1, 75)
        player:gotoZone(xi.zone.AHT_URHGAN_WHITEGATE)
        tick(2)
        player.entities:gotoAndTrigger('Rytaal')
        assert(not player:hasCompletedAssault(mission) and player:getCurrentAssault() == 0 and points(player) == 100, 'the failure was not reported once')
    end)
end)

describe('Handheld instances: Nyzul Isle', function()
    local area, mission = xi.zone.NYZUL_ISLE, xi.assault.mission.NYZUL_ISLE_INVESTIGATION
    local objective = xi.nyzul.objective
    local npc = zones[area].npc

    local function enter(player)
        player:addMission(xi.mission.log_id.TOAU, xi.mission.id.toau.PRESIDENT_SALAHEEM)
        player:addKeyItem(xi.keyItem.PSC_WILDCAT_BADGE)
        player.entities:gotoAndTrigger('Rytaal', { eventId = 268, finishOption = 1 })
        player.entities:gotoAndTrigger('Sorrowful_Sage', { eventId = 278, finishOption = 1 + bit.lshift(mission, 4) })
        assert(player:hasKeyItem(xi.keyItem.NYZUL_ISLE_ASSAULT_ORDERS) and player:getCurrentAssault() == mission, 'no orders')
        player:gotoZone(xi.zone.ALZADAAL_UNDERSEA_RUINS)
        tick(2)
        callAll(player, 2)
        player.entities:gotoAndTrigger('_20m')
        player.events:update(405, 0)
        xi.test.world:tick(xi.tick.TIME)
        assert(player:getInstance() and player:getInstance():getID() == 7704, 'no instance was made')
        player.events:finish(405, utils.EVENT_CANCELLED_OPTION)
        player.events:finish(116, 1)
        follow(player, area)
        pass(8)
        if player:isInEvent() then
            assert(#mates(player) == 0, 'mates were called during a scene')
            player.events:finish(nil, 0)
            pass(5)
        end
        assertSquad(player, 2, 75)
        assert(not player:hasKeyItem(xi.keyItem.NYZUL_ISLE_ASSAULT_ORDERS), 'the orders were not used')
        return player:getInstance()
    end

    -- The next floor starts with the scene that every transfer shows.
    local function arrive(player, instance, wanted, lamps)
        for _ = 1, 6 do
            if player:isInEvent() then break end
            pass(1)
        end
        instance:setLocalVar('freeFloor', 1) -- No free floor and no gears with random penalties.
        player.events:update(95, 0)
        instance:setLocalVar('gearObjective', 0)
        if wanted then instance:setStage(wanted) end
        local random = math.randomInt
        if lamps then
            math.randomInt = function(low, high) return low == 1 and high == 3 and lamps or random(low, high) end
        end
        player.events:finish(95, 0)
        math.randomInt = random
        pass(4)
    end

    local function rune(instance)
        for id = npc.RUNE_OF_TRANSFER_OFFSET, npc.RUNE_OF_TRANSFER_OFFSET + 1 do
            local found = GetNPCByID(id, instance)
            if found:getStatus() == xi.status.NORMAL then return found end
        end
    end

    local function enemies(instance)
        local list = {}
        for _, mob in pairs(instance:getMobs()) do if mob:isSpawned() and mob:isAlive() then list[#list + 1] = mob end end
        return list
    end

    local function start(player, instance, floor, wanted, lamps)
        player.entities:gotoAndTrigger('Rune_of_Transfer_Start')
        assert(player:hasKeyItem(xi.keyItem.RUNIC_DISC))
        player.entities:gotoAndTrigger('Rune_of_Transfer_Start', { eventId = 94, finishOption = floor })
        arrive(player, instance, wanted, lamps)
    end

    local function leave(player, instance)
        player.entities:gotoAndTrigger(rune(instance))
        player.events:update(201, 1)
        player.events:finish(201, 1)
        player.events:finish(1, 0)
        follow(player, xi.zone.ALZADAAL_UNDERSEA_RUINS)
        pass(10)
    end

    it('clears floors with mates, keeps the disc and pays the tokens once', function()
        local player = spawn(xi.zone.AHT_URHGAN_WHITEGATE)
        recruit(player, 2, 75)
        local instance = enter(player)
        start(player, instance, 1, objective.ELIMINATE_ALL_ENEMIES)
        for floor = 1, 3 do
            assert(instance:getLocalVar('Nyzul_Current_Floor') == floor, 'floor ' .. instance:getLocalVar('Nyzul_Current_Floor'))
            assert(rune(instance) and rune(instance):getAnimationSub() == 0, 'the rune was lit before the objective')
            local list = enemies(instance)
            assert(#list > 1)
            assert(defeat(player, list), 'the mates never joined a fight')
            assert(rune(instance):getAnimationSub() == 1, 'the objective of floor ' .. floor .. ' did not count')
            if floor < 3 then
                player.entities:gotoAndTrigger(rune(instance))
                player.events:update(201, 2)
                player.events:finish(201, 2)
                arrive(player, instance, floor == 1 and objective.ELIMINATE_ENEMY_LEADER or objective.ELIMINATE_SPECIFIED_ENEMY)
                pass(6)
                for _, mate in ipairs(assertSquad(player, 2, 75)) do
                    assert(mate:checkDistance(player) < 30, 'a mate stayed on the previous floor')
                end
            end
        end
        local tokens = player:getCurrency('nyzul_isle_assault_point')
        assert(tokens == 0)
        leave(player, instance)
        tokens = player:getCurrency('nyzul_isle_assault_point')
        assert(tokens > 0 and player:getCharVar('NyzulFloorProgress') == 3, string.format('%d tokens, disc at %d', tokens, player:getCharVar('NyzulFloorProgress')))
        assertSquad(player, 2, 75)
        player:gotoZone(xi.zone.AHT_URHGAN_WHITEGATE)
        tick(2)
        player.entities:gotoAndTrigger('Rytaal')
        assert(player:hasCompletedAssault(mission) and player:getCurrency('nyzul_isle_assault_point') == tokens, 'paid twice')
    end)

    it('lights the shared lamps only with a living mate at each of them', function()
        local player = spawn(xi.zone.AHT_URHGAN_WHITEGATE)
        recruit(player, 2, 75)
        local instance = enter(player)
        start(player, instance, 1, objective.ACTIVATE_ALL_LAMPS, xi.nyzul.lampsObjective.ACTIVATE_ALL)
        for _, mob in ipairs(enemies(instance)) do DespawnMob(mob:getID(), instance) end
        pass(2)
        assert(instance:getLocalVar('[Lamp]count') == 2, 'three lamps for a small party')
        local lamps = {}
        for id = npc.RUNIC_LAMP_OFFSET, npc.RUNIC_LAMP_OFFSET + 2 do lamps[#lamps + 1] = GetNPCByID(id, instance) end
        local function lit()
            local count = 0
            for _, lamp in ipairs(lamps) do if lamp:getAnimationSub() == 1 then count = count + 1 end end
            return count
        end
        xi.handheldSquad.api.dismissSlot(player, 2)
        pass(2)
        assert(#mates(player) == 1)
        player.entities:gotoAndTrigger(lamps[1], { eventId = 3, finishOption = 1 })
        assert(lit() == 2 and rune(instance):getAnimationSub() == 0, 'one mate lit ' .. lit() - 1)
        pass(10)
        assert(lit() == 0, 'the lamps stay lit')
        for _, lamp in ipairs(lamps) do
            assert(lamp:getLocalVar('[Lamp]Wait') == 0 or lamp:getLocalVar('[Lamp]Wait') > GetSystemTime(), 'no cooldown')
            lamp:setLocalVar('[Lamp]Wait', 0) -- Half a minute of the real clock, which this engine does not move.
        end
        local ok, message = call(player, 2)
        assert(ok, message)
        player.entities:gotoAndTrigger(lamps[2], { eventId = 3, finishOption = 1 })
        assert(lit() == 3 and rune(instance):getAnimationSub() == 1, lit() .. ' lamps')
        leave(player, instance)
        assert(player:getCharVar('NyzulFloorProgress') == 1)
    end)
end)

describe('Handheld instances: Salvage', function()
    local ruins = xi.zone.ALZADAAL_UNDERSEA_RUINS

    local function enter(player, door, event, area, id)
        player.entities:gotoAndTrigger(door)
        player.events:update(event, 0)
        xi.test.world:tick(xi.tick.TIME)
        assert(player:getInstance() and player:getInstance():getID() == id, 'no instance was made')
        player.events:finish(event, 4)
        follow(player, area)
        pass(8)
        if player:isInEvent() then
            player.events:finish(nil, 0)
            pass(6)
        end
        return player:getInstance()
    end

    local function power(entity, effect)
        local found = entity:getStatusEffect(effect)
        return found and found:getPower() or 0
    end

    local function spawned(instance)
        local list = {}
        for _, mob in pairs(instance:getMobs()) do if mob:isSpawned() and mob:isAlive() then list[#list + 1] = mob end end
        return list
    end

    local function zhayolm(route)
        local player = spawn(ruins)
        recruit(player, 2, 75)
        player:setUnkillable(true)
        player.entities:gotoAndTrigger('_20v')
        player.events:expectNotInEvent()
        player:addKeyItem(xi.keyItem.REMNANTS_PERMIT)
        callAll(player, 2)
        local instance = enter(player, '_20v', 407, xi.zone.ZHAYOLM_REMNANTS, 7300)
        assert(not player:hasKeyItem(xi.keyItem.REMNANTS_PERMIT), 'the permit was not used')
        assert(power(player, xi.effect.OMERTA) == 63 and power(player, xi.effect.IMPAIRMENT) == 3)
        for _, mate in ipairs(assertSquad(player, 2, 75)) do
            for _, effect in ipairs({ xi.effect.OMERTA, xi.effect.IMPAIRMENT, xi.effect.DEBILITATION }) do
                assert(power(mate, effect) == power(player, effect), 'a mate has other locks than the owner')
            end
            assert(mate:getSubLvl() == 0)
        end
        xi.salvage.onCellItemUse(player, xi.effect.IMPAIRMENT, 0x01, 8)
        xi.salvage.onCellItemUse(player, xi.effect.OMERTA, 0x22, 9)
        for _, mate in ipairs(mates(player)) do
            assert(power(mate, xi.effect.IMPAIRMENT) == 2 and power(mate, xi.effect.OMERTA) == 63 - 0x22, 'a cell freed only the owner')
        end
        -- Every floor: defeat what stands there, open what is open, step on the plate.
        local ID = zones[xi.zone.ZHAYOLM_REMNANTS].npc
        local doors =
        {
            { ID.DOOR_1_0, ID.DOOR_1_0 + route[1] }, { ID.DOOR_2_1, ID.DOOR_2_2, ID.DOOR_2_3, ID.DOOR_2_4 },
            { route[3] == 6 and ID.DOOR_3_1 or ID.DOOR_3_2 }, { ID.DOOR_4_1, ID.DOOR_4_2 }, { ID.DOOR_5_1, ID.DOOR_5_2 }, { ID.DOOR_6_1 }, { ID.DOOR_7_1 },
        }
        for step = 1, 12 do
            local stage = instance:getStage()
            note('floor', stage, instance:getProgress(), #spawned(instance))
            for _ = 1, 4 do
                local list = spawned(instance)
                if #list == 0 then break end
                -- The squad shows its part on every floor. The harness clears the rest.
                -- A chariot calls the gears that count for its floor when its fight begins.
                -- On floor 4 the first rampart that is attacked sends the others away, and only
                -- the one of the day of entry opens the way.
                local ramparts = { [xi.day.FIRESDAY] = 'First', [xi.day.EARTHSDAY] = 'First', [xi.day.WATERSDAY] = 'Second', [xi.day.WINDSDAY] = 'Second',
                    [xi.day.ICEDAY] = 'Third', [xi.day.LIGHTNINGDAY] = 'Third', [xi.day.LIGHTSDAY] = 'Fourth', [xi.day.DARKSDAY] = 'Fourth' }
                local rampart = ramparts[instance:getLocalVar('dayElement') - 1] .. '_Rampart'
                local function leads(mob) return mob:getName():find('Chariot') ~= nil or mob:getName() == rampart end
                table.sort(list, function(a, b) return leads(a) and not leads(b) end)
                local fights = {}
                for _, mob in ipairs(list) do
                    if #fights < 2 and not mob:getName():find('Gear') and not mob:getName():find('Poroggo') then fights[#fights + 1] = mob end
                end
                defeat(player, fights)
                for _, mob in ipairs(list) do if mob:isAlive() then player:claimAndKillMob(mob) end end
                pass(3)
            end
            if instance:completed() then break end
            for _, door in ipairs(doors[stage]) do
                player.entities:gotoAndTrigger(GetNPCByID(door, instance))
                if player:isInEvent() then player.events:finish(300, 1) end
                tick(2)
            end
            note('doors', stage, instance:getLocalVar('stageComplete'))
            if route[stage] then
                assert(instance:getLocalVar('stageComplete') == stage, string.format('floor %d did not finish: 6th Door %d, %d enemies left', stage, instance:getLocalVar('6th Door'), #spawned(instance)))
                local plate = route[stage]
                GetCachedInstanceScript(7300).onTriggerAreaEnter(player, { getTriggerAreaID = function() return plate end })
                player.events:update(199 + plate, 1)
                player.events:finish(199 + plate, 1)
                pass(12)
                assert(instance:getStage() == stage + 1, 'the plate of floor ' .. stage .. ' led to ' .. instance:getStage())
            end
        end
        assert(instance:completed(), 'the last chariot did not end the run')
        assert(player:getZoneID() == xi.zone.ZHAYOLM_REMNANTS)
        GetCachedInstanceScript(7300).onTriggerAreaEnter(player, { getTriggerAreaID = function() return instance:getLocalVar('exitPoint') end })
        player.events:finish(211, 1)
        player.events:finish(1, 0)
        follow(player, ruins)
        pass(10)
        for _, effect in ipairs({ xi.effect.OMERTA, xi.effect.IMPAIRMENT, xi.effect.DEBILITATION, xi.effect.ENCUMBRANCE_I, xi.effect.OBLIVISCENCE }) do
            assert(not player:hasStatusEffect(effect), 'the owner left with a lock: ' .. effect)
            for _, mate in ipairs(assertSquad(player, 2, 75)) do assert(not mate:hasStatusEffect(effect), 'a mate left with a lock') end
        end
    end

    -- Opens whatever is open, defeats whatever appears, until the floor is finished.
    local function bhaflau(route)
        local area, id = xi.zone.BHAFLAU_REMNANTS, 7500
        local player = spawn(ruins)
        recruit(player, 2, 75)
        player:addKeyItem(xi.keyItem.REMNANTS_PERMIT)
        callAll(player, 2)
        local instance = enter(player, '_20w', 409, area, id)
        assert(not player:hasKeyItem(xi.keyItem.REMNANTS_PERMIT), 'the permit was not used')
        local doors = {}
        for name, door in pairs(zones[area].npc) do if name:find('DOOR') and type(door) == 'number' then doors[#doors + 1] = { name, door } end end
        for _ = 1, 8 do
            local stage = instance:getStage()
            for round = 1, 8 do
                local list = spawned(instance)
                note('bhaflau', stage, instance:getProgress(), #list, instance:getLocalVar('stageComplete'))
                for _, mob in ipairs(list) do if mob:isAlive() then player:claimAndKillMob(mob) end end
                pass(3)
                if instance:completed() or instance:getLocalVar('stageComplete') == stage then break end
                for _, door in ipairs(doors) do
                    local npc = GetNPCByID(door[2], instance)
                    if npc:getLocalVar('unSealed') == 1 and npc:getAnimation() == xi.animation.CLOSE_DOOR then
                        player.entities:gotoAndTrigger(npc)
                        if player:isInEvent() then player.events:finish(nil, 1) end
                        tick(2)
                    end
                end
            end
            if instance:completed() then break end
            assert(instance:getLocalVar('stageComplete') == stage, 'floor ' .. stage .. ' did not finish')
            local plate = route[stage]
            GetCachedInstanceScript(id).onTriggerAreaEnter(player, { getTriggerAreaID = function() return plate end })
            player.events:update(199 + plate, 1)
            player.events:finish(199 + plate, 1)
            pass(12)
            assert(instance:getStage() == stage + 1, 'the plate of floor ' .. stage .. ' led to ' .. instance:getStage())
        end
        assert(instance:completed(), 'the last chariot did not end the run')
        GetCachedInstanceScript(id).onTriggerAreaEnter(player, { getTriggerAreaID = function() return instance:getLocalVar('exitPoint') end })
        player.events:finish(208, 1)
        player.events:finish(1, 0)
        follow(player, ruins)
        pass(10)
        assertSquad(player, 2, 75)
    end

    it('runs Bhaflau Remnants to its last chariot', function()
        bhaflau({ 1, 2, 6, 8 })
        bhaflau({ 1, 3, 7, 8 })
        bhaflau({ 1, 4, 6, 8 })
        bhaflau({ 1, 5, 7, 8 })
    end)

    it('runs Zhayolm Remnants from the permit to the last chariot with mates under the same locks', function()
        zhayolm({ 1, 5, 6, 8, 10, 11 })
    end)

    it('finishes Zhayolm by its other floors too', function()
        zhayolm({ 2, 5, 7, 9, 10, 11 })
        zhayolm({ 3, 5, 6, 9, 10, 11 })
        zhayolm({ 4, 5, 7, 8, 10, 11 })
    end)
end)

describe('Handheld instances: Dynamis', function()
    local city, area = xi.zone.SOUTHERN_SAN_DORIA, xi.zone.DYNAMIS_SAN_DORIA

    local function scenes(player)
        for _ = 1, 6 do
            tick(1)
            if player:isInEvent() then player.events:finish(nil, 0) end
        end
    end

    local function arrive(player, zone)
        follow(player, zone)
        pass(8)
        scenes(player)
    end

    local function minutes(player)
        local effect = player:getStatusEffect(xi.effect.DYNAMIS)
        return effect and math.floor(effect:getTimeRemaining() / 60000 + 0.5) or 0
    end

    it('holds entry rights, time and victory to the owner while mates fight along', function()
        local player = spawn(city)
        recruit(player, 2, 75)
        player:setUnkillable(true)
        scenes(player)
        player.entities:gotoAndTrigger('Trail_Markings')
        player.events:expectNotInEvent()
        player:addKeyItem(xi.keyItem.PRISMATIC_HOURGLASS)
        player:addKeyItem(xi.keyItem.VIAL_OF_SHROUDED_SAND)
        -- Called before the city, so they travel along without a body there.
        player:gotoZone(xi.zone.WEST_RONFAURE)
        tick(2)
        callAll(player, 2)
        player:gotoZone(city)
        scenes(player)
        assert(#mates(player) == 0)
        player.entities:gotoAndTrigger('Trail_Markings', { eventId = 961, finishOption = 0 })
        if player:isInEvent() then player.events:finish(692, 0) end
        arrive(player, area)
        assert(minutes(player) == 60, minutes(player) .. ' minutes')
        assertSquad(player, 2, 75)
        for _, mate in ipairs(mates(player)) do assert(not mate:hasStatusEffect(xi.effect.DYNAMIS), 'a mate holds its own time') end

        -- A monster that extends the time pays once, whoever lands the blow.
        local extra = zones[area].mob.TIME_EXTENSION[1]
        assert(defeat(player, { GetMobByID(extra.mob) }), 'the mates never joined')
        assert(player:hasKeyItem(extra.ki) and minutes(player) >= 67 and minutes(player) <= 70, minutes(player) .. ' minutes after one extension')
        GetMobByID(extra.mob):spawn()
        tick(2)
        player:claimAndKillMob(GetMobByID(extra.mob))
        assert(minutes(player) <= 70, 'the same extension was paid twice')

        -- Only the area's Mega Boss wins it.
        for _, name in ipairs({ 'Voidstreaker_Butchnotch', 'Wyrmgnasher_Bjakdek', 'Reapertongue_Gadgquok' }) do
            local nm = player:getZone():queryEntitiesByName(name)[1]
            if nm then
                nm:spawn()
                tick(2)
                player:claimAndKillMob(nm)
                assert(not player:hasKeyItem(xi.keyItem.HYDRA_CORPS_COMMAND_SCEPTER) and player:getCharVar('DynaSandoria_Win') == 0, name .. ' granted the victory')
            end
        end
        local boss = player:getZone():queryEntitiesByName('Overlords_Tombstone')[1]
        boss:spawn()
        tick(2)
        assert(defeat(player, { boss }), 'the mates never joined the last fight')
        assert(player:hasKeyItem(xi.keyItem.HYDRA_CORPS_COMMAND_SCEPTER) and player:getCharVar('DynaSandoria_Win') == 1, 'the Mega Boss did not count')

        -- The time runs out: the owner is sent outside and cannot come back today.
        player:getStatusEffect(xi.effect.DYNAMIS):setDuration(1000)
        tick(4, 2)
        player.events:finish(100, 0)
        arrive(player, city)
        assert(not player:hasStatusEffect(xi.effect.DYNAMIS) and not player:hasKeyItem(extra.ki), 'time or its granules came along')
        assert(#mates(player) == 0)
        player.entities:gotoAndTrigger('Trail_Markings', { eventId = 698, finishOption = 0 }) -- The victory scene plays once.
        player.entities:gotoAndTrigger('Trail_Markings')
        player.events:expectNotInEvent()
    end)

    it('locks the support jobs of the mates together with the owner', function()
        local player = spawn(xi.zone.DYNAMIS_VALKURM)
        recruit(player, 1, 75)
        HandheldSquadGainXp(player:getID(), 1, xi.job.MNK, 10000000)
        assert(HandheldSquadSetProfile(player:getID(), 1, xi.job.WAR, xi.job.MNK, 'auto'))
        callAll(player, 1)
        assert(mates(player)[1]:getSubJob() == xi.job.MNK and mates(player)[1]:getSubLvl() == 37)
        xi.handheldSquad.api.dismissSlot(player, 1)
        pass(2)
        player:addStatusEffect(xi.effect.SJ_RESTRICTION, { origin = player })
        callAll(player, 1)
        assert(mates(player)[1]:getSubLvl() == 0, 'the mate kept a locked support job')
    end)
end)

describe('Handheld instances: Aht Urhgan missions', function()
    local log, missions = xi.mission.log_id.TOAU, xi.mission.id.toau

    local function scenes(player)
        for _ = 1, 4 do
            tick(1)
            if player:isInEvent() then player.events:finish(nil, 0) end
        end
    end

    local function board(player)
        player.entities:gotoAndTrigger('Cutter')
        player.events:update(221, 0)
        xi.test.world:tick(xi.tick.TIME)
        assert(player:getInstance() and player:getInstance():getID() == 6000, 'no instance was made')
        player.events:finish(221, 4)
        follow(player, xi.zone.THE_ASHU_TALIF)
        pass(8)
        scenes(player)
        pass(4)
        return player:getInstance()
    end

    local function alive(instance, name)
        local list = {}
        for _, mob in pairs(instance:getMobs()) do
            if mob:getName():find(name) and mob:isSpawned() and mob:isAlive() then list[#list + 1] = mob end
        end
        return list
    end

    it('finishes The Black Coffin with mates and moves the mission on once', function()
        local player = spawn(xi.zone.ARRAPAGO_REEF)
        recruit(player, 2, 75)
        player:setUnkillable(true)
        player:addMission(log, missions.THE_BLACK_COFFIN)
        player.entities:gotoAndTrigger('Cutter')
        player.events:expectNotInEvent()
        player:addKeyItem(xi.keyItem.EPHRAMADIAN_GOLD_COIN)
        player:setMissionStatus(log, 1) -- The scene at the pier, which has no fight.
        callAll(player, 2)
        local instance = board(player)
        assert(not player:hasKeyItem(xi.keyItem.EPHRAMADIAN_GOLD_COIN), 'the coin was not used')
        assertSquad(player, 2, 75)
        local crew = alive(instance, 'Crew')
        assert(#crew == 5)
        assert(defeat(player, crew), 'the mates never joined')
        assert(instance:getProgress() == 5 and instance:getLocalVar('wave2Spawned') == 1, 'progress ' .. instance:getProgress())
        pass(18)
        local captain = alive(instance, 'Captain')[1]
        assert(captain, 'the captain did not come')
        for _ = 1, 90 do
            if instance:completed() then break end
            if player:checkDistance(captain) > 2 then player.entities:moveTo(captain) end
            if not player:isEngaged() and not captain:getUntargetable() then player.actions:engage(captain) end
            if captain:getHPP() > 22 then captain:setHP(math.floor(captain:getMaxHP() * 0.22)) end
            pass(1)
        end
        assert(instance:completed(), string.format('the captain fights on at %d%%', captain:getHPP()))
        assert(player:getMissionStatus(log) == 2 and player:getCurrentMission(log) == missions.THE_BLACK_COFFIN)
        player.events:finish(102, 0)
        follow(player, xi.zone.ARRAPAGO_REEF)
        tick(2)
        player.events:finish(9, 0)
        follow(player, xi.zone.NASHMAU)
        tick(2)
        player.events:finish(281, 0)
        assert(player:hasCompletedMission(log, missions.THE_BLACK_COFFIN) and player:getCurrentMission(log) == missions.GHOSTS_OF_THE_PAST, 'the mission did not move on')
        player:gotoZone(xi.zone.ARRAPAGO_REEF)
        pass(8)
        assertSquad(player, 2, 75)
        player.entities:gotoAndTrigger('Cutter')
        player.events:expectNotInEvent()
    end)

    it('lets a failed mission be tried again', function()
        local player = spawn(xi.zone.ARRAPAGO_REEF)
        recruit(player, 1, 75)
        player:setUnkillable(true)
        player:addMission(log, missions.THE_BLACK_COFFIN)
        player:addKeyItem(xi.keyItem.EPHRAMADIAN_GOLD_COIN)
        player:setMissionStatus(log, 1)
        callAll(player, 1)
        board(player)
        assertSquad(player, 1, 75)
        tick(1, 30 * 60 + 5)
        tick(3, 1)
        player.events:finish(102, 0)
        follow(player, xi.zone.ARRAPAGO_REEF)
        pass(10)
        assert(player:getCurrentMission(log) == missions.THE_BLACK_COFFIN and player:getMissionStatus(log) == 1, 'a failure moved the mission')
        assertSquad(player, 1, 75)
        player:addKeyItem(xi.keyItem.EPHRAMADIAN_GOLD_COIN)
        local again = board(player)
        assert(#alive(again, 'Crew') == 5 and again:getProgress() == 0, 'the second try is not a fresh one')
        assertSquad(player, 1, 75)
        -- The owner walks out in the middle of it.
        player:gotoZone(xi.zone.ARRAPAGO_REEF)
        pass(10)
        assert(not player:getInstance(), 'the owner is still registered')
        assertSquad(player, 1, 75)
    end)
end)
