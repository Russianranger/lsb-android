-- The stock scripts still decide which PH grows, where the NM appears, and how
-- combat disturbs it. Journal only these four chains, at their own events.
require('modules/module_utils')
local m = Module:new('handheld_growth_nms')

local chains = {
    { zone = 'Yuhtunga_Jungle', key = 'Rose', mid = 'ROSE_GARDEN', last = 'VOLUPTUOUS_VILMA',
      names = { 'Overgrown_Rose', 'Rose_Garden', 'Voluptuous_Vilma' }, firstWait = { 36000, 37800 }, secondWait = { 36000, 37800 } },
    { zone = 'Uleguerand_Range', key = 'Snow', mid = 'SNOW_MAIDEN', last = 'FATHER_FROST',
      names = { 'Morozko', 'Snow_Maiden', 'Father_Frost' }, firstWait = { 115200, 158400 }, secondWait = { 43200, 46800 } },
    { zone = 'Ranguemont_Pass', key = 'Taisai', last = 'TAISAIJIN',
      names = { 'Taisai', false, 'Taisaijin' }, firstWait = { 86400, 259200 } },
    { zone = 'Lufaise_Meadows', key = 'Leshy', mid = 'COLORFUL_LESHY',
      names = { 'Leshy', 'Colorful_Leshy', 'Defoliate_Leshy' }, firstWait = { 43200, 86400 } },
}

-- A stage change commits the deadline under its destination key before changing
-- the selector. An interrupted write can therefore only expose a complete
-- previous or next state. SetServerVariable persists synchronously in LSB.
local function record(s, stage, slot, due)
    local token = stage * 10 + slot
    local key = s.key .. ':' .. token
    if stage ~= 3 and (token ~= s.token or due ~= s.due) then
        SetServerVariable(key, due)
    end
    if token ~= s.token then
        SetServerVariable(s.key, token)
    end
    s.stage, s.slot, s.token, s.due = stage, slot, token, due
end

local function mob(id)
    return GetMobByID(id)
end

local function source(s)
    if s.stage == 1 then
        return s.first + s.slot - 1
    end
    return s.stage == 2 and s.mid or s.last
end

local function holder(s, stage, slot)
    if s.leshy then
        return stage == 1 and s.mid or s.last
    end
    return stage == 1 and s.first + slot - 1 or s.mid
end

local function selected(s, id)
    if s.stage == 1 and s.leshy then
        return id >= s.first and id < s.first + s.count
    end
    return source(s) == id
end

local function readDue(s)
    return mob(holder(s, s.stage, s.slot)):getLocalVar('timeToGrow')
end

local function slotFor(s, id)
    return id - s.first + 1
end

local function setPrimary(s, slot)
    if s.taisai then
        for i = 1, s.count do
            mob(s.first + i - 1):setLocalVar('phIndex', i == slot and s.last - (s.first + i - 1) or 0)
        end
    end
end

local function initialize(c, zone)
    local ids = zones[zone:getID()].mob
    local mid = c.mid and ids[c.mid]
    local last = c.last and ids[c.last] or (mid and mid + 1)
    local s = {
        key = '[HHGrow]' .. c.key, mid = mid, last = last, firstWait = c.firstWait,
        taisai = c.key == 'Taisai', leshy = c.key == 'Leshy',
    }
    s.count = s.leshy and 8 or s.taisai and 3 or 1
    s.first = s.leshy and ids.LESHY_OFFSET or s.taisai and last - 3 or mid - 1
    local token = GetServerVariable(s.key)
    local stage, slot = math.floor(token / 10), token % 10
    local valid = stage >= 1 and stage <= 3 and not (s.taisai and stage == 2) and
        ((s.leshy and stage == 1 and slot == 0) or (slot >= 1 and slot <= s.count))
    local due = valid and stage < 3 and GetServerVariable(s.key .. ':' .. token) or 0
    if valid and (stage == 3 or due > 0) then
        s.stage, s.slot, s.token, s.due = stage, slot, token, due
        if stage == 1 then
            setPrimary(s, slot)
            mob(holder(s, stage, slot)):setLocalVar('timeToGrow', due)
            -- Preserve a restored PH's deadline if its stock spawn is still queued.
            s.pending = not s.leshy and not mob(source(s)):isSpawned()
            s.overdue = math.max(0, GetSystemTime() - due)
        else
            local ph = mob(s.first + slot - 1)
            setPrimary(s, 0)
            DisallowRespawn(ph:getID(), true)
            if ph:isSpawned() then DespawnMob(ph:getID()) end
            local id = source(s)
            local pos = ph:getSpawnPos()
            local nm = mob(id)
            nm:setSpawn(pos.x, pos.y, pos.z, pos.rot)
            DisallowRespawn(id, false)
            SpawnMob(id):setPos(pos.x, pos.y, pos.z, pos.rot)
            if s.leshy or s.taisai then
                nm:setLocalVar('phIndex', s.leshy and ph:getID() or s.last - ph:getID())
            end
            if stage == 2 then mob(holder(s, stage, slot)):setLocalVar('timeToGrow', due) end
        end
    else
        slot = s.leshy and 0 or 1
        if s.taisai then
            for i = 1, s.count do
                if mob(s.first + i - 1):getLocalVar('phIndex') > 0 then slot = i end
            end
        end
        due = mob(holder(s, 1, slot)):getLocalVar('timeToGrow')
        if due == 0 then
            due = GetSystemTime() + math.randomInt(c.firstWait[1], c.firstWait[2])
            mob(holder(s, 1, slot)):setLocalVar('timeToGrow', due)
        end
        record(s, 1, slot, due)
    end
    c.state = s
