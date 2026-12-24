-- Signs in as every character of the finished test world and uses its entrance.
local function tick(times, seconds)
    for _ = 1, times or 1 do
        if seconds then xi.test.world:skipTime(seconds) end
        xi.test.world:tick()
    end
end

local function scenes(player, times)
    for _ = 1, times or 5 do
        tick(1)
        if player:isInEvent() then player.events:finish(nil, 0) end
    end
end

local function mates(player)
    local count = 0
    for _, member in pairs(player:getPartyWithTrusts()) do
        if member:getObjType() == xi.objType.TRUST then count = count + 1 end
    end
    return count
end

local function arrive(number, name, zone, x, z)
    local player = xi.test.world:spawnPlayer({ charid = number, zone = zone })
    scenes(player)
    local position = player:getPos()
    assert(player:getName() == name and player:getZoneID() == zone, name .. ' is in area ' .. player:getZoneID())
    assert(math.abs(position.x - x) < 1 and math.abs(position.z - z) < 1, name .. ' stands at ' .. position.x .. ', ' .. position.z)
    assert(player:getMainLvl() == 75 and player:getMaxHP() > 1000 and player:getHP() > 1000, name .. ' is not ready to fight')
    assert(player:getJobLevel(xi.job.NIN) == 75 and player:getGil() == 1000000 and player:getEquipID(xi.slot.MAIN) ~= 0)
    assert(player:getFreeSlotsCount() >= 40, name .. ' has ' .. player:getFreeSlotsCount() .. ' free slots')
    local roster = HandheldSquadRoster(player:getID())
    for slot = 1, 6 do assert(roster[slot] and roster[slot].jobs[roster[slot].main].level == 75, 'mate ' .. slot) end
    return player
end

local function call(player)
    local roster = HandheldSquadRoster(player:getID())
    for slot = 1, 2 do
        local ok, message = xi.handheldSquad.api.callMate(player, slot, roster[slot], true)
        assert(ok, message)
    end
    assert(mates(player) == 2)
end

local function enter(player, door, event, instance, option, zone)
    player.entities:gotoAndTrigger(door)
    player.events:update(event, 0)
    xi.test.world:tick(xi.tick.TIME)
    assert(player:getInstance() and player:getInstance():getID() == instance, 'no instance was made')
    player.events:finish(event, option)
    if player:isInEvent() then player.events:finish(nil, 1) end
    assert(player:isPendingZone(), 'the entrance stayed closed')
    player:gotoZone(zone)
    tick(8, 1)
    scenes(player)
    tick(6, 1)
    assert(player:getZoneID() == zone and mates(player) == 2, 'the squad did not follow')
end

describe('The finished test world', function()
    it('lets Leujaoam start the Assault', function()
        local player = arrive(1, 'Leujaoam', xi.zone.CAEDARVA_MIRE, 495.45, -478.43)
        call(player)
        enter(player, '_272', 140, 6900, 4, xi.zone.LEUJAOAM_SANCTUM)
    end)

    it('lets Nyzul start the investigation', function()
        local player = arrive(2, 'Nyzul', xi.zone.ALZADAAL_UNDERSEA_RUINS, 180, 20)
        call(player)
        enter(player, '_20m', 405, 7704, utils.EVENT_CANCELLED_OPTION, xi.zone.NYZUL_ISLE)
    end)

    it('lets Remnant start the Salvage run', function()
        local player = arrive(3, 'Remnant', xi.zone.ALZADAAL_UNDERSEA_RUINS, -580, -433)
        call(player)
        enter(player, '_20v', 407, 7300, 4, xi.zone.ZHAYOLM_REMNANTS)
        assert(not player:hasKeyItem(xi.keyItem.REMNANTS_PERMIT))
    end)

    it('lets Dynamis use the hourglass', function()
        local player = arrive(4, 'Dynamis', xi.zone.WEST_RONFAURE, -126, 273)
        call(player)
        player:gotoZone(xi.zone.SOUTHERN_SAN_DORIA)
        scenes(player)
        player.entities:gotoAndTrigger('Trail_Markings')
        player.events:finish(961, 0)
        if player:isInEvent() then player.events:finish(692, 0) end
        assert(player:isPendingZone(), 'the entrance stayed closed')
        player:gotoZone(xi.zone.DYNAMIS_SAN_DORIA)
        tick(10, 1)
        scenes(player)
        assert(player:hasStatusEffect(xi.effect.DYNAMIS) and mates(player) == 2)
    end)

    it('lets Coffin board the cutter', function()
        local player = arrive(5, 'Coffin', xi.zone.ARRAPAGO_REEF, -456, -405)
        call(player)
        enter(player, 'Cutter', 221, 6000, 4, xi.zone.THE_ASHU_TALIF)
    end)

    it('lets Pankration forge the captured monster', function()
        local player = arrive(6, 'Pankration', xi.zone.THE_COLOSSEUM, -600, 40)
        assert(player:hasItem(xi.item.OFFICIAL_SOUL_REFLECTOR) and player:getCurrency('jetton') == 2000)
        player.entities:moveTo('Abhrem')
        player.actions:tradeNpc('Abhrem', { xi.item.SOUL_PLATE, xi.item.ICE_CRYSTAL })
        tick(2)
        assert(player:hasItem(xi.item.SOUL_REFLECTOR) and player:getItemCount(xi.item.ICE_CRYSTAL) == 11, 'no reflector')
    end)
end)
