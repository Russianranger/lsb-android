-- Personal mates in battles that refuse ordinary Trusts.
describe('Handheld battle mates', function()
    local names = { 'Mira', 'Tarn', 'Osk', 'Lune', 'Brio' }
    local inside = {}

    local function spawn(zone, level, job)
        local player = xi.test.world:spawnPlayer({ zone = zone, job = job or xi.job.WAR, level = level or 75 })
        inside[#inside + 1] = player
        return player
    end

    local function recruit(player, count, trained)
        for slot = 1, count do
            assert(HandheldSquadCreate(player:getID(), slot, names[slot], xi.job.WAR, 12), 'mate was not saved')
            if trained then HandheldSquadGainXp(player:getID(), slot, xi.job.WAR, trained) end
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
        return xi.handheldSquad.api.callMate(player, slot, HandheldSquadRoster(player:getID())[slot], true)
    end

    local function pass(seconds)
        for _ = 1, seconds do
            xi.test.world:skipTime(1)
            xi.test.world:tick()
        end
    end

    local function rule(name, value)
        SetServerVariable('[HHRule]' .. name, value + 1)
        xi.handheldSolo.reloadRules()
    end

    -- The handler destroys an empty battle after its grace period and frees the arena.
    local function settle()
        for _ = 1, 4 do
            xi.test.world:skipTime(11)
            xi.test.world:tick()
        end
    end

    after_each(function()
        rule('battlefield_mates', 1)
        for _, player in ipairs(inside) do
            if player:getBattlefield() then player:leaveBattlefield(xi.battlefield.leaveCode.EXIT) end
        end
        inside = {}
        settle()
    end)

    -- Registers the battle itself. Its admission rules have their own tests.
    local function open(player, content, area)
        local result = player:registerBattlefield(content.battlefieldId, area or content.area or 1, player:getID(), content)
        if result ~= xi.battlefield.returnCode.CUTSCENE then return false, result end
        player:enterBattlefield()
        return player:getBattlefield() ~= nil
    end

    it('opens every party battle to a personal mate and no battle to an ordinary Trust', function()
        local checked, alone, skipped = 0, 0, {}
        for id, content in pairs(xi.battlefield.contents) do
            if not content.allowTrusts then
                local player = spawn(content.zoneId)
                player:addMission(xi.mission.log_id.COP, xi.mission.id.cop.DAWN)
                recruit(player, 1, 10000000)
                local ok, why = open(player, content)
                if ok then
                    assert(xi.trust.canCast(player, GetSpell(xi.magic.spell.KUPIPI)) ~= 0, id .. ' admits ordinary Trusts')
                    local called, message = call(player, 1)
                    if content.maxPlayers >= 3 then
                        assert(called, string.format('battle %d (%d players): %s', id, content.maxPlayers, message))
                        local mate = mates(player)[1]
                        assert(mate:getBattlefield() and mate:getBattlefield():getID() == content.battlefieldId, id .. ': the mate is not in the battle')
                        assert(mate:getMainLvl() == player:getMainLvl() and (content.levelCap == 0 or mate:getMainLvl() <= content.levelCap), id .. ': level')
                        checked = checked + 1
                    else
                        assert(not called and #mates(player) == 0, id .. ' is for one player')
                        alone = alone + 1
                    end
                    player:leaveBattlefield(xi.battlefield.leaveCode.EXIT)
                    assert(#mates(player) == 0 or not mates(player)[1]:getBattlefield(), id .. ': the mate stayed inside')
                else
                    skipped[#skipped + 1] = id .. ':' .. tostring(why)
                end
                settle()
            end
        end
        print(string.format('[encounters] %d party battles, %d single battles, not opened: %s', checked, alone, table.concat(skipped, ' ')))
        assert(checked > 90 and alone > 10, 'too few battles were opened')
    end)

    local function enterByOrb(player)
        player:addItem(xi.item.CLOUDY_ORB)
        player.bcnm:enter('BC_Entrance', xi.battlefield.id.SHOOTING_FISH, { xi.item.CLOUDY_ORB })
        local battlefield = assert(player:getBattlefield(), 'did not enter')
        assert(battlefield:getID() == xi.battlefield.id.SHOOTING_FISH)
        return battlefield
    end

    local function callAll(player, count)
        for slot = 1, count do
            local ok, message = call(player, slot)
            assert(ok, message)
        end
        assert(#mates(player) == count)
    end

    it('brings the remembered squad into a capped battle, lets it win and pays the owner once', function()
        local player = spawn(xi.zone.HORLAIS_PEAK)
        recruit(player, 5, 10000000)
        callAll(player, 5)
        for _, mate in ipairs(mates(player)) do assert(mate:getMainLvl() == 75) end
        local battlefield = enterByOrb(player)
        assert(#mates(player) == 0, 'Trusts do not cross the entrance')
        pass(6)
        local list = mates(player)
        assert(#list == 2, 'a battle for three admits two mates, not ' .. #list)
        for _, mate in ipairs(list) do
            assert(mate:getMainLvl() == 20 and player:getMainLvl() == 20, 'level cap ' .. mate:getMainLvl())
            assert(mate:getBattlefield() == battlefield)
        end
        assert(xi.handheldSquad.api.recallOrder(player) == '12345', 'the others keep their place')
        -- The squad fights by itself. The owner only starts the battle.
        local orb = player:findItem(xi.item.CLOUDY_ORB)
        assert(orb, 'the orb stays until a win')
        local enemies = battlefield:getMobs(true, true)
        assert(#enemies > 0)
        player:setUnkillable(true)
        for _, mate in ipairs(list) do mate:setUnkillable(true) end -- A fallen mate would wait for a Raise.
        local joined = false
        for round = 1, 300 do
            -- After a victory the game turns the owner to the next attacker by itself. Follow it there.
            local target = player:isEngaged() and player:getTarget()
            if not target or not target:isAlive() then
                target = nil
                for _, mob in ipairs(enemies) do if mob:isAlive() then target = mob break end end
                if not target then break end
            end
            if player:checkDistance(target) > 2 then player.entities:moveTo(target) end
            if not player:isEngaged() then player.actions:engage(target) end
            player:lookAt(target:getPos())
            for _, mate in ipairs(mates(player)) do joined = joined or mate:isEngaged() end
            -- Equipment belongs to other tests, so every enemy is tired here, but not before a mate has drawn.
            target:setHP((joined or round > 100) and math.min(target:getHP(), 20) or target:getMaxHP())
            -- Mates draw within a second of the owner's swing, so time must not jump here.
            for _ = 1, 3 do xi.test.world:tick() end
        end
        for _, mob in ipairs(enemies) do assert(not mob:isAlive(), string.format('%s has %d HP, %d mates', mob:getName(), mob:getHP(), #mates(player))) end
        assert(joined, 'the mates never joined the fight')
        pass(3)
        local gil = player:getGil()
        player.entities:gotoAndTrigger(battlefield:getArmouryCrate())
        pass(3)
        assert(battlefield:getStatus() == xi.battlefield.status.WON, 'the squad did not win')
        local paid = player:getGil() - gil
        assert(paid > 0, 'no gil')
        player.entities:gotoAndTrigger(battlefield:getArmouryCrate())
        pass(3)
        assert(player:getGil() == gil + paid, 'the crate paid twice')
        -- The victory scene closes the battle. The whole squad returns at full level.
        for _ = 1, 40 do
            if not player:getBattlefield() then break end
            pass(1)
        end
        player.events:expect({ eventId = 32001 })
        assert(not player:getBattlefield())
        pass(25)
        list = mates(player)
        assert(#list == 5, string.format('only %d mates returned, order %s', #list, xi.handheldSquad.api.recallOrder(player)))
        for _, mate in ipairs(list) do assert(mate:getMainLvl() == 75 and not mate:getBattlefield(), 'level ' .. mate:getMainLvl()) end
    end)

    it('takes the squad out when the owner falls and never pays a lost battle', function()
        local player = spawn(xi.zone.HORLAIS_PEAK)
        recruit(player, 2, 10000000)
        callAll(player, 2)
        local battlefield = enterByOrb(player)
        pass(6)
        assert(#mates(player) == 2)
        local gil = player:getGil()
        player:setHP(0)
        pass(2)
        for _ = 1, 260 do
            if not player:getBattlefield() then break end
            pass(1)
        end
        assert(not player:getBattlefield(), 'the fallen owner is still registered')
        for _, mate in ipairs(mates(player)) do assert(not mate:getBattlefield(), 'a mate fights on without the owner') end
        assert(player:getGil() == gil and player:hasItem(xi.item.CLOUDY_ORB), 'a loss paid or took something')
    end)

    it('keeps single battles and the stock rules when the world rule is off', function()
        local player = spawn(xi.zone.HORLAIS_PEAK)
        recruit(player, 2, 10000000)
        callAll(player, 2)
        rule('battlefield_mates', 0)
        enterByOrb(player)
        pass(8)
        assert(#mates(player) == 0, 'mates entered although the rule is off')
        local ok, message = call(player, 1)
        assert(not ok and message:find('Trust'), message)
        rule('battlefield_mates', 1)
        ok, message = call(player, 1)
        assert(ok, message)
        player:leaveBattlefield(xi.battlefield.leaveCode.EXIT)
        settle()
        local single = spawn(xi.zone.HORLAIS_PEAK)
        recruit(single, 1, 10000000)
        assert(open(single, xi.battlefield.contents[xi.battlefield.id.SHATTERING_STARS_WAR]))
        ok, message = call(single, 1)
        assert(not ok and message:find('only you'), message)
    end)

    it('pays a Monarch Linn crate to the owner alone', function()
        local player = spawn(xi.zone.MONARCH_LINN)
        player:addMission(xi.mission.log_id.COP, xi.mission.id.cop.DAWN)
        player:addKeyItem(xi.keyItem.MONARCH_BEARD)
        recruit(player, 2)
        local before = HandheldSquadRoster(player:getID())
        callAll(player, 2)
        player.bcnm:enter('SD_Entrance', xi.battlefield.id.FIRE_IN_THE_SKY)
        local battlefield = assert(player:getBattlefield())
        assert(not player:hasKeyItem(xi.keyItem.MONARCH_BEARD), 'the beard was not taken')
        pass(6)
        assert(#mates(player) == 2, 'ENM admits ' .. #mates(player))
        local gained, awards = 0, 0
        player:addListener('EXPERIENCE_POINTS', 'TEST_XP', function(_, _, gain) gained, awards = gained + gain, awards + 1 end)
        player.bcnm:killMobs()
        pass(2)
        assert(gained == 0, 'the victory itself pays no experience')
        for _ = 1, 2 do
            player.entities:gotoAndTrigger(battlefield:getArmouryCrate())
            pass(3)
        end
        assert(gained > 0 and awards == 1, string.format('the crate paid %d experience in %d awards', gained, awards))
        local after = HandheldSquadRoster(player:getID())
        for slot = 1, 2 do assert(after[slot].jobs[xi.job.WAR].xp == before[slot].jobs[xi.job.WAR].xp, 'a mate was paid for the crate') end
    end)
end)
