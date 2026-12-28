-----------------------------------
-- Local Pankration: the match between two monsters.
--
-- A match runs only beside its trainer. It borrows two of the Colosseum's own idle Pit
-- monsters and gives them back. The row in handheld_pit_matches decides what happens
-- after a restart: booked stays booked, a decided result waits to be collected, and a
-- fight that was cut short does not count.
--
-- Orders, temperament and stances follow XI: Forever Offline (pankration_orders.lua and
-- pankration_match.lua, GPL-3.0).
-----------------------------------
require('modules/module_utils')

local module = Module:new('handheld_pit_arena')
xi.handheldPit = xi.handheldPit or {}
local pit = xi.handheldPit

pit.running = pit.running or {} -- by character ID, until its monsters have left the cage
local running = pit.running

local ORDER_WAIT  = 10   -- seconds between two orders
local LINGER      = 4    -- seconds between the result and the way back to the registrar
local SWING_DELAY = 240  -- an ordinary monster's attack speed; the Pit's own template has none
local STANCE      = 15   -- percent of attack won and defence lost at full aggression
local REGAIN      = 75   -- TP every three seconds. Without it a monster falls before its first special move.
local TRAINING    = 2    -- points that one match can move temperament or aggressiveness
local DISCIPLINE  = 4    -- points learned in a match with at least one order
local FENCE       = 0x5000 -- confrontation numbers above every one the server uses

-- What the speaking tubes carry. temper moves a monster towards wild (+) or tame (-),
-- aggression towards aggressive (+) or defensive (-).
pit.orders =
{
    { text = 'Think, and then think again!',      lean = 'Tame',       temper = -1.0, aggression = 0 },
    { text = 'Watch your opponent, then attack!', lean = 'Tame',       temper = -0.5, aggression = 0 },
    { text = 'Less thinking, more striking!',     lean = 'Wild',       temper = 0.5,  aggression = 0 },
    { text = 'Don\'t think, kill!',               lean = 'Wild',       temper = 1.0,  aggression = 0 },
    { text = 'Guard! Block! Parry! Hold!',        lean = 'Defensive',  temper = 0,    aggression = -1.0 },
    { text = 'Back off a bit!',                   lean = 'Defensive',  temper = 0,    aggression = -0.5 },
    { text = 'Give \'em a little more bite!',     lean = 'Aggressive', temper = 0,    aggression = 0.5 },
    { text = 'Show no mercy!!!',                  lean = 'Aggressive', temper = 0,    aggression = 1.0 },
    { text = 'You\'re on your own!',              own = true },
}

local function round(value)
    return value < 0 and -math.floor(-value + 0.5) or math.floor(value + 0.5)
end

-----------------------------------
-- How a monster fights
-----------------------------------
-- From -1 (extremely tame or defensive) to 1 (extremely wild or aggressive).
local function lean(raw, push)
    local half = pit.MAX_TEMPER / 2
    return pit.clamp((raw - half) / half + push, -1, 1)
end

pit.obeyChance = function(discipline)
    return round(25 + 70 * pit.clamp(discipline, 0, pit.MAX_DISCIPLINE) / pit.MAX_DISCIPLINE)
end

local function setStance(mob, brain, attack)
    if attack == brain.attack then return end
    mob:addMod(xi.mod.ATTP, attack - brain.attack)
    mob:addMod(xi.mod.DEFP, brain.attack - attack)
    brain.attack = attack
end

-- A wild monster spends its TP at once and a tame one saves it to answer the other's
-- spells and moves. Both stop saving when they are nearly beaten.
local function think(mob, brain)
    setStance(mob, brain, round(STANCE * lean(brain.aggressiveness, brain.aggression)))
    if brain.rest > 0 then
        brain.rest = brain.rest - 1
        return
    end
    local tp = mob:getTP()
    if tp < 1000 or mob:getCurrentAction() == xi.action.category.MOBABILITY_USING then return end
    local wildness = lean(brain.temperament, brain.temper)
    local use = tp >= pit.clamp(round(2000 - 1000 * wildness), 1000, 3000) or mob:getHPP() < 25
    if not use and wildness < 0 then
        local other = GetMobByID(brain.other)
        local action = other and other:getCurrentAction()
        use = action == xi.action.category.MAGIC_CASTING or action == xi.action.category.MOBABILITY_USING
    end
    if use then
        mob:useMobAbility()
        brain.rest = 3
    end
end

-----------------------------------
-- The cage
-----------------------------------
local function cageBusy(index)
    for _, match in pairs(running) do
        if match.cage == index then return true end
    end
    return false
end

