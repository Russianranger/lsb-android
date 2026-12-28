-- Orcish Overlord, Diamond Quadav and Yagudo Avatar hold the place of their kings.
-- The stock server rolls a new 21 to 24 hour wait whenever it starts, so a world
-- that closes every evening would never see them. The stock scripts still decide
-- when a king replaces its placeholder. This keeps that choice and its time.
require('modules/module_utils')
local m = Module:new('handheld_beastmen_kings')
xi.handheldSolo = xi.handheldSolo or {}
local solo = xi.handheldSolo

local longest = 86400
local pairsOfKings =
{
    { zone = 'Monastic_Cavern', id = 'ORCISH_OVERLORD', names = { 'Orcish_Overlord', 'Overlord_Bakgodek' }, kills = 'Overlord_Bakgodek' },
    { zone = 'Qulun_Dome', id = 'DIAMOND_QUADAV', names = { 'Diamond_Quadav', 'ZaDha_Adamantking' }, kills = 'Za_Dha_Adamantking' },
    { zone = 'Castle_Oztroja', id = 'YAGUDO_AVATAR', names = { 'Yagudo_Avatar', 'Tzee_Xicu_the_Manifest' }, kills = 'Tzee_Xicu_the_Manifest' },
}
solo.beastmenKings = pairsOfKings

-- One signed number holds both facts: negative means the king is next. A value
-- of 1 or -1 means that member of the pair is standing right now.
local function install(entry)
    local key = '[HHNM]' .. entry.names[1]
    local members, ready

    local function schedule(choice, due)
        SetServerVariable(key, choice == 1 and due or -due)
        for i = 1, 2 do
            DisallowRespawn(members[i]:getID(), i ~= choice)
            if i ~= choice then members[i]:setRespawnTime(0) end
        end
        members[choice]:setRespawnTime(solo.nmRemaining(due, longest))
        DisallowRespawn(members[choice]:getID(), false)
    end

    m:addOverride('xi.zones.' .. entry.zone .. '.Zone.onInitialize', function(zone)
        ready = false
        super(zone)
        local first = zones[zone:getID()].mob[entry.id]
        members = { GetMobByID(first), GetMobByID(first + 1) }
        local value = GetServerVariable(key)
        local choice, due = value >= 0 and 1 or 2, math.abs(value)
        if due == 0 then
            choice, due = 1, GetSystemTime() + solo.nmWait(GetMobRespawnTime(first))
        end
        schedule(choice, due)
        ready = true
    end)

    for i, name in ipairs(entry.names) do
        local path = 'xi.zones.' .. entry.zone .. '.mobs.' .. name .. '.'
        local function ours(mob)
            return ready and mob:getID() == members[i]:getID()
        end

        m:addOverride(path .. 'onMobSpawn', function(mob)
            super(mob)
            if ours(mob) then SetServerVariable(key, i == 1 and 1 or -1) end
        end)

        m:addOverride(path .. 'onMobInitialize', function(mob)
            super(mob)
            mob:addListener('DEATH', 'HH_KING_DEATH', function(dead)
                if not ours(dead) then return end
                -- Power can be lost before the stock despawn makes its choice.
                -- The placeholder is the safe answer. A fallen king also starts
                -- the same rest period and count that its own script would write.
                if i == 2 then
                    SetServerVariable('[POP]' .. entry.kills, GetSystemTime() + 259200)
                    SetServerVariable('[PH]' .. entry.kills, 0)
                end
                SetServerVariable(key, GetSystemTime() + solo.nmWait(math.randomInt(75600, 86400)))
            end)
        end)

        m:addOverride(path .. 'onMobDespawn', function(mob)
            if not ours(mob) then return super(mob) end
            members[1]:setRespawnTime(0)
            members[2]:setRespawnTime(0)
            super(mob)
            local choice = GetMobRespawnTime(members[2]:getID()) > 0 and 2 or 1
            schedule(choice, GetSystemTime() + solo.nmWait(GetMobRespawnTime(members[choice]:getID())))
        end)
    end
end

for _, entry in ipairs(pairsOfKings) do install(entry) end
return m
