-- Prepares the characters of the disposable test world for solo_test_world.py. Each one
-- stands where its content starts, with everything that its entrance asks for.
local folder = os.getenv('HH_WORLD')

local function tick(times, seconds)
    for _ = 1, times or 1 do
        if seconds then xi.test.world:skipTime(seconds) end
        xi.test.world:tick()
    end
end

local function scenes(player)
    for _ = 1, 4 do
        tick(1)
        if player:isInEvent() then player.events:finish(nil, 0) end
    end
end

local squad =
{
    { 'Mira', xi.job.WHM }, { 'Tarn', xi.job.PLD }, { 'Osk', xi.job.WAR },
    { 'Lune', xi.job.BLM }, { 'Brio', xi.job.BRD }, { 'Ines', xi.job.RDM },
}

local gear =
{
    xi.item.PERDU_VOULGE, xi.item.WALKURE_MASK, xi.item.WARRIORS_LORICA, xi.item.BYAKKOS_HAIDATE,
    xi.item.PEACOCK_CHARM, xi.item.FORAGERS_MANTLE, xi.item.SWIFT_BELT, xi.item.RAJAS_RING, xi.item.TOREADORS_RING,
    xi.item.BRUTAL_EARRING, xi.item.ETHEREAL_EARRING,
}

local function spawn(zone)
    local player = xi.test.world:spawnPlayer({ zone = zone, job = xi.job.WAR, level = 75 })
    for _, mission in ipairs({ { xi.mission.log_id.ROV, xi.mission.id.rov.RHAPSODIES_OF_VANADIEL }, { xi.mission.log_id.ASA, xi.mission.id.asa.A_SHANTOTTO_ASCENSION } }) do
        player:addMission(mission[1], mission[2])
    end
    for slot, mate in ipairs(squad) do
        assert(HandheldSquadCreate(player:getID(), slot, mate[1], mate[2], 12), 'a mate was not saved')
        HandheldSquadGainXp(player:getID(), slot, mate[2], 10000000)
    end
    player:changeContainerSize(xi.inv.INVENTORY, 50)
    for _, item in ipairs(gear) do
        assert(player:addItem(item), 'item ' .. item)
        local second = item == xi.item.TOREADORS_RING and xi.slot.RING2 or item == xi.item.ETHEREAL_EARRING and xi.slot.EAR2 or nil
        if second then player:equipItem(item, xi.inv.INVENTORY, second) else player:equipItem(item) end
    end
    player:addItem(xi.item.HI_POTION, 12)
    player:addItem(xi.item.REMEDY, 12)
    player:capAllSkills()
    scenes(player)
    return player
end

-- The tool copies this character's saved rows while the engine waits here. The place is
-- where the server itself puts someone who comes out of that entrance.
local function keep(player, name, x, y, z, rotation)
    -- An area change saves everything that is otherwise saved at logout.
    player:gotoZone(player:getZoneID())
    scenes(player)
    tick(3)
    local note = assert(io.open(folder .. '/pending', 'w'))
    note:write(string.format('%s\t%d\t%d\t%.3f\t%.3f\t%.3f\t%d\n', name, player:getID(), player:getZoneID(), x, y, z, rotation))
    note:close()
    assert(os.rename(folder .. '/pending', folder .. '/ready'))
    for _ = 1, 600 do
        local done = io.open(folder .. '/copied')
        if done then
            done:close()
            os.remove(folder .. '/copied')
            return
        end
        os.execute('sleep 0.1')
    end
    error('nobody copied ' .. name)
end

describe('Test world', function()
    local log, toau = xi.mission.log_id.TOAU, xi.mission.id.toau

    local function mercenary(zone)
        local player = spawn(zone)
        player:addMission(log, toau.PRESIDENT_SALAHEEM)
        player:addKeyItem(xi.keyItem.PSC_WILDCAT_BADGE)
        return player
    end

    local function enlist(player, recruiter, event, mission)
        player.entities:gotoAndTrigger('Rytaal', { eventId = 268, finishOption = 1 })
        player.entities:gotoAndTrigger(recruiter, { eventId = event, finishOption = 1 + bit.lshift(mission, 4) })
        assert(player:getCurrentAssault() == mission, 'no orders')
    end

    it('prepares an Assault', function()
        local player = mercenary(xi.zone.AHT_URHGAN_WHITEGATE)
        enlist(player, 'Yahsra', 273, xi.assault.mission.LEUJAOAM_CLEANSING)
        player:gotoZone(xi.zone.CAEDARVA_MIRE)
        tick(2)
        player.entities:gotoAndTrigger('Nareema', { eventId = 149, finishOption = 1 })
        assert(player:hasKeyItem(xi.keyItem.ASSAULT_ARMBAND), 'no armband')
        keep(player, 'Leujaoam', 495.450, -28.250, -478.430, 32)
    end)

    it('prepares a Nyzul Isle investigation', function()
        local player = mercenary(xi.zone.AHT_URHGAN_WHITEGATE)
        enlist(player, 'Sorrowful_Sage', 278, xi.assault.mission.NYZUL_ISLE_INVESTIGATION)
        player:gotoZone(xi.zone.ALZADAAL_UNDERSEA_RUINS)
        tick(2)
        keep(player, 'Nyzul', 180, -0.050, 20, 128)
    end)

    it('prepares a Salvage run', function()
        local player = mercenary(xi.zone.ALZADAAL_UNDERSEA_RUINS)
        player:addKeyItem(xi.keyItem.REMNANTS_PERMIT)
        keep(player, 'Remnant', -580, 0, -433, 64)
    end)

    it('prepares Dynamis', function()
        local player = spawn(xi.zone.SOUTHERN_SAN_DORIA)
        player:addKeyItem(xi.keyItem.PRISMATIC_HOURGLASS)
        player:addKeyItem(xi.keyItem.VIAL_OF_SHROUDED_SAND)
        player:gotoZone(xi.zone.WEST_RONFAURE)
        scenes(player)
        keep(player, 'Dynamis', -126, -62, 273, 99)
    end)

    it('prepares The Black Coffin', function()
        local player = spawn(xi.zone.ARRAPAGO_REEF)
        player:addMission(log, toau.THE_BLACK_COFFIN)
        player:addKeyItem(xi.keyItem.EPHRAMADIAN_GOLD_COIN)
        player:setMissionStatus(log, 1)
        keep(player, 'Coffin', -456, -3, -405, 64)
    end)

    it('prepares Pankration', function()
        local player = spawn(xi.zone.THE_SANCTUARY_OF_ZITAH)
        player:setUnkillable(true)
        player:addItem(xi.item.SOULTRAPPER_2000)
        player:addItem(xi.item.BLANK_SOUL_PLATE, 24)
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
        assert(player:hasItem(xi.item.SOUL_PLATE), 'no soul plate')
        player:addItem(xi.item.ICE_CRYSTAL, 12)
        player:addItem({ id = xi.item.OFFICIAL_SOUL_REFLECTOR, silent = true,
            exdata = { nameFirst = 24, nameLast = 9, poolId = 667, exp = 0, discipline = 40, temperament = 9, aggressiveness = 9, level = 10, feralSkills = xi.handheldPit.copySkills() } })
        player:addCurrency('jetton', 2000)
        player:gotoZone(xi.zone.THE_COLOSSEUM)
        tick(2)
        keep(player, 'Pankration', -600, 0, 40, 254)
    end)
end)
