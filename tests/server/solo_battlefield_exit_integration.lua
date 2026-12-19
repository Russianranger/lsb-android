-- A pet, an ordinary Trust and a personal mate must forget the battlefield together
-- with their owner, before the battlefield object is destroyed.
describe('Handheld battlefield exits', function()
    local entry = 'SD_Entrance'
    local inside = {}

    local function enter(arena, job)
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.MONARCH_LINN, job = job or xi.job.SMN, level = 60 })
        player:addMission(xi.mission.log_id.COP, xi.mission.id.cop.ANCIENT_VOWS)
        player:setCharVar('Mission[6][248]Status', 2)
        local content = xi.battlefield.contents[xi.battlefield.id.ANCIENT_VOWS]
        local updates = {}
        for i = 1, arena or 1 do updates[i] = bit.lshift(content.index, 4) + i end
        player.entities:gotoAndTrigger(entry, { eventId = 32000, updates = updates })
        assert(player:getBattlefield(), 'did not enter the battlefield')
        inside[#inside + 1] = player
        return player
    end

    -- One pet, one ordinary Trust and one personal mate, all inside.
    local function companions(player)
        player:spawnPet(xi.petId.CARBUNCLE)
        local list = { pet = player:getPet() }
        player:spawnTrust(xi.magic.spell.KUPIPI)
        for slot = 1, 6 do
            local mate = HandheldSquadRoster(player:getID())[slot]
            if mate then HandheldSquadRelease(player:getID(), slot, mate.name) end
        end
        assert(HandheldSquadCreate(player:getID(), 1, 'Mira', xi.job.WAR, 10), 'mate was not saved')
        list.mate = SpawnHandheldMate(player, 897, 'Mira', xi.job.WAR, 10, 0, 0, {}, 1)
        for _, member in pairs(player:getPartyWithTrusts()) do
            if member:getObjType() == xi.objType.TRUST and member:getLocalVar('HANDHELD_MATE') == 0 then list.trust = member end
        end
        xi.test.world:tick()
        for name, companion in pairs(list) do
            assert(companion and companion:getBattlefield(), name .. ' did not join the battlefield')
        end
        assert(list.pet and list.trust and list.mate, 'a companion is missing')
        local ids = {}
        for name, companion in pairs(list) do ids[name] = companion:getID() end
        return ids, list
    end

    local function released(companion, name, how)
        assert(not companion:getBattlefield(), string.format('%s: %s keeps the battlefield', how, name))
        -- The owner may hold clearance until the battlefield closes. A companion never does.
        assert(not companion:hasStatusEffect(xi.effect.BATTLEFIELD), string.format('%s: %s keeps its clearance', how, name))
    end

    -- In the same moment as the exit. The area has not freed anything yet.
    local function assertReleased(player, list, how)
        assert(not player:getBattlefield(), how .. ': the player is still inside')
        for name, companion in pairs(list) do released(companion, name, how) end
    end

    -- Any later. The area frees the companions it removes, so an old handle must not be
    -- used again. Look up whoever is still there.
    local function assertForgotten(player, ids, how)
        assert(not player:getBattlefield(), how .. ': the player is still inside')
        for name, id in pairs(ids) do
            local companion = GetEntityByID(id, nil, true)
            if companion then released(companion, name, how) end
        end
        for _, member in pairs(player:getPartyWithTrusts()) do
            if member:getObjType() == xi.objType.TRUST then released(member, member:getName(), how) end
        end
    end

    -- The handler destroys an empty battlefield after its grace period.
    local function settle()
        for _ = 1, 4 do
            xi.test.world:skipTime(11)
            xi.test.world:tick()
        end
    end

    after_each(function()
        for _, player in ipairs(inside) do
            if player:getBattlefield() then player:leaveBattlefield(xi.battlefield.leaveCode.EXIT) end
        end
        inside = {}
        settle()
    end)

    it('releases every companion when the owner leaves or warps out', function()
        for _, code in ipairs({ 'EXIT', 'WARPDC' }) do
            local player = enter()
            local ids, list = companions(player)
            player:leaveBattlefield(xi.battlefield.leaveCode[code])
            assertReleased(player, list, code)
            settle()
            assertForgotten(player, ids, code .. ' after destruction')
            assert(not player:hasStatusEffect(xi.effect.BATTLEFIELD), code .. ': clearance outlived the battlefield')
        end
    end)

    it('releases every companion after a win, a loss and the time limit', function()
        for _, outcome in ipairs({ 'win', 'lose', 'time' }) do
            local player = enter()
            local ids = companions(player)
            local battlefield = player:getBattlefield()
            if outcome == 'win' then
                battlefield:setStatus(xi.battlefield.status.WON)
            elseif outcome == 'lose' then
                battlefield:setStatus(xi.battlefield.status.LOST)
            else
                xi.test.world:skipTime(battlefield:getTimeLimit() + 5)
            end
            for _ = 1, 6 do
                xi.test.world:tick()
                xi.test.world:skipTime(6)
                if player:getBattlefield() and not player:isInEvent() then player:leaveBattlefield(xi.battlefield.leaveCode.EXIT) end
                if not player:getBattlefield() then assertForgotten(player, ids, outcome) end
            end
            settle()
            assertForgotten(player, ids, outcome .. ' after destruction')
        end
    end)

    it('survives a KO, a pet death, a new entry and zoning out', function()
        local player = enter()
        local ids, list = companions(player)
        list.pet:setHP(0)
        xi.test.world:tick()
        player:setHP(0)
        xi.test.world:tick()
        player:leaveBattlefield(xi.battlefield.leaveCode.WARPDC)
        settle()
        assertForgotten(player, ids, 'KO')

        -- The same character enters a second battlefield with new companions.
        local again = enter()
        companions(again)
        -- Zoning destroys the companions together with their owner's old entity, so
        -- their handles must not be used again. The arena has to become free instead.
        again:gotoZone(xi.zone.PORT_JEUNO)
        settle()
        assert(not again:getBattlefield(), 'zoning kept the battlefield')
        local third = enter()
        assert(third:getBattlefield():getArea() == 1, 'the first arena was never released')
        third:leaveBattlefield(xi.battlefield.leaveCode.EXIT)
        settle()
    end)

    it('keeps two simultaneous battlefields apart', function()
        local first, second = enter(1), enter(2)
        local _, one = companions(first)
        local _, two = companions(second)
        assert(first:getBattlefield():getArea() ~= second:getBattlefield():getArea(), 'both players share an arena')
        first:leaveBattlefield(xi.battlefield.leaveCode.EXIT)
        assertReleased(first, one, 'first')
        for name, companion in pairs(two) do assert(companion:getBattlefield(), 'second battlefield lost its ' .. name) end
        settle()
        assert(second:getBattlefield() and two.pet:getBattlefield() and two.mate:getBattlefield(), 'cleanup reached the other battlefield')
        second:leaveBattlefield(xi.battlefield.leaveCode.EXIT)
        assertReleased(second, two, 'second')
        settle()
    end)
end)
