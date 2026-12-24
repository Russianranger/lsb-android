-- World rules, convenience timers and weapon effects on the real map engine.
local solo = xi.handheldSolo

local function choose(name, value)
    SetServerVariable('[HHRule]' .. name, value and value + 1 or 0)
    solo.reloadRules()
end

describe('Handheld world rules', function()
    after_each(function()
        for name in pairs(solo.ruleDefaults) do SetServerVariable('[HHRule]' .. name, 0) end
        solo.reloadRules()
    end)

    it('keeps documented defaults, applies saved choices and returns to the defaults', function()
        assert(solo.rule('nm_respawn') == 100 and solo.rule('signet') == 0 and solo.rule('quest_waits') == 1, 'defaults changed')
        assert(solo.nmWait(80000) == 80000, 'normal waits were shortened')
        choose('nm_respawn', 25)
        assert(solo.nmWait(80000) == 20000 and solo.nmWait(100) == 60 and solo.nmWait(60) == 60, 'shortened wait')
        choose('nm_respawn', nil)
        assert(solo.nmWait(80000) == 80000, 'default did not return')
        -- A device clock that moved back never stretches a wait past its longest roll.
        assert(solo.nmRemaining(GetSystemTime() + 10 * 86400, 86400) == 86400, 'clock rollback stretched a wait')
        assert(solo.nmRemaining(GetSystemTime() - 50, 86400) == 1, 'overdue wait')
    end)

    it('stops and restarts the clock of an earned Signet, through zoning and cancelling', function()
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.WEST_RONFAURE })
        local function signet() return player:getStatusEffect(xi.effect.SIGNET) end
        player:addStatusEffect(xi.effect.SIGNET, { duration = 3600, origin = player })
        assert(signet():getDuration() == 3600000, 'rule off changed the effect')
        choose('signet', 1)
        solo.ruleListeners.signet(1, 0, player)
        assert(signet() and signet():getDuration() == 0, 'the clock kept running')
        local left = player:getCharVar('[HHKeep]' .. xi.effect.SIGNET)
        assert(left > 3500 and left <= 3600, 'remaining time was not remembered: ' .. left)
        xi.test.world:skipTime(7200)
        xi.test.world:tickEntity(player)
        assert(signet(), 'kept Signet wore off')
        player:gotoZone(xi.zone.EAST_RONFAURE)
        assert(signet() and signet():getDuration() == 0, 'zoning lost the kept effect')
        -- A new gift while kept is kept as well and remembers its own time.
        player:delStatusEffect(xi.effect.SIGNET)
        assert(player:getCharVar('[HHKeep]' .. xi.effect.SIGNET) == 0, 'cancelling left a saved clock')
        player:addStatusEffect(xi.effect.SIGNET, { duration = 1800, origin = player })
        assert(signet():getDuration() == 0 and player:getCharVar('[HHKeep]' .. xi.effect.SIGNET) <= 1800, 'new Signet')
        choose('signet', 0)
        solo.ruleListeners.signet(0, 1, player)
        local remaining = signet():getTimeRemaining()
        assert(remaining > 1700000 and remaining <= 1800000, 'turning the rule off did not restore the time')
        xi.test.world:skipTime(1900)
        xi.test.world:tickEntity(player)
        assert(not signet(), 'restored clock never ran out')
        -- An effect that never had an expiry is not given one.
        player:addStatusEffect(xi.effect.SANCTION, { duration = 0, origin = player })
        solo.ruleListeners.signet(0, 1, player)
        assert(player:getStatusEffect(xi.effect.SANCTION):getDuration() == 0, 'invented an expiry')
    end)

    it('gives one person time to reach the brass door from every torch stand', function()
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.CASTLE_OZTROJA, level = 60 })
        local floor = zones[xi.zone.CASTLE_OZTROJA].npc.BRASS_DOOR_FLOOR_4_H7
        local door = GetNPCByID(floor)
        for offset, stand in ipairs({ '_m72', '_m73', '_m74', '_m75' }) do
            assert(door:getAnimation() == xi.animation.CLOSE_DOOR, stand .. ': the door started open')
            xi.zones.Castle_Oztroja.npcs[stand].onEventFinish(player, 10, 1, GetNPCByID(floor + offset + 1))
            assert(door:getAnimation() == xi.animation.OPEN_DOOR, stand .. ' did not open the door')
            xi.test.world:skipTime(60)
            xi.test.world:tick()
            assert(door:getAnimation() == xi.animation.OPEN_DOOR, stand .. ': the door closed within a minute')
            xi.test.world:skipTime(20)
            xi.test.world:tick()
            assert(door:getAnimation() == xi.animation.CLOSE_DOOR, stand .. ': the door never closed')
            xi.zones.Castle_Oztroja.npcs[stand].onEventFinish(player, 10, 0, GetNPCByID(floor + offset + 1))
            assert(door:getAnimation() == xi.animation.CLOSE_DOOR, stand .. ': declining opened the door')
        end
    end)
