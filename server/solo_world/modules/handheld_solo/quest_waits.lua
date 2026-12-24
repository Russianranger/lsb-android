-- A short real-time alternative to a few "come back on another day" hand-ins.
-- The stock Vana'diel day stays stored in the quest and still counts, so the
-- earlier of the two clocks wins and no wait can become longer. Item trades,
-- story order, zoning and the reward are decided by the quest itself.
-- The list of adjusted quests is in docs/quest-waits-0.9.0.md.
require('modules/module_utils')
xi.handheldSolo = xi.handheldSolo or {}
local solo = xi.handheldSolo

solo.questWaitSeconds = 60

local function waitVar(order)
    return '[HHWait]' .. order
end

-- The order has just been paid for. Leftovers from an abandoned order expire.
solo.startWait = function(player, order)
    local ready = GetSystemTime() + solo.questWaitSeconds
    player:setCharVar(waitVar(order), ready, ready + 7 * 86400)
end

-- readyDay is the first game day on which the unmodified quest would continue.
solo.waitOver = function(player, order, readyDay)
    if VanadielUniqueDay() >= readyDay then return true end
    if not solo.enabled('quest_waits') then return false end
    local ready = player:getCharVar(waitVar(order))
    if ready == 0 then
        -- Paid before this release. It needs no second trade, only its minute.
        solo.startWait(player, order)
        return false
    end
    return GetSystemTime() >= ready
end