end

local function restart(s, stage)
    local slot = s.slot
    if s.taisai and stage == 3 then
        -- Stock cycles the offset relative to the NM: 1 -> 2 -> 3 -> 1.
        slot = ((slot + 1) % 3) + 1
    end
    if s.leshy then slot = 0 end
    local delay = 0
    if not s.leshy and not (s.taisai and stage == 3) then
        delay = GetMobRespawnTime(s.first + slot - 1)
    end
    local due = GetSystemTime() + delay + math.randomInt(s.firstWait[1], s.firstWait[2])
    s.overdue, s.pending = nil, nil
    if s.leshy and stage == 1 then mob(s.mid):setLocalVar('timeToGrow', due) end
    record(s, 1, slot, due)
end

local function install(c)
    local base = 'xi.zones.' .. c.zone
    m:addOverride(base .. '.Zone.onInitialize', function(zone)
        -- Stock initializes mobs and chooses the original Taisai before restore.
        c.state = nil
        super(zone)
        initialize(c, zone)
    end)
    for stage = 1, 3 do
        local name = c.names[stage]
        if name then
            local path = base .. '.mobs.' .. name .. '.'
            m:addOverride(path .. 'onMobSpawn', function(entity)
                local s = c.state
                -- Spawn clears all local variables before calling the Lua script.
                if s and s.taisai and s.stage == 1 and stage == 1 and selected(s, entity:getID()) then
                    entity:setLocalVar('phIndex', s.last - entity:getID())
                end
                super(entity)
                if not s or s.stage ~= stage or stage == 3 or not selected(s, entity:getID()) then return end
                if s.pending then
                    mob(holder(s, stage, s.slot)):setLocalVar('timeToGrow', s.due)
                    s.pending = nil
                elseif not s.leshy or stage == 2 then
                    record(s, stage, s.slot, readDue(s))
                end
            end)
            if stage < 3 then
                -- The real stock roam event performs the transition, including its
                -- one-in-twenty Leshy roll. Never replace a PH on an inactive tick.
                m:addOverride(path .. 'onMobRoam', function(entity)
                    local s = c.state
                    local check = s and s.stage == stage and selected(s, entity:getID()) and
                        GetSystemTime() >= readDue(s)
                    if check then s.transitioning = true end
                    super(entity)
                    if not check then return end
                    s.transitioning = false
                    local nextStage = stage == 1 and s.mid and 2 or 3
                    local nm = mob(nextStage == 2 and s.mid or s.last)
                    if not nm:isSpawned() then return end
                    local slot = stage == 1 and slotFor(s, entity:getID()) or s.slot
                    local due = 0
                    if nextStage == 2 then
                        local timer = mob(holder(s, nextStage, slot))
                        due = timer:getLocalVar('timeToGrow') - (s.overdue or 0)
                        due = math.max(1, due)
                        timer:setLocalVar('timeToGrow', due)
                    end
                    s.overdue, s.pending = nil, nil
                    record(s, nextStage, slot, due)
                end)
                for _, event in ipairs({ 'onMobEngage', 'onMobFight', 'onMobDisengage' }) do
                    m:addOverride(path .. event, function(entity, ...)
                        super(entity, ...)
                        local s = c.state
                        if not s or s.stage ~= stage or not selected(s, entity:getID()) then return end
                        s.overdue = nil
                        -- Two stock chains reroll on every combat tick. Checkpoint an
                        -- ongoing fight once a minute and its last roll at disengage.
                        if event ~= 'onMobFight' or GetSystemTime() >= (s.nextFight or 0) then
                            local due = readDue(s)
                            if c.secondWait and event ~= 'onMobDisengage' then
                                -- Rose and Snow roll on disengage. Record an equivalent
                                -- wait if the process instead stops mid-fight.
                                local range = stage == 1 and c.firstWait or c.secondWait
                                due = GetSystemTime() + math.randomInt(range[1], range[2])
                            end
                            if due > 0 then record(s, stage, s.slot, due) end
                            s.nextFight = GetSystemTime() + 60
                        end
                    end)
                end
            end
            -- Record a real defeat before the delayed stock despawn, even when
            -- there is no player or treasure recipient (DEATH is a native event).
            m:addOverride(path .. 'onMobInitialize', function(entity)
                super(entity)
                entity:addListener('DEATH', 'HH_GROWTH_DEATH', function(dead)
                    local s = c.state
                    if not s or s.stage ~= stage or not selected(s, dead:getID()) then return end
                    if stage == 2 and c.secondWait then
                        -- Native despawn distinguishes a kill from growth by the
                        -- deadline; an overdue NM killed in combat is still a kill.
                        dead:setLocalVar('timeToGrow', math.max(readDue(s), GetSystemTime() + 60))
                    end
                    restart(s, stage)
                end)
            end)
            if stage >= 2 then
                m:addOverride(path .. 'onMobDespawn', function(entity)
                    super(entity)
                    local s = c.state
                    if not s or s.transitioning then return end
                    if s.stage == stage and selected(s, entity:getID()) then restart(s, stage) end
                    -- Stock assigns Leshy's and Taisai's exact next deadline when
                    -- it releases the PH. A crash before this uses the death record.
                    if s.stage == 1 and (s.leshy or s.taisai) then
                        local due = readDue(s)
                        if due > 0 then record(s, 1, s.slot, due) end
                    end
                end)
            end
        end
    end
end

for _, chain in ipairs(chains) do install(chain) end
return m
