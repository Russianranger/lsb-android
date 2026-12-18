-- Optional timed land kings. With the rule off, Fafnir, Adamantoise, Behemoth and
-- their stronger forms are called with items exactly as on the stock server.
-- Timed mode follows Hurami89/xi-forever-offline-server f55cf396 (GPL-3.0): the
-- saved date is the final one, and the two members of a pair never overlap.
require('modules/module_utils')
local m = Module:new('handheld_land_kings')
xi.handheldSolo = xi.handheldSolo or {}
local solo = xi.handheldSolo

local shortest, longest = 75600, 86400
local lairs =
{
    { zone = 'Dragons_Aery', names = { 'Fafnir', 'Nidhogg' }, ids = { 'FAFNIR', 'NIDHOGG' }, qm = 'qm_fafnir' },
    { zone = 'Valley_of_Sorrows', names = { 'Adamantoise', 'Aspidochelone' }, ids = { 'ADAMANTOISE', 'ASPIDOCHELONE' }, qm = 'qm_adamantoise' },
    { zone = 'Behemoths_Dominion', names = { 'Behemoth', 'King_Behemoth' }, ids = { 'BEHEMOTH', 'KING_BEHEMOTH' }, qm = 'qm_behemoth' },
}
solo.landKings = lairs

-- From the third defeat in a row the stronger form has one chance in five, and
-- the seventh always brings it. The server's beastmen kings use the same odds.
local function nextKing(defeats)
    return (defeats >= 7 or (defeats >= 3 and math.randomInt(1, 100) <= 20)) and 2 or 1
end

local function install(lair)
    local key, countKey = '[HHKing]' .. lair.names[1], '[HHKing]' .. lair.names[1] .. ':row'
    local kings, timed

    local function schedule(choice, due)
        SetServerVariable(key, choice == 1 and due or -due)
        local other = kings[3 - choice]
        other:setRespawnTime(0)
        DisallowRespawn(other:getID(), true)
        DisallowRespawn(kings[choice]:getID(), false)
        kings[choice]:setRespawnTime(solo.nmRemaining(due, longest))
    end

    m:addOverride('xi.zones.' .. lair.zone .. '.Zone.onInitialize', function(zone)
        timed = nil
        super(zone)
        -- Read once per server start. The other path stays untouched until then.
        if not solo.enabled('land_kings') then return end
        local ids = zones[zone:getID()].mob
        kings = { GetMobByID(ids[lair.ids[1]]), GetMobByID(ids[lair.ids[2]]) }
        for _, king in ipairs(kings) do king:setMobMod(xi.mobMod.IDLE_DESPAWN, 0) end
        timed = true
        local value = GetServerVariable(key)
        local choice, due = value >= 0 and 1 or 2, math.abs(value)
        if due == 0 then
            due = GetSystemTime() + solo.nmWait(math.randomInt(shortest, longest))
        end
        schedule(choice, due)
    end)

    for i, name in ipairs(lair.names) do
        local path = 'xi.zones.' .. lair.zone .. '.mobs.' .. name .. '.'

        m:addOverride(path .. 'onMobSpawn', function(mob)
            super(mob)
            if timed then SetServerVariable(key, i == 1 and 1 or -1) end
        end)

        m:addOverride(path .. 'onMobInitialize', function(mob)
            super(mob)
            mob:addListener('DEATH', 'HH_KING_DEATH', function()
                if not timed then return end
                -- The result is final here. The native despawn only applies it.
                local defeats = i == 1 and GetServerVariable(countKey) + 1 or 0
                local choice = nextKing(defeats)
                local due = GetSystemTime() + solo.nmWait(math.randomInt(shortest, longest))
                SetServerVariable(countKey, defeats)
                SetServerVariable(key, choice == 1 and due or -due)
            end)
        end)

        m:addOverride(path .. 'onMobDespawn', function(mob)
            super(mob)
            if not timed then return end
            local value = GetServerVariable(key)
            if math.abs(value) <= 1 then
                -- Removed without a defeat. The same king returns shortly.
                schedule(i, GetSystemTime() + 900)
            else
                schedule(value > 0 and 1 or 2, math.abs(value))
            end
        end)
    end

    m:addOverride('xi.zones.' .. lair.zone .. '.npcs.' .. lair.qm .. '.onTrade', function(player, npc, trade)
        if timed then
            player:printToPlayer('[Solo World] The kings keep their own time here. Your item stays with you.')
            return
        end
        return super(player, npc, trade)
    end)
end

for _, lair in ipairs(lairs) do install(lair) end
return m