-- Two of the Pit's own monsters that nobody uses.
local function idlePair(zone)
    local pair = {}
    for _, mob in ipairs(zone:queryEntitiesByName('Pit_Monster')) do
        if not mob:isSpawned() then
            pair[#pair + 1] = mob
            if #pair == 2 then return pair end
        end
    end
end

-- Both monsters share one confrontation number. Nobody else can reach them with an
-- attack, a spell or an area effect, and they reach nobody else.
local function setUp(mob, side, spot, allegiance, fence)
    local species = pit.species(side.poolId)
    mob:setModelId(species.model)
    mob:setModelSize(species.size)
    mob:setHitboxSize(species.hitbox)
    mob:setRoamFlags(xi.roamFlag.SCRIPTED)
    mob:renameEntity(pit.monsterName(side), true)
    mob:setSpawn(spot[1], spot[2], spot[3], spot[4])
    DisallowRespawn(mob:getID(), true)
    mob:spawn()
    mob:setAllegiance(allegiance)
    mob:setMobLevel(side.level) -- The spawn and the level restore the template's values. Everything else follows them.
    mob:setMobMod(xi.mobMod.SKILL_LIST, species.skills)
    for _, mod in ipairs({ 'NO_DROPS', 'NO_AGGRO', 'NO_LINK', 'NO_MOVE' }) do mob:setMobMod(xi.mobMod[mod], 1) end
    mob:setDelay(SWING_DELAY)
    -- Young monsters hit hard for their health. This brings most matches to between one and three minutes.
    mob:setMod(xi.mod.HPP, math.floor(200 - 4.5 * side.level))
    mob:setMod(xi.mod.REGAIN, REGAIN)
    mob:updateHealth()
    mob:setHP(mob:getMaxHP())
    mob:setMobAbilityEnabled(false) -- think() decides when a move is used.
    mob:addStatusEffect(xi.effect.CONFRONTATION, { power = fence, duration = 0, origin = mob, silent = true })
end

-- Returns the two borrowed monsters as they were and frees the cage.
local function clear(match)
    if running[match.owner] ~= match then return end
    running[match.owner] = nil
    for _, brain in ipairs(match.brains) do
        local mob = GetMobByID(brain.mob)
        if mob then
            mob:removeListener('HANDHELD_PIT')
            setStance(mob, brain, 0)
            pit.removeSkills(mob, brain.skills)
            mob:setMod(xi.mod.HPP, 0)
            mob:setMod(xi.mod.REGAIN, 0)
            mob:setMobAbilityEnabled(true)
            mob:setUnkillable(false)
            mob:setMobMod(xi.mobMod.NO_MOVE, 0)
            mob:delStatusEffectSilent(xi.effect.CONFRONTATION)
            if mob:isSpawned() then DespawnMob(brain.mob) end
        end
    end
end

-- In front of the cage's own registrar, facing them.
local function exitOf(player, index)
    local cage = pit.cages[index]
    local npc = player:getZone():queryEntitiesByName(cage.registrar)[1]
    if not npc then return nil end
    local x, z = npc:getXPos(), npc:getZPos()
    local dx, dz = cage.platform[1] - x, cage.platform[3] - z
    local distance = math.max(math.sqrt(dx * dx + dz * dz), 0.01)
    local standX, standZ = x + dx / distance * 2, z + dz / distance * 2
    local angle = math.floor(math.atan2(z - standZ, x - standX) * -(128 / math.pi))
    return { standX, npc:getYPos(), standZ, angle % 256 }
end

local function goBack(player, index)
    local spot = player:getZoneID() == xi.zone.THE_COLOSSEUM and exitOf(player, index)
    if spot then player:setPos(spot[1], spot[2], spot[3], spot[4]) end
end

-----------------------------------
-- The result
-----------------------------------
local results = { win = 'won', loss = 'lost', draw = 'drew' }

-- Saves the result once. What it pays waits at the registrar, so closing the game right
-- after the gong loses nothing.
local function finish(match, outcome, present)
    if match.over then return end
    match.over = true
    local row = match.row
    local paid = pit.matchPay(row.own, row.foe, outcome)
    local trained = outcome ~= 'forfeit' and match.orders > 0
    local result =
    {
        outcome    = outcome,
        exp        = paid,
        jettons    = paid,
        discipline = trained and DISCIPLINE or 0,
        temper     = trained and pit.clamp(round(match.temper), -TRAINING, TRAINING) or 0,
        aggression = trained and pit.clamp(round(match.aggression), -TRAINING, TRAINING) or 0,
    }
    pit.standing(match.owner, row, result)
    local saved = HandheldPitDecide(match.owner, row.id, result)
    local player = present and GetPlayerByID(match.owner)
    if not player then return clear(match) end
    for _, brain in ipairs(match.brains) do
        local mob = GetMobByID(brain.mob)
        if mob and mob:isAlive() then
            mob:setMobMod(xi.mobMod.NO_MOVE, 1)
            mob:setUnkillable(true)
            mob:setAllegiance(xi.allegiance.PLAYER) -- The winner and the loser stop where they stand.
            mob:disengage()
        end
    end
    local cage = pit.cages[match.cage]
    if not saved then
        pit.note(player, 'The result could not be saved. This match does not count.')
    elseif outcome == 'forfeit' then
        pit.note(player, string.format('You gave up. %s wins.', match.foeText))
    else
        pit.note(player, string.format('The gong sounds. %s %s against %s. Collect %d experience and %d jettons from %s.',
            match.name, results[outcome], match.foeText, paid, paid, cage.registrar))
    end
    player:timer(LINGER * 1000, function(p)
        clear(match)
        goBack(p, match.cage)
    end)
end

-- A match that could not be fought to its end counts as nothing at all.
local function interrupt(match, why)
    if match.over then return end
    match.over = true
    HandheldPitVoid(match.owner, match.row.id)
    local player = why and GetPlayerByID(match.owner)
    if player then
        pit.note(player, why)
        goBack(player, match.cage)
    end
    clear(match)
end

-- handheld_pit.cpp calls this when a character leaves the Colosseum. Walking out gives
-- the match away. A lost connection or a closed game does not.
pit.left = function(player, walked)
    local match = running[player:getID()]
    if not match then return end
    if match.over then
        clear(match)
    elseif walked then
        finish(match, 'forfeit', false)
    else
        interrupt(match)
    end
end

-- A fight in the database without one in the cage was cut short by a crash or restart.
pit.match = function(player)
    local row = HandheldPitMatch(player:getID())
    if row and row.state == 'running' and not running[player:getID()] then
        HandheldPitVoid(player:getID(), row.id)
        pit.note(player, 'Your last match was interrupted. It does not count, and you can sign up again.')
        return nil
    end
    return row
end

xi.handheldSolo = xi.handheldSolo or {}
xi.handheldSolo.ruleListeners = xi.handheldSolo.ruleListeners or {}
xi.handheldSolo.ruleListeners.pankration = function(value)
    if value ~= 0 then return end
    for _, match in pairs(running) do interrupt(match, 'The Pit has closed. This match does not count.') end
end

-----------------------------------
-- The fight
-----------------------------------
local function startFight(match)
    match.began = GetSystemTime()
    local ally, foe = GetMobByID(match.brains[1].mob), GetMobByID(match.brains[2].mob)
    for _, brain in ipairs(match.brains) do
        local mob = GetMobByID(brain.mob)
        mob:setMobMod(xi.mobMod.NO_MOVE, 0)
        local function loop(self)
            if match.over or not self:isAlive() then return end
            think(self, brain)
            self:timer(1000, loop)
        end
        mob:timer(1000, loop)
    end
    ally:addEnmity(foe, 1, 1)
    foe:addEnmity(ally, 1, 1)
    ally:timer((pit.ROUND - pit.WARNING) * 1000, function()
        local player = GetPlayerByID(match.owner)
        if player and not match.over then pit.note(player, 'One minute to the gong.') end
    end)
    ally:timer(pit.ROUND * 1000, function()
        if match.over then return end
        local mine, theirs = ally:getHPP(), foe:getHPP()
        finish(match, mine > theirs and 'win' or mine < theirs and 'loss' or 'draw', true)
    end)
end

-- Brings a booked match into its cage. Returns false and a reason if it cannot start.
pit.start = function(player, row)
    local owner = player:getID()
    if running[owner] then return false, 'Your last match is still being cleared away.' end
    if player:getZoneID() ~= xi.zone.THE_COLOSSEUM then return false, 'Come to the Pit first.' end
    if cageBusy(row.cage) then return false, 'Another match is on in this cage. Ask again after its gong.' end
    local pair = idlePair(player:getZone())
    local foe = pit.opponent(row)
    if not pair or not pit.species(foe.poolId) or not pit.species(row.monster.poolId) then return false, 'The cage is not ready. Ask again in a moment.' end
    local answer = HandheldPitStart(player, row.id)
    if answer == 'monster' then return false, string.format('Bring %s, the monster you signed up, or cancel the match.', pit.monsterName(row.monster)) end
    if answer ~= 'started' then return false, 'This match could not be started. Ask again in a moment.' end

    local cage, fence = pit.cages[row.cage], FENCE + row.cage
    local mine = row.monster
    mine.level = row.own
    setUp(pair[1], mine, cage.ally, xi.allegiance.PLAYER, fence)
    setUp(pair[2], foe, cage.foe, xi.allegiance.MOB, fence)
    local match =
    {
        owner = owner, row = row, cage = row.cage, name = pit.monsterName(mine),
        foeText = string.format('%s\'s %s', foe.trainer, pit.monsterName(foe)), orders = 0, temper = 0, aggression = 0, discipline = mine.discipline, ready = true,
    }
    local function brain(mob, other, side)
        return { mob = mob:getID(), other = other:getID(), temperament = side.temperament, aggressiveness = side.aggressiveness, temper = 0, aggression = 0, attack = 0, rest = 0,
            skills = pit.applySkills(mob, side.feralSkills, pit.COUNTDOWN + pit.ROUND + 10) }
    end
    match.brains = { brain(pair[1], pair[2], mine), brain(pair[2], pair[1], foe) }
    running[owner] = match
    for index, mob in ipairs(pair) do
        mob:addListener('DEATH', 'HANDHELD_PIT', function() finish(match, index == 1 and 'loss' or 'win', true) end)
    end

    local spot = cage.platform
    player:setPos(spot[1], spot[2], spot[3], spot[4])
    pit.note(player, string.format('%s (level %d) against %s (level %d). Three minutes. Give orders at a speaking tube or with !pit.', match.name, row.own, match.foeText, row.foe))
    for _, left in ipairs({ 10, 5, 3, 2, 1 }) do
        pair[1]:timer((pit.COUNTDOWN - left) * 1000, function()
            local watching = GetPlayerByID(owner)
            if watching and not match.over then pit.note(watching, left == 10 and 'The match begins in 10 seconds.' or left .. '...') end
        end)
    end
    pair[1]:timer(pit.COUNTDOWN * 1000, function()
        if match.over then return end
        local watching = GetPlayerByID(owner)
        if watching then pit.note(watching, 'Fight!') end
        startFight(match)
    end)
    return true
end

-----------------------------------
-- Orders
-----------------------------------
pit.order = function(player, number)
    local match, order = running[player:getID()], pit.orders[number]
    if not match or match.over then return pit.note(player, 'You have no match to give orders in.') end
    if not order then return pit.note(player, 'Choose an order from 1 to 9.') end
    if not match.began then return pit.note(player, 'Wait for the match to begin.') end
    if not match.ready then return pit.note(player, match.name .. ' is still taking in your last order.') end
    match.ready = false
    match.orders = match.orders + 1
    local brain = match.brains[1]
    GetMobByID(brain.mob):timer(ORDER_WAIT * 1000, function() match.ready = true end)
    player:printToPlayer(order.text, xi.msg.channel.SAY, player:getName())
    if math.randomInt(1, 100) > pit.obeyChance(match.discipline) then return pit.note(player, match.name .. ' ignores your order.') end
    if order.own then
        brain.temper, brain.aggression = 0, 0
        return pit.note(player, match.name .. ' fights its own way.')
    end
    if order.temper ~= 0 then brain.temper, match.temper = order.temper, match.temper + order.temper end
    if order.aggression ~= 0 then brain.aggression, match.aggression = order.aggression, match.aggression + order.aggression end
    pit.note(player, match.name .. ' heeds your order.')
end

-- Name, health and time left, as a menu title.
pit.status = function(match)
    local function health(brain)
        local mob = GetMobByID(brain.mob)
        return mob and mob:isAlive() and mob:getHPP() or 0
    end
    local left = match.began and math.max(pit.ROUND - (GetSystemTime() - match.began), 0) or pit.ROUND
    return string.format('%s %d%%, foe %d%%, %d:%02d', match.name, health(match.brains[1]), health(match.brains[2]), math.floor(left / 60), left % 60)
end

pit.ordersMenu = function(player)
    local match = running[player:getID()]
    if not match or match.over then return pit.note(player, 'The speaking tube carries your orders to your monster during a match.') end
    local options = {}
    for _, wanted in ipairs({ 'Tame', 'Wild', 'Defensive', 'Aggressive' }) do
        options[#options + 1] = { wanted, function(p)
            local list = {}
            for number, order in ipairs(pit.orders) do
                if order.lean == wanted then list[#list + 1] = { order.text, function(q) pit.order(q, number) end } end
            end
            list[#list + 1] = { 'Back', function(q) pit.ordersMenu(q) end }
            pit.menu(p, wanted .. ' orders', list)
        end }
    end
    options[#options + 1] = { pit.orders[#pit.orders].text, function(p) pit.order(p, #pit.orders) end }
    options[#options + 1] = { 'Give up', function(p)
        pit.menu(p, 'Give this match away? It pays nothing.', {
            { 'Keep fighting', function(q) pit.ordersMenu(q) end },
            { 'Give up', function(q)
                local current = running[q:getID()]
                if current and not current.over then finish(current, 'forfeit', true) end
            end },
        })
    end }
    pit.menu(player, pit.status(match), options)
end

module:addOverride('xi.zones.The_Colosseum.npcs.Speaking_Tubes.onTrigger', function(player, npc)
    if pit.open(player, npc) then pit.ordersMenu(player) end
end)

return module
