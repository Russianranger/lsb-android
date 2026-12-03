-- Exercise the same entity requests that a party cutscene sends to the map.
local ffi = require('ffi')

local function request(player, index)
    player.packets:clear()
    local packet = ffi.new('uint16_t[4]')
    packet[2] = index -- C2S CHARREQ ActIndex follows the four-byte header.
    player.packets:send(0x016, packet, ffi.sizeof(packet))
    return player.packets:getIncoming()
end

local function expectSpawn(player, entity, kind)
    local packets = request(player, entity:getTargID())
    for _, packet in ipairs(packets) do
        local data = packet.data
        if packet.type == kind then
            local id = data[4] + 256 * data[5] + 65536 * data[6] + 16777216 * data[7]
            assert(id == entity:getID() and data[8] + 256 * data[9] == entity:getTargID(),
                'CHARREQ returned the wrong actor')
            assert(bit.band(data[10], 0x07) == 0x07, 'CHARREQ did not send the full spawn update')
            return packets
        end
    end
    error(string.format('Missing spawn packet 0x%03x for actor %d', kind, entity:getID()))
end

describe('Battlefield party cutscene entity requests', function()
    it('answers Trust, avatar, player and NPC requests while preserving normal filtering', function()
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.WEST_RONFAURE, job = xi.job.SMN, level = 75 })
        local other = xi.test.world:spawnPlayer({ zone = xi.zone.WEST_RONFAURE })
        player:spawnPet(xi.petId.CARBUNCLE)
        player:spawnTrust(xi.magic.spell.NAJI)
        xi.test.world:skipTime(1)
        local trust
        for _, member in ipairs(player:getPartyWithTrusts()) do
            if member:isTrust() then trust = member end
        end
        expectSpawn(player, assert(trust, 'Trust did not spawn'), 0x00E)
        expectSpawn(player, assert(player:getPet(), 'Avatar did not spawn'), 0x00E)
        expectSpawn(player, assert(player.entities:get('Signpost')), 0x00E)
        expectSpawn(player, other, 0x00D)

        local status = false
        for _, packet in ipairs(expectSpawn(player, player, 0x00D)) do
            if packet.type == 0x037 then status = true end
        end
        assert(status, 'Self-request did not return character status')
        other:setGMHidden(true)
        assert(#request(player, other:getTargID()) == 0, 'Hidden character was shown')
        assert(#request(player, player.entities:get('Wild_Rabbit'):getTargID()) == 0, 'Ordinary monster was shown')
        assert(#request(player, 0x0FFF) == 0, 'Missing actor produced a spawn packet')
    end)
end)
