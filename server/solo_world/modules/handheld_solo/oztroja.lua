-- One person has to light four torches and reach the brass door on foot. Give
-- both timers twice as long. The puzzle, its reset and later attempts are stock.
-- Adapted from Hurami89/xi-forever-offline-server 4ac92dbf (GPL-3.0).
require('modules/module_utils')
local m = Module:new('handheld_oztroja')

local doorSeconds, torchSeconds = 70, 74

for _, stand in ipairs({ '_m72', '_m73', '_m74', '_m75' }) do
    m:addOverride('xi.zones.Castle_Oztroja.npcs.' .. stand .. '.onEventFinish', function(player, csid, option, npc)
        local floor = zones[xi.zone.CASTLE_OZTROJA].npc.BRASS_DOOR_FLOOR_4_H7
        local door = GetNPCByID(floor)
        if option ~= 1 or not door or door:getAnimation() ~= xi.animation.CLOSE_DOOR then
            return super(player, csid, option, npc)
        end

        door:openDoor(doorSeconds)
        for offset = 2, 5 do
            local torch = GetNPCByID(floor + offset)
            if torch then
                torch:setAnimation(xi.animation.CLOSE_DOOR)
                torch:openDoor(torchSeconds)
            end
        end
    end)
end

return m
