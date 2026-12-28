-- Optional: an earned Signet, Sanction or Sigil stays until it is replaced or
-- cancelled. Only its clock changes. The guards, staves, campaign officers and
-- every other rule still decide who receives an effect and when it is removed.
-- Adapted from Hurami89/xi-forever-offline-server 4ac92dbf (GPL-3.0).
require('modules/module_utils')
require('scripts/effects/signet')
require('scripts/effects/sanction')
require('scripts/effects/sigil')
local m = Module:new('handheld_signet')
local solo = xi.handheldSolo

local kept = { signet = xi.effect.SIGNET, sanction = xi.effect.SANCTION, sigil = xi.effect.SIGIL }

-- The time that was left when the clock stopped. It marks an effect as ours, so
-- an effect that never had an expiry is not given one later.
local function leftVar(id)
    return '[HHKeep]' .. id
end

local function settle(player, id, effect)
    local duration = effect:getDuration()
    if solo.enabled('signet') then
        if duration > 0 then
            player:setCharVar(leftVar(id), math.max(60, math.floor(effect:getTimeRemaining() / 1000)))
            effect:setDuration(0)
            return true
        end
    elseif duration == 0 then
        local left = player:getCharVar(leftVar(id))
        if left > 0 then
            effect:resetStartTime()
            effect:setDuration(left * 1000)
            player:setCharVar(leftVar(id), 0)
            return true
        end
    end
    return false
end

for name, id in pairs(kept) do
    -- Runs when an effect is earned and once after every login or zone change.
    m:addOverride('xi.effects.' .. name .. '.onEffectGain', function(target, effect)
        super(target, effect)
        if target:isPC() then settle(target, id, effect) end
    end)

    -- Expired, cancelled or replaced. Zoning and logging out do not come here.
    m:addOverride('xi.effects.' .. name .. '.onEffectLose', function(target, effect)
        super(target, effect)
        if target:isPC() and target:getCharVar(leftVar(id)) ~= 0 then target:setCharVar(leftVar(id), 0) end
    end)
end

-- A change in Settings reaches the character in the world at once. Anyone else
-- is settled by the same handler at their next login.
solo.ruleListeners.signet = function(_, _, player)
    if not player then return end
    for _, id in pairs(kept) do
        local effect = player:getStatusEffect(id)
        if effect and settle(player, id, effect) then effect:setIcon(effect:getIcon()) end
    end
end

return m
