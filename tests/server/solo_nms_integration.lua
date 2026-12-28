-- The native runner executes the same file twice against its disposable DB.
-- The second process must restore the first one's actual gameplay writes.
local restart = os.getenv('HH_NM_RESTART_PROBE') == '1'

describe('Handheld long-spawn NM persistence', function()
    it('grows an overdue rose through both stock stages and restores Vilma on restart', function()
        local key = '[HHGrow]Rose'
        if not restart then
            SetServerVariable(key .. ':11', GetSystemTime() - 86400)
            SetServerVariable(key, 11)
        else
            assert(GetServerVariable('[HHTest]RoseFinal') == 31, 'missing the first process witness')
        end
        local zone = xi.zone.YUHTUNGA_JUNGLE
        xi.test.world:spawnPlayer({ zone = zone })
        local ids = zones[zone].mob
        local ph = GetMobByID(ids.ROSE_GARDEN - 1)
        local middle = GetMobByID(ids.ROSE_GARDEN)
        local final = GetMobByID(ids.VOLUPTUOUS_VILMA)
        if not restart then
            -- Zone-in may have already ticked both overdue actors. Drive the
            -- native AI only while growth is pending, and read its durable
            -- intermediate deadline even if Rose Garden has already matured.
            for _ = 1, 4 do
                if GetServerVariable(key) == 31 then break end
                xi.test.world:skipTime(10)
                xi.test.world:tickEntity(ph)
                xi.test.world:tickEntity(middle)
            end
            local first = GetServerVariable(key .. ':11')
            local second = GetServerVariable(key .. ':21')
            assert(first > 0 and second < GetSystemTime() and
                second >= first + 36000 and second <= first + 37800 + 5,
                'Rose Garden did not preserve its normal growth interval across the offline day')
            SetServerVariable('[HHTest]RoseFinal', GetServerVariable(key))
        end
        -- Native despawn leaves both previous stages visible during a 3s fade.
        xi.test.world:skipTime(5)
        xi.test.world:tickEntity(ph)
        xi.test.world:tickEntity(middle)
        assert(not ph:isSpawned() and not middle:isSpawned(), 'a previous stage remained after its fade')
        assert(final:isSpawned() and GetServerVariable(key) == 31, 'Vilma did not survive maturation/restoration')
    end)

    it('spawns overdue Tiamat, records her actual death and restores that same respawn deadline', function()
        local key = '[HHNM]Tiamat'
        if not restart then SetServerVariable(key, GetSystemTime() - 600) end
        local zone = xi.zone.ATTOHWA_CHASM
        local p = xi.test.world:spawnPlayer({ zone = zone, level = 99 })
        local nm = GetMobByID(zones[zone].mob.TIAMAT)
        if restart then
            local due = GetServerVariable('[HHTest]TiamatDue')
            assert(due > GetSystemTime() and GetServerVariable(key) == due, 'first process deadline was replaced')
            local diff = nm:getRespawnTime() - (due - GetSystemTime())
            assert(not nm:isSpawned() and math.abs(diff) < 90, 'native spawn handler lost the saved wait')
        else
            xi.test.world:skipTime(35)
            xi.test.world:tick(xi.tick.SPAWN)
            assert(nm:isSpawned() and GetServerVariable(key) == -1, 'Tiamat did not become available')
            p:claimAndKillMob(nm)
            local due = GetServerVariable(key)
            local delay = GetMobRespawnTime(nm:getID())
            assert(delay >= 144 * 1800 and delay <= 240 * 1800 and delay % 1800 == 0, 'invalid native respawn roll')
            assert(math.abs(due - GetSystemTime() - delay) < 90, 'actual native despawn roll was not recorded')
            SetServerVariable('[HHTest]TiamatDue', due)
        end
    end)
end)
