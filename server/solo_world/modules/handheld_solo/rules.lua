-- World rules chosen in the launcher. The launcher saves each choice as a server
-- variable holding value + 1, so a missing variable keeps the default below.
-- rules.json holds the same defaults for the launcher and the supervisor.
require('modules/module_utils')
xi.handheldSolo = xi.handheldSolo or {}
local solo = xi.handheldSolo

local defaults =
{
    nm_respawn = 100,
    land_kings = 0,
    signet = 0,
    quest_waits = 1,
    battlefield_mates = 1,
    auction_era = 0,
    pankration = 1,
    mesh_receipt = 0,
    read_ahead = 0,
}
local cached = {}
solo.ruleDefaults = defaults

solo.rule = function(name)
    local value = cached[name]
    if value == nil then
        local stored = GetServerVariable('[HHRule]' .. name)
        value = stored > 0 and stored - 1 or defaults[name]
        cached[name] = value
    end
    return value
end

solo.enabled = function(name)
    return solo.rule(name) ~= 0
end

-- The supervisor has committed a change. Features that keep state of their own
-- add a function here. Everything else reads solo.rule() at the moment of use.
-- player is the signed-in character, if one is in the world.
solo.ruleListeners = solo.ruleListeners or {}
solo.reloadRules = function(player)
    local before = cached
    cached = {}
    for name in pairs(defaults) do
        local value = solo.rule(name)
        local listener = solo.ruleListeners[name]
        if listener and before[name] ~= nil and before[name] ~= value then listener(value, before[name], player) end
    end
end
