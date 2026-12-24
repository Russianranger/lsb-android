-- Run with LuaJIT: solo_nms.lua <pinned LSB tree> <Android handheld_solo directory>.
-- Loads the unmodified stock scripts alongside the shipped overrides. A "boot"
-- discards every entity, listener, queued timer and closure except the journal.
local stock, modules = assert(arg[1]), assert(arg[2])
local noop = function() end
local db, entities, overrides, scripts, now = {}, {}, {}, {}, 1700000000
local lottery, alternate = 1, false
local implemented = {}
package.loaded['modules/module_utils'] = true
Module = { new = function() return { addOverride = function(_, path, f) overrides[path] = f end } end }
GetSystemTime = function() return now end
GetServerVariable = function(k) return db[k] or 0 end
SetServerVariable = function(k, v) assert(type(v) == 'number'); db[k] = v end
GetMobByID = function(id) return assert(entities[id], 'invalid mob ' .. tostring(id)) end
GetMobRespawnTime = function(id) return GetMobByID(id).wait end
DisallowRespawn = function(id, value) GetMobByID(id).disabled = value end
VanadielHour = function() return 12 end
math.randomInt = function(a, b)
    if a == 1 and b == 20 then return lottery end
    if a == 1 and b == 100 then return alternate and 90 or 10 end
    return a
end
local function fire(path, entity, ...)
    local outer = super
    super = scripts[path] or noop
    local f = overrides[path] or super
    f(entity, ...)
    super = outer
end
SpawnMob = function(id)
    local e = GetMobByID(id)
    e.vars, e.up = {}, true
    fire(e.path .. 'onMobSpawn', e)
    return e
end
DespawnMob = function(id)
    local e = GetMobByID(id)
    e.up = false
    fire(e.path .. 'onMobDespawn', e)
end
local function stockScript(z, path)
    local key = 'xi.zones.' .. z .. '.' .. path:gsub('/', '.') .. '.'
    if not implemented[key] then
        local object = dofile(stock .. '/scripts/zones/' .. z .. '/' .. path .. '.lua')
        for event, f in pairs(object) do scripts[key .. event] = f end
        implemented[key] = true
    end
    return key
end
local function make(zone, name, id)
    local p = stockScript(zone, 'mobs/' .. name)
    local e = { path = p, id = id, vars = {}, wait = 300, up = false, pos = { x = id, y = 0, z = 1, rot = 3 } }
    function e:getID() return id end
    function e:getLocalVar(k) return self.vars[k] or 0 end
    function e:setLocalVar(k, v) self.vars[k] = v end
    function e:isSpawned() return self.up end
    function e:getSpawnPos() return self.pos end
    e.getPos = e.getSpawnPos
    function e:setSpawn(x, y, z, rot) self.pos = { x = x, y = y, z = z, rot = rot } end
    e.setPos = e.setSpawn
    function e:setRespawnTime(v) self.wait, self.disabled = v, v == 0 end
    function e:getRespawnTime() return self.disabled and 0 or self.wait end
    function e:addListener(event, _, f) if event == 'DEATH' then self.die = f end end
    e.setMod, e.setMobMod, e.addImmunity, e.addStatusEffect = noop, noop, noop, noop
    function e:getStatusEffect() return { setEffectFlags = noop } end
    entities[id] = e
end
local names = {
    Yuhtunga_Jungle = { 'Overgrown_Rose', 'Rose_Garden', 'Voluptuous_Vilma' },
    Uleguerand_Range = { 'Morozko', 'Snow_Maiden', 'Father_Frost' },
    Ranguemont_Pass = { 'Taisai', 'Taisai', 'Taisai', 'Taisaijin' },
    Lufaise_Meadows = { 'Leshy', 'Leshy', 'Leshy', 'Leshy', 'Leshy', 'Leshy', 'Leshy', 'Leshy', 'Colorful_Leshy', 'Defoliate_Leshy' },
    Maze_of_Shakhrami = { 'Argus', 'Leech_King' },
    Mount_Zhayolm = { 'Cerberus' },
    Rolanberry_Fields = { 'Simurgh' },
}
local function boot(zone)
    entities, overrides, scripts, implemented = {}, {}, {}, {}
    xi = { zone = { [zone:upper()] = 1 }, mobMod = {}, mod = {}, immunity = {}, effect = {}, effectFlag = {},
           conquest = { setRegionalConquestOverseers = noop }, helm = { initZone = noop }, helmType = {},
           darkRider = { addHoofprints = noop }, treasure = { initZone = noop } }
    zones = { { mob = { ROSE_GARDEN = 2, VOLUPTUOUS_VILMA = 3, SNOW_MAIDEN = 2, FATHER_FROST = 3,
                        TAISAIJIN = 4, LESHY_OFFSET = 1, COLORFUL_LESHY = 9, ARGUS = 1, LEECH_KING = 2, CERBERUS = 1 } } }
    for _, file in ipairs({ 'rules', 'growth_nms', 'timed_nms' }) do dofile(modules .. '/' .. file .. '.lua') end
    for i, name in ipairs(names[zone]) do make(zone, name, i) end
    for _, e in ipairs(entities) do fire(e.path .. 'onMobInitialize', e) end
    for i, e in ipairs(entities) do
        if e.path:match('Overgrown_Rose%.') or e.path:match('Morozko%.') or e.path:match('%.Taisai%.') or e.path:match('%.Leshy%.') then
            SpawnMob(i)
        end
    end
    local path = 'xi.zones.' .. zone .. '.Zone.'
    if zone == 'Maze_of_Shakhrami' or zone == 'Ranguemont_Pass' or zone == 'Mount_Zhayolm' then
        stockScript(zone, 'Zone')
    end
    fire(path .. 'onInitialize', { getID = function() return 1 end })
