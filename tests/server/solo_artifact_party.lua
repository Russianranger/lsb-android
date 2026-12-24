-- Test the production job selector with a mixture of personal and ordinary
-- party members. No networking or database needed for the live field path.
for _, path in ipairs({ 'modules/module_utils', 'scripts/globals/gambits', 'scripts/globals/trust' }) do
    package.preload[path] = function() end
end
xi = { objType = { TRUST = 3 }, zoneType = { CITY = 1 }, zoneMisc = { TRUST = 9 },
       module = { registerCommand = function() end } }
Module = { new = function() return { addOverride = function() end } end }
-- Either LuaJIT bit or the minimal mask needed by the single city flag.
bit = bit or { band = function(mask, flag) assert(flag == 1); return mask % 2 end }
dofile(arg[1])

local party, roster, ventures, order = {}, {}, {}, 123
local data, city, allowTrust, reads = {}, false, true, 0
local player = {}
function player:getID() return 100 end
function player:getZoneID() return 10 end
function player:getMainLvl() return 55 end
function player:getMainJob() return 1 end
function player:getData() return data end
function player:getPartyWithTrusts() return party end
function player:getCharVar(name) assert(name == '[HHSquad]Recall'); return order end
function player:canUseMisc(flag) assert(flag == xi.zoneMisc.TRUST); return allowTrust end
function player:getZone() return { getTypeMask = function() return city and 1 or 2 end } end
function HandheldSquadRoster(owner) assert(owner == 100); reads = reads + 1; return roster end
function HandheldVentures(owner) assert(owner == 100); return ventures end
function HandheldMateWasReleased(mate) return mate.released end

local function actor(slot, job, level, owner)
    return { slot = slot, job = job, owner = owner, level = level, zone = 10,
        isAlive = function(self) return not self.dead end,
        getObjType = function() return xi.objType.TRUST end,
        getLocalVar = function(self, name) return name == 'HH_SLOT' and self.slot or self.owner end,
        getZoneID = function(self) return self.zone end,
        getMainJob = function(self) return self.job end,
        getMainLvl = function(self) return self.level end }
end
local eligible = xi.handheldSquad.meetsArtifactJob
local choose = xi.handheldSquad.firstArtifactJob
local mira, kira = actor(1, 3, 52, 100), actor(2, 4, 54, 100)
party = { kira, actor(5, 6, 55, 0), mira, actor(3, 2, 55, 101) }
assert(eligible(player, 1, 55) and eligible(player, 3, 52) and not eligible(player, 3, 53))
assert(not eligible(player, 2) and not eligible(player, 6) and reads == 0)
assert(choose(player, 50, function() return true end) == 1)
assert(choose(player, 50, function(job) return job ~= 1 end) == 3)
order = 213
assert(choose(player, 50, function(job) return job ~= 1 end) == 4)
mira.dead = true
assert(not eligible(player, 3))
mira.dead, mira.released = false, true
assert(not eligible(player, 3))
mira.released, mira.zone = false, 12
assert(not eligible(player, 3))
mira.zone, order = 10, 2
assert(not eligible(player, 3)) -- dismissed, still animating in the party
assert(reads == 0)

-- A missing mate in an outdoor or restricted battlefield never substitutes.
party, order, allowTrust = {}, 123, false
assert(not eligible(player, 3) and reads == 0)
city, ventures = true, { [2] = { task = 'forage' } }
for slot, job in ipairs({3, 4, 1, 5}) do
    roster[slot] = { main = job, jobs = { [job] = { level = 75 } } }
end
assert(eligible(player, 3, 55) and not eligible(player, 3, 56))
assert(not eligible(player, 4) and not eligible(player, 5) and reads == 1)
order = 23
assert(not eligible(player, 3))
order = 0
assert(not eligible(player, 3) and reads == 1)
print('Artifact Armor qualification passed for live, traveling, benched, released, dead, foreign and away mates')
