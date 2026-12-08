-- Keep two real map sessions alive while the Android SquadMenuClient exchanges files.
local ffi = require('ffi')
ffi.cdef[[int usleep(unsigned int usec);]]

describe('Android squad menu transport', function()
    it('serves the local player and applies the Android requests to the live party', function()
        local signals = assert(os.getenv('LSB_SQUAD_TEST_SIGNALS'))
        local function signal(name, value)
            local file = assert(io.open(signals .. '/signal.tmp', 'w'))
            file:write(value or '')
            file:close()
            assert(os.rename(signals .. '/signal.tmp', signals .. '/' .. name))
        end
        local function await(name)
            local deadline = os.time() + 65
            repeat
                xi.test.world:tick()
                local file = io.open(signals .. '/' .. name)
                if file then file:close() return end
                ffi.C.usleep(20000)
            until os.time() >= deadline
            error('Timed out waiting for Android menu step ' .. name)
        end
        local function mate(player)
            for _, member in ipairs(player:getPartyWithTrusts()) do
                if member:isTrust() and member:getLocalVar('HANDHELD_MATE') == player:getID() then
                    return member
                end
            end
        end
        signal('ready')
        await('start-remote')
        local remote = xi.test.world:spawnPlayer({ zone = xi.zone.WEST_RONFAURE, level = 12 })
        signal('remote-in')
        await('start-local')
        local owner = xi.test.world:spawnPlayer({ zone = xi.zone.WEST_RONFAURE, level = 12, loopback = true })
        local character = GetPlayerByID(owner:getID())
        character:setPos(12.5, 1.25, -42.75, 64)
        character:setGil(3456)
        character:addItem(xi.item.FIRE_CRYSTAL, 3)
        signal('owner-in', tostring(owner:getID()))

        await('called')
        local active = assert(mate(GetPlayerByID(owner:getID())), 'Call did not create the owner’s real Trust')
        assert(active:getLocalVar('HH_SLOT') == 1 and not mate(GetPlayerByID(remote:getID())))
        signal('party-checked')
        await('dismissed')
        xi.test.world:skipTime(4)
        assert(not mate(GetPlayerByID(owner:getID())), 'Dismiss left an active party member')
        owner:gotoZone(xi.zone.EAST_RONFAURE)
        signal('zoned')
        await('finished')
    end)
end)