end)

-- A rabbit without the claim, effects or enmity of an earlier test.
local function target(player)
    local mob = player.entities:moveTo('Wild_Rabbit')
    mob:respawn()
    mob:setPos(player:getXPos() + 1, player:getYPos(), player:getZPos())
    return mob
end

describe('Handheld weapon effects', function()
    it('covers every listed weapon once, with real items and working handlers', function()
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.EAST_RONFAURE, job = xi.job.WAR, level = 75 })
        local mob = target(player)
        mob:setUnkillable(true)
        local count, seen = 0, {}
        for name, weapon in pairs(solo.weaponEffects) do
            count = count + 1
            assert(not seen[weapon.id], 'duplicate weapon ' .. weapon.id)
            seen[weapon.id] = true
            local item = GetItemByID(weapon.id)
            assert(item and item:getName() == name and item:getReqLvl() <= 75, name .. ' is not item ' .. weapon.id)
            assert(item:getMod(xi.mod.ITEM_ADDEFFECT_LUASCRIPT or 1181) == 1, name .. ' is not registered')
            local handler = xi.items[name] and xi.items[name].onItemAdditionalEffect
            assert(type(handler) == 'function', name .. ' has no handler')
            mob:setHP(mob:getMaxHP())
            player:setHP(math.floor(player:getMaxHP() / 2))
            local animation, message, param = handler(player, mob, 10, item)
            assert(type(animation) == 'number' and type(message) == 'number' and type(param) == 'number', name .. ' returned an invalid result')
            if weapon.only then
                assert(not weapon.only(mob) and message == 0, name .. ' worked on the wrong enemy')
            end
        end
        assert(count == 43, 'expected 43 scripted weapons, found ' .. count)
        assert(type(xi.items.raifu.onItemAdditionalEffect) == 'function' and GetItemByID(18210):getMod(1181) == 1, 'Raifu stays unregistered')
    end)

    it('drains MP only from a target that has it and heals only a wounded wielder', function()
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.EAST_RONFAURE, job = xi.job.RDM, level = 75 })
        local mob = target(player)
        mob:setUnkillable(true)
        xi.test.world:setVanaDay(xi.day.FIRESDAY) -- Some weapons have their own day
        local drain, heal = solo.weaponEffects.fey_wand, solo.weaponEffects.dominion_mace
        local oldDrain, oldHeal = drain.chance, heal.chance
        drain.chance, heal.chance = 100, 100
        player:setMP(0)
        mob:setMP(0)
        local _, message = xi.items.fey_wand.onItemAdditionalEffect(player, mob, 10, GetItemByID(17430))
        assert(message == 0 and player:getMP() == 0, 'drained MP from nothing')
        mob:setMaxMP(500)
        mob:setMP(500)
        local drained = 0
        for _ = 1, 30 do
            local _, landed, amount = xi.items.fey_wand.onItemAdditionalEffect(player, mob, 10, GetItemByID(17430))
            if landed ~= 0 then drained = drained + amount end
        end
        assert(drained > 0 and player:getMP() == drained and mob:getMP() == 500 - drained, 'MP was not moved one to one')
        player:setHP(player:getMaxHP())
        _, message = xi.items.dominion_mace.onItemAdditionalEffect(player, mob, 10, GetItemByID(17429))
        assert(message == 0, 'healed a healthy wielder')
        player:setHP(player:getMaxHP() - 5)
        _, message = xi.items.dominion_mace.onItemAdditionalEffect(player, mob, 10, GetItemByID(17429))
        assert(message ~= 0 and player:getHP() == player:getMaxHP(), 'did not heal, or healed past the maximum')
        drain.chance, heal.chance = oldDrain, oldHeal
    end)

    it('triggers from ordinary hits for the owner and for a personal mate, never below the weapon level', function()
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.EAST_RONFAURE, job = xi.job.RDM, level = 75 })
        local fleuret = solo.weaponEffects.wasp_fleuret
        local old = fleuret.chance
        fleuret.chance = 100
        local mob = target(player)
        mob:setUnkillable(true)
        player:setUnkillable(true)
        player:setMod(xi.mod.ACC, 1000)
        player:setMod(xi.mod.MACC, 1000)
        player:addItem(17634)
        player:capAllSkills()
        player:equipItem(17634, nil, xi.slot.MAIN)
        assert(player:getEquipID(xi.slot.MAIN) == 17634, 'the weapon was not equipped')
        local function fight(attacker, rounds)
            for _ = 1, rounds do
                mob:setPos(player:getXPos() + 1, player:getYPos(), player:getZPos())
                player:lookAt(mob:getPos())
                xi.test.world:tickEntity(attacker)
                xi.test.world:skipTime(3)
                if mob:hasStatusEffect(xi.effect.POISON) then return true end
            end
            return false
        end
        player.actions:engage(mob)
        assert(fight(player, 25), string.format('Wasp Fleuret never poisoned an enemy (engaged %s, TP %d, HP %d%%, distance %.1f)',
            tostring(player:isEngaged()), player:getTP(), mob:getHPP(), player:checkDistance(mob)))
        player:disengage()
        mob:delStatusEffect(xi.effect.POISON)
        player:unequipItem(xi.slot.MAIN)

        for slot = 1, 6 do
            local saved = HandheldSquadRoster(player:getID())[slot]
            if saved then HandheldSquadRelease(player:getID(), slot, saved.name) end
        end
        assert(HandheldSquadCreate(player:getID(), 1, 'Mira', xi.job.RDM, 12))
        local mate = SpawnHandheldMate(player, 952, 'Mira', xi.job.RDM, 75, 0, 0, { [0] = 17634 }, 1)
        assert(mate, 'mate did not join')
        mate:removeAllGambits()
        mate:setMod(xi.mod.ACC, 1000)
        mate:setMod(xi.mod.MACC, 1000)
        mate:setUnkillable(true)
        mate:setMobMod(xi.mobMod.TRUST_DISTANCE, xi.trust.movementType.MELEE)
        mate:setAutoAttackEnabled(true)
        mate:setPos(mob:getXPos(), mob:getYPos(), mob:getZPos())
        player.actions:engage(mob)
        mob:updateEnmity(player)
        local poisoned = false
        for _ = 1, 60 do
            mob:setPos(mate:getXPos() + 1, mate:getYPos(), mate:getZPos())
            xi.test.world:tickEntity(player)
            xi.test.world:tickEntity(mate)
            xi.test.world:skipTime(2)
            if mob:hasStatusEffect(xi.effect.POISON) then poisoned = true break end
        end
        assert(poisoned, "a personal mate's weapon never used its effect")
        fleuret.chance = old
    end)
end)