end
package.preload['scripts/mixins/rage'] = function() return {} end
package.preload['scripts/mixins/job_special'] = function() return {} end
local function event(i, name) local e = entities[i]; fire(e.path .. name, e) end
local function kill(i) local e = entities[i]; e:die(); DespawnMob(i) end
local function step() now = now + 1 end

for _, c in ipairs({
    { 'Yuhtunga_Jungle', 'Rose', 36000, 36000 },
    { 'Uleguerand_Range', 'Snow', 115200, 43200 },
}) do
    local zone, key, first, second = c[1], '[HHGrow]' .. c[2], c[3], c[4]
    db = {}; boot(zone)
    assert(db[key] == 11 and db[key .. ':11'] == now + first)
    now = now + first - 10; boot(zone)
    event(1, 'onMobRoam'); assert(not entities[2].up)
    event(1, 'onMobEngage'); step(); boot(zone)
    assert(entities[1]:getLocalVar('timeToGrow') == now - 1 + first, 'interrupted combat lost disturbance')
    now = now + first + second + 10; boot(zone)
    event(1, 'onMobRoam'); assert(entities[2].up and db[key] == 21)
    assert(entities[2]:getLocalVar('timeToGrow') < now, 'offline time did not carry into second stage')
    boot(zone); assert(entities[2].up and entities[1].disabled)
    event(2, 'onMobRoam'); assert(entities[3].up and db[key] == 31)
    boot(zone); assert(entities[3].up and not entities[2].up)
    kill(3); assert(db[key] == 11 and not entities[1].disabled)
    now = db[key .. ':11'] + 1; boot(zone); event(1, 'onMobRoam')
    now = db[key .. ':21'] + 1; kill(2)
    assert(not entities[1].disabled and db[key] == 11, 'overdue mid-stage death stranded the PH')
    -- A hard stop after native death, before despawn, cannot restore the dead NM.
    now = db[key .. ':11'] + 1; boot(zone); event(1, 'onMobRoam'); entities[2]:die()
    boot(zone); assert(not entities[2].up and entities[1].up)
end
db = {}; boot('Ranguemont_Pass')
local tk = '[HHGrow]Taisai'
assert(db[tk] == 13 and entities[3]:getLocalVar('phIndex') == 1)
now = db[tk .. ':13'] + 1; boot('Ranguemont_Pass')
event(1, 'onMobRoam'); assert(not entities[4].up)
event(3, 'onMobRoam'); assert(entities[4].up and db[tk] == 33)
boot('Ranguemont_Pass'); assert(entities[4]:getLocalVar('phIndex') == 1)
kill(4); assert(db[tk] == 12 and entities[2]:getLocalVar('phIndex') == 2)
boot('Ranguemont_Pass'); assert(entities[2]:getLocalVar('phIndex') == 2 and entities[3]:getLocalVar('phIndex') == 0)
db = {}; boot('Lufaise_Meadows')
local lk = '[HHGrow]Leshy'
now = db[lk .. ':10'] + 50000; boot('Lufaise_Meadows'); lottery = 2
event(4, 'onMobRoam'); assert(not entities[9].up)
lottery = 1; event(4, 'onMobRoam'); assert(db[lk] == 24 and entities[9].up)
boot('Lufaise_Meadows'); assert(entities[9]:getLocalVar('phIndex') == 4)
event(9, 'onMobRoam'); assert(db[lk] == 34 and entities[10]:getLocalVar('phIndex') == 4)
boot('Lufaise_Meadows'); kill(10); assert(db[lk] == 10 and not entities[4].disabled)
db = {}; boot('Rolanberry_Fields')
local sk = '[HHNM]Simurgh'
assert(entities[1].wait == 3600); now = now + 1000; boot('Rolanberry_Fields'); assert(entities[1].wait == 2600)
SpawnMob(1); assert(db[sk] == -1); boot('Rolanberry_Fields'); assert(entities[1].wait == 1)
SpawnMob(1); entities[1]:die(); now = now + 100; boot('Rolanberry_Fields'); assert(entities[1].wait == 3500)
SpawnMob(1); kill(1); assert(db[sk] == now + 3600)
db = {}; boot('Mount_Zhayolm'); assert(entities[1].wait == 12 * 3600, 'lost shorter maintenance roll')
SpawnMob(1); kill(1); now = now + 4000; boot('Mount_Zhayolm'); assert(entities[1].wait == 48 * 3600 - 4000)
db = {}; boot('Maze_of_Shakhrami')
local pk = '[HHNM]Shakhrami'
assert(entities[1].wait == 900 and entities[2].disabled)
alternate = true; now = now + 100; boot('Maze_of_Shakhrami'); assert(entities[1].wait == 800 and entities[2].disabled)
SpawnMob(1); kill(1); assert(db[pk] == -(now + 3600))
alternate = false; boot('Maze_of_Shakhrami'); assert(entities[1].disabled and entities[2].wait == 3600)
SpawnMob(2); entities[2]:die(); boot('Maze_of_Shakhrami'); assert(entities[1].wait == 3600 and entities[2].disabled)
print('Passed growth, disturbance, defeat, staggered respawn, shared lottery and process restart scenarios')
