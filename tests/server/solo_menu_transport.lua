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
        local function await(name, directory)
            local deadline = os.time() + 65
            repeat
                xi.test.world:tick()
                local file = io.open((directory or signals) .. '/' .. name)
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
        for _, container in ipairs({ xi.inv.MOGCASE, xi.inv.WARDROBE }) do
            if character:getContainerSize(container) == 0 then character:changeContainerSize(container, 30) end
        end
        character:changeContainerSize(xi.inv.MOGSACK, 1 - character:getContainerSize(xi.inv.MOGSACK)) -- One slot is soon full.
        character:addItem(xi.item.LEATHER_BANDANA)
        character:addItem({ id = xi.item.LEATHER_BANDANA, signature = 'Mira' })
        character:addItem(xi.item.BRONZE_CAP)
        character:equipItem(xi.item.BRONZE_CAP)
        SetServerVariable('[HHRule]nm_respawn', 0)
        xi.handheldSolo.reloadRules()
        signal('owner-in', tostring(owner:getID()))

        -- The rule is cached until the supervisor announces a change.
        SetServerVariable('[HHRule]nm_respawn', 26)
        assert(xi.handheldSolo.rule('nm_respawn') == 100, 'rule was read without an announcement')
        await('rules.json', os.getenv('XI_HANDHELD_MENU_DIR'))
        local tries = 0
        while xi.handheldSolo.rule('nm_respawn') ~= 25 and tries < 200 do
            xi.test.world:tick()
            ffi.C.usleep(20000)
            tries = tries + 1
        end
        assert(xi.handheldSolo.rule('nm_respawn') == 25, 'the saved rule never reached the map')
        SetServerVariable('[HHRule]nm_respawn', 0)
        signal('rules-read')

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
