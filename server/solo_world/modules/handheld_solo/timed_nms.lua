-- Only unconditional timers verified against the pinned server. Lottery, weather,
-- quest, forced-pop, battlefield and event monsters keep LSB's own rules. The
-- land kings have their own optional module.
require('modules/module_utils')
local m = Module:new('handheld_timed_nms')
xi.handheldSolo = xi.handheldSolo or {}
local solo = xi.handheldSolo

-- The player's respawn setting shortens a wait once, when it is rolled. Every
-- saved time is the final one, so a restart neither rolls nor shortens it again.
solo.nmWait = function(seconds)
    local percent = solo.rule('nm_respawn')
    if seconds <= 60 or percent >= 100 then return seconds end
    return math.max(60, math.floor(seconds * percent / 100))
end

-- A device clock that was moved back must not stretch a wait past its longest roll.
solo.nmRemaining = function(due, longest)
    return math.max(1, math.min(due - GetSystemTime(), longest))
end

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
    -- These appear when the stock server starts. A saved defeat now outlives a
    -- restart, while a world that has never recorded one keeps the first visit.
    { 'Den_of_Rancor', 'Tonberry_Pontifex', 75600, 86400, atStart = true },
    { 'Misareaux_Coast', 'Upyri', 75600, 86400, atStart = true },
    { 'Palborough_Mines', 'NoMho_Crimsonarmor', 75600, 86400, atStart = true },
    { 'Phomiuna_Aqueducts', 'Tres_Duendes', 75600, 86400, atStart = true },
    { 'Quicksand_Caves', 'Antican_Consul', 75600, 86400, atStart = true },
    { 'Riverne-Site_B01', 'Boroka', 75600, 86400, atStart = true },
    { 'Sea_Serpent_Grotto', 'Ocean_Sahagin', 75600, 86400, atStart = true },
    { 'The_Boyahda_Tree', 'Ancient_Goobbue', 75600, 86400, atStart = true },
    { 'Toraimarai_Canal', 'Oni_Carcass', 75600, 86400, atStart = true },
    { 'Mamook', 'Dragonscaled_Bugaal_Ja', 100800, 259200, atStart = true },
    -- A fixed wait from the zone data, without a script of its own.
    { 'RoMaeve', 'Shikigami_Weapon', 76500, 76500, atStart = true },
    { 'Uleguerand_Range', 'Mountain_Worm_NM', 75600, 75600, atStart = true },
    { 'Toraimarai_Canal', 'Brazen_Bones', 28800, 28800, atStart = true },
}
solo.timedNms = timers

local function install(entry)
    local zone, name = entry[1], entry[2]
    local path = 'xi.zones.' .. zone .. '.mobs.' .. name .. '.'
    local key = '[HHNM]' .. name
    local longest = entry[4] * (entry[5] or 1)
    -- A scripted NM rolls its next wait on every despawn. One with a fixed wait
    -- has no script, and its native value still holds the previous, shorter one.
    local function nextWait(mob)
        return solo.nmWait(entry[3] == entry[4] and longest or GetMobRespawnTime(mob:getID()))
    end
    local function restore(mob)
        local now = GetSystemTime()
        local due = GetServerVariable(key)
        if due == 0 then
            if entry.atStart then return end
            due = now + nextWait(mob)
            SetServerVariable(key, due)
        elseif due < -1 then
            due = -due + solo.nmWait(math.randomInt(entry[3], entry[4]) * (entry[5] or 1))
            SetServerVariable(key, due)
        end
        mob:setRespawnTime(solo.nmRemaining(due, longest))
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
        local wait = nextWait(mob)
        mob:setRespawnTime(wait)
        SetServerVariable(key, GetSystemTime() + wait)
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
    pair[choice]:setRespawnTime(solo.nmRemaining(due, 7200))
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
        due = GetSystemTime() + solo.nmWait(GetMobRespawnTime(pair[choice]:getID()))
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
            local due = GetSystemTime() + solo.nmWait(math.randomInt(3600, 7200))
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
        local wait = solo.nmWait(GetMobRespawnTime(pair[choice]:getID()))
        pair[choice]:setRespawnTime(wait)
        SetServerVariable(pairKey, choice == 1 and GetSystemTime() + wait or -(GetSystemTime() + wait))
    end)
end
return m
