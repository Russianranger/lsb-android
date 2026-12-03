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
            assert(ph:getLocalVar('timeToGrow') < GetSystemTime(), 'placeholder did not inherit the overdue timestamp')
            -- Invoke the zone's actual native-backed roam scripts without waiting
            -- for the player's location to enter the monster's active AI region.
            xi.zones.Yuhtunga_Jungle.mobs.Overgrown_Rose.onMobRoam(ph)
            assert(middle:isSpawned() and GetServerVariable(key) == 21, 'Rose Garden did not appear')
            assert(middle:getLocalVar('timeToGrow') < GetSystemTime(), 'second growth lost the offline time')
            xi.zones.Yuhtunga_Jungle.mobs.Rose_Garden.onMobRoam(middle)
            SetServerVariable('[HHTest]RoseFinal', GetServerVariable(key))
        end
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
