-- Schedules added in 0.9.0. The runner executes this file in two processes over
-- one database. The second one must find exactly what the first one earned.
local restart = os.getenv('HH_NM_RESTART_PROBE') == '1'
local solo = xi.handheldSolo

local function rule(name, value)
    SetServerVariable('[HHRule]' .. name, value and value + 1 or 0)
    solo.reloadRules()
end

local function waitForSpawn(nm)
    xi.test.world:skipTime(35)
    xi.test.world:tick(xi.tick.SPAWN)
    return nm:isSpawned()
end

-- The remaining native respawn time agrees with the saved date.
local function assertScheduled(nm, due, name)
    local left = due - GetSystemTime()
    assert(not nm:isSpawned(), name .. ' is already standing')
    assert(math.abs(nm:getRespawnTime() - left) < 120, string.format('%s: native wait %d, saved wait %d', name, nm:getRespawnTime(), left))
end

describe('Handheld NM schedules', function()
    after_each(function()
        rule('nm_respawn', nil)
        rule('land_kings', nil)
    end)

    it('keeps the stock first visit and then the defeat of NMs that start with the server', function()
        rule('nm_respawn', nil)
        for _, entry in ipairs({
            { zone = xi.zone.ROMAEVE, mob = 'Shikigami_Weapon', wait = 76500 },
            { zone = xi.zone.PHOMIUNA_AQUEDUCTS, mob = 'Tres_Duendes', wait = { 75600, 86400 } },
            { zone = xi.zone.ULEGUERAND_RANGE, mob = 'Mountain_Worm_NM', wait = 75600, percent = 25 },
        }) do
            local key, witness = '[HHNM]' .. entry.mob, '[HHTest]' .. entry.mob
            if not restart then SetServerVariable(key, 0) end
            local player = xi.test.world:spawnPlayer({ zone = entry.zone, level = 99 })
            local nm
            for _, mob in pairs(GetZone(entry.zone):queryEntitiesByName(entry.mob)) do nm = mob end
            assert(nm, entry.mob .. ' is missing')
            if restart then
                local due = GetServerVariable(witness)
                assert(due > 0 and GetServerVariable(key) == due, entry.mob .. ': a restart replaced the deadline')
                assertScheduled(nm, due, entry.mob)
            else
                assert(nm:isSpawned() or waitForSpawn(nm), entry.mob .. ' did not keep its first-visit spawn')
                rule('nm_respawn', entry.percent)
                local low = type(entry.wait) == 'table' and entry.wait[1] or entry.wait
                local high = type(entry.wait) == 'table' and entry.wait[2] or entry.wait
                local share = (entry.percent or 100) / 100
                -- The setting shortens each roll once, however often the NM falls.
                for defeat = 1, 2 do
                    if defeat == 2 then
                        SpawnMob(nm:getID())
                        xi.test.world:tickEntity(nm)
                    end
                    player:claimAndKillMob(nm)
                    local wait = GetServerVariable(key) - GetSystemTime()
                    assert(wait >= low * share - 120 and wait <= high * share + 1, string.format('%s: unexpected wait %d after defeat %d', entry.mob, wait, defeat))
                end
                SetServerVariable(witness, GetServerVariable(key))
                rule('nm_respawn', nil)
            end
        end
    end)

    it('restores the beastmen king that was due, and returns to its placeholder after a defeat', function()
        local key = '[HHNM]Orcish_Overlord'
        local now = GetSystemTime()
        if not restart then
            SetServerVariable(key, -(now - 600))
            SetServerVariable('[PH]Overlord_Bakgodek', 5)
        end
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.MONASTIC_CAVERN, level = 99 })
        local first = zones[xi.zone.MONASTIC_CAVERN].mob.ORCISH_OVERLORD
        local overlord, king = GetMobByID(first), GetMobByID(first + 1)
        if restart then
            local due = GetServerVariable('[HHTest]Overlord')
            assert(GetServerVariable(key) == due, 'a restart rerolled the placeholder')
            assertScheduled(overlord, due, 'Orcish Overlord')
            assert(not king:isSpawned(), 'both members of the pair are standing')
        else
            assert(king:isSpawned() or waitForSpawn(king), 'the king that was due never appeared')
            assert(not overlord:isSpawned() and GetServerVariable(key) == -1, 'wrong member or state')
            player:claimAndKillMob(king)
            local due = GetServerVariable(key)
            assert(due > now + 75000 and due <= GetSystemTime() + 86400, 'placeholder was not scheduled: ' .. due)
            assert(GetServerVariable('[PH]Overlord_Bakgodek') == 0 and GetServerVariable('[POP]Overlord_Bakgodek') > now + 250000, 'the king kept his old count')
            SetServerVariable('[HHTest]Overlord', due)
        end
    end)

    it('offers timed land kings only when chosen, one of each pair at a time', function()
        local key = '[HHKing]Fafnir'
        rule('land_kings', 1)
        if not restart then
            SetServerVariable(key, GetSystemTime() - 600)
            SetServerVariable(key .. ':row', 6)
        end
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.DRAGONS_AERY, level = 99 })
        local ids = zones[xi.zone.DRAGONS_AERY].mob
        local fafnir, nidhogg = GetMobByID(ids.FAFNIR), GetMobByID(ids.NIDHOGG)
        if restart then
            local due = GetServerVariable('[HHTest]Nidhogg')
            assert(GetServerVariable(key) == -due, 'a restart changed the next king')
            assertScheduled(nidhogg, due, 'Nidhogg')
            assert(not fafnir:isSpawned(), 'Fafnir overlaps Nidhogg')
        else
            assert(fafnir:isSpawned() or waitForSpawn(fafnir), 'Fafnir did not appear on his date')
            assert(not nidhogg:isSpawned() and GetServerVariable(key) == 1, 'wrong king or state')
            -- The item offer is refused without taking the item.
            player:addItem(xi.item.JUG_OF_HONEY_WINE)
            player.entities:moveTo('qm_fafnir')
            player.actions:tradeNpc('qm_fafnir', { xi.item.JUG_OF_HONEY_WINE })
            assert(player:hasItem(xi.item.JUG_OF_HONEY_WINE), 'timed mode consumed the item')
            player:claimAndKillMob(fafnir)
            -- The seventh defeat in a row always brings the stronger form.
            local due = -GetServerVariable(key)
            assert(due > GetSystemTime() + 75000 and due <= GetSystemTime() + 86400, 'Nidhogg was not scheduled: ' .. GetServerVariable(key))
            assert(GetServerVariable(key .. ':row') == 7, 'the defeats were not counted')
            SetServerVariable('[HHTest]Nidhogg', due)
        end
        -- The other lair loads with the rule off and keeps its item offer.
        rule('land_kings', nil)
        local visitor = xi.test.world:spawnPlayer({ zone = xi.zone.BEHEMOTHS_DOMINION, level = 99 })
        local behemoth = GetMobByID(zones[xi.zone.BEHEMOTHS_DOMINION].mob.BEHEMOTH)
        if behemoth:isSpawned() then DespawnMob(behemoth:getID()) end
        visitor:addItem(xi.item.BEASTLY_SHANK)
        visitor.entities:moveTo('qm_behemoth')
        visitor.actions:tradeNpc('qm_behemoth', { xi.item.BEASTLY_SHANK })
        assert(GetServerVariable('[HHKing]Behemoth') == 0, 'the stock lair was given a schedule')
        assert(not visitor:hasItem(xi.item.BEASTLY_SHANK) and behemoth:isSpawned(), 'the stock item spawn no longer works')
    end)
end)
