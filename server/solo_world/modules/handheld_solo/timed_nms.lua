-- Only script-owned, unconditional timers verified against the pinned server.
-- Lottery, weather/window, battlefield and land-king scheduling stays in LSB.
require('modules/module_utils')
local m = Module:new('handheld_timed_nms')

-- The stock script rolls the normal wait on despawn. If power is lost between
-- death and despawn, use the same roll range from the recorded time of death.
local timers = {
    { 'Rolanberry_Fields', 'Simurgh', 3600, 7200 },
    { 'Sauromugue_Champaign', 'Roc', 3600, 7200 },
    { 'Ordelles_Caves', 'Morbolger', 3600, 7200 },
    { 'Garlaige_Citadel', 'Serket', 75600, 86400 },
    { 'Gustav_Tunnel', 'Bune', 75600, 86400 },
    { 'Kuftal_Tunnel', 'Guivre', 64800, 86400 },
    { 'Uleguerand_Range', 'Jormungand', 144, 240, 1800 },
    { 'Attohwa_Chasm', 'Tiamat', 144, 240, 1800 },
    { 'King_Ranperres_Tomb', 'Vrtra', 144, 240, 1800 },
    { 'Wajaom_Woodlands', 'Hydra', 48, 72, 3600 },
    { 'Mount_Zhayolm', 'Cerberus', 48, 72, 3600, 'CERBERUS' },
    { 'Caedarva_Mire', 'Khimaira', 48, 72, 3600, 'KHIMAIRA' },
    { 'Ifrits_Cauldron', 'Ash_Dragon', 259200, 432000 },
    { 'Eastern_Altepa_Desert', 'Cactrot_Rapido', 172800, 259200 },
    { 'Meriphataud_Mountains', 'Waraxe_Beak', 75600, 86400 },
    { 'Meriphataud_Mountains', 'Coo_Keja_the_Unseen', 75600, 86400 },
    { 'Garlaige_Citadel', 'Skewer_Sam', 75600, 86400 },
    { 'Garlaige_Citadel', 'Old_Two-Wings', 75600, 86400 },
    { 'Yhoator_Jungle', 'Woodland_Sage', 75600, 86400 },
    { 'Yhoator_Jungle', 'Bright-handed_Kunberry', 75600, 77400 },
    { 'Bhaflau_Thickets', 'Harvestman', 75600, 86400 },
    { 'The_Eldieme_Necropolis', 'Anemone', 64800, 86400 },
    { 'Jugner_Forest', 'Meteormauler_Zhagtegg', 75600, 76200 },
    { 'Pashhow_Marshlands', 'BoWho_Warmonger', 76200, 76500 },
}

local function install(entry)
    local zone, name = entry[1], entry[2]
    local path = 'xi.zones.' .. zone .. '.mobs.' .. name .. '.'
    local key = '[HHNM]' .. name
    local function restore(mob)
        local now = GetSystemTime()
        local due = GetServerVariable(key)
        if due == 0 then
            due = now + GetMobRespawnTime(mob:getID())
            SetServerVariable(key, due)
        elseif due < -1 then
            due = -due + math.randomInt(entry[3], entry[4]) * (entry[5] or 1)
            SetServerVariable(key, due)
        end
        mob:setRespawnTime(math.max(1, due - now))
    end
    -- The zone assigns Cerberus and Khimaira their shorter first-world timer
    -- after mob initialization. Restore only once that stock roll is available.
    if entry[6] then
        m:addOverride('xi.zones.' .. zone .. '.Zone.onInitialize', function(area)
            super(area)
            restore(GetMobByID(zones[area:getID()].mob[entry[6]]))
        end)
    end
    m:addOverride(path .. 'onMobInitialize', function(mob)
        super(mob)
        if not entry[6] then restore(mob) end
        mob:addListener('DEATH', 'HH_TIMED_DEATH', function()
            SetServerVariable(key, -GetSystemTime())
        end)
    end)
    m:addOverride(path .. 'onMobSpawn', function(mob)
        super(mob)
        SetServerVariable(key, -1)
    end)
    m:addOverride(path .. 'onMobDespawn', function(mob)
        super(mob)
        SetServerVariable(key, GetSystemTime() + GetMobRespawnTime(mob:getID()))
    end)
end
for _, entry in ipairs(timers) do install(entry) end

-- Stock selects one of Argus and Leech King, including the possibility of the
-- same NM twice. Commit its choice and deadline in one signed server variable.
local pairKey = '[HHNM]Shakhrami'
local pair, ready
local function apply(choice, due)
    local other = 3 - choice
    pair[other]:setRespawnTime(0)
    pair[choice]:setRespawnTime(math.max(1, due - GetSystemTime()))
    SetServerVariable(pairKey, choice == 1 and due or -due)
end

m:addOverride('xi.zones.Maze_of_Shakhrami.Zone.onInitialize', function(zone)
    ready = false
    super(zone)
    local ids = zones[zone:getID()].mob
    pair = { GetMobByID(ids.ARGUS), GetMobByID(ids.LEECH_KING) }
    local value = GetServerVariable(pairKey)
    local choice, due = value >= 0 and 1 or 2, math.abs(value)
    if due == 0 then
        choice = pair[1]:getRespawnTime() > 0 and 1 or 2
        due = GetSystemTime() + GetMobRespawnTime(pair[choice]:getID())
    end
    apply(choice, due)
    ready = true
end)

for i, name in ipairs({ 'Argus', 'Leech_King' }) do
    local path = 'xi.zones.Maze_of_Shakhrami.mobs.' .. name .. '.'
    m:addOverride(path .. 'onMobInitialize', function(entity)
        super(entity)
        entity:addListener('DEATH', 'HH_TIMED_DEATH', function()
            -- One write closes the crash window before native despawn rerolls.
            local due = GetSystemTime() + math.randomInt(3600, 7200)
            SetServerVariable(pairKey, math.randomInt(1, 2) == 1 and due or -due)
        end)
    end)
    m:addOverride(path .. 'onMobSpawn', function(entity)
        super(entity)
        if ready then SetServerVariable(pairKey, i == 1 and 1 or -1) end
    end)
    m:addOverride(path .. 'onMobDespawn', function(entity)
        if not ready then return super(entity) end
        pair[1]:setRespawnTime(0)
        pair[2]:setRespawnTime(0)
        super(entity)
        local choice = GetMobRespawnTime(pair[1]:getID()) > 0 and 1 or 2
        local due = GetSystemTime() + GetMobRespawnTime(pair[choice]:getID())
        SetServerVariable(pairKey, choice == 1 and due or -due)
    end)
end
return m
