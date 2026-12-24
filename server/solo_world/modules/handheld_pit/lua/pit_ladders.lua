-----------------------------------
-- Local Pankration: ladders, the weekly competition and prize money.
--
-- Every opponent is a fixed local trainer from pit_trainers.lua. Nothing is simulated
-- between visits: the rivals' weekly scores are a formula of the week's number, and a
-- finished week is settled the next time its trainer talks to a registrar.
-----------------------------------
require('modules/module_utils')

xi.handheldPit = xi.handheldPit or {}
local pit = xi.handheldPit

-- A ladder admits monsters from its lowest level up. Stronger ones fight at its highest
-- level, so nobody outgrows a ladder that is still unfinished. purse is paid once for
-- each trainer passed and crown once for the last one.
pit.ladders =
{
    { name = 'Novice',   low = 1,  high = 15, purse = 20,  crown = 500,   title = xi.title.ANIMAL_TRAINER },
    { name = 'Veteran',  low = 15, high = 30, purse = 40,  crown = 1500,  title = xi.title.MASTER_TAMER },
    { name = 'Master',   low = 30, high = 45, purse = 60,  crown = 3000,  title = xi.title.MASTER_BRAWLER },
    { name = 'Champion', low = 45, high = 50, purse = 150, crown = 10000, title = xi.title.CHAMPION_OF_AHT_URHGAN },
}

-- The first ten matches of a week count, so more playing time is not an advantage.
pit.WEEK_MATCHES = 10
local RIVALS    = 9
local placePay  = { 1000, 600, 400, 250, 250, 100, 100, 100, 100, 50 }

-----------------------------------
-- Opponents
-----------------------------------
-- The first trainer of a ladder stands at its bottom.
pit.trainerLevel = function(ladder, trainer)
    local bracket, count = pit.ladders[ladder], #pit.trainers[ladder]
    return math.floor(bracket.low + (bracket.high - bracket.low) * trainer / count + 0.5)
end

-- The trainer and monster of a saved match. A practice match uses a trainer of the
-- cage's own ladder and brings that monster to the agreed level.
pit.opponent = function(row)
    local entry = pit.trainers[row.ladder > 0 and row.ladder or row.cage][row.trainer]
    local skills = {}
    for slot = 1, pit.FERAL_SLOTS do skills[slot] = { skillId = 0, level = 0 } end
    for index, name in ipairs(entry.skills) do skills[index] = { skillId = xi.pankration.feralSkill[name], level = math.min(row.foe, pit.SKILL_CAP) } end
    return { trainer = entry.trainer, poolId = entry.pool, level = row.foe, nameFirst = entry.name[1], nameLast = entry.name[2],
        temperament = entry.temperament, aggressiveness = entry.aggressiveness, feralSkills = skills }
end

-- The next trainer on the ladder, or nil at the top.
pit.nextTrainer = function(records, ladder)
    local beaten = records[ladder] and records[ladder].beaten or 0
    return beaten < #pit.trainers[ladder] and beaten + 1 or nil, beaten
end

-----------------------------------
-- The weekly competition
-----------------------------------
local function hash(a, b)
    local value = (a * 7919 + b * 104729 + 12289) % 1000003
    return (value * 48271 + b * 31) % 1000003
end

-- Nine rivals with their final scores for a week, best first. Always the same for the
-- same week, so nothing about them is saved.
local function rivals(week)
    local pool, list = {}, {}
    for _, ladder in ipairs(pit.trainers) do
        for _, entry in ipairs(ladder) do pool[#pool + 1] = entry.trainer end
    end
    for index = 1, RIVALS do
        local pick = hash(week, index) % #pool + 1
        list[index] = { name = table.remove(pool, pick), total = 126 - 11 * index + hash(index, week) % 10 }
    end
    table.sort(list, function(a, b) return a.total > b.total or a.total == b.total and a.name < b.name end)
    return list
end

-- A win against a stronger monster is worth up to five points more.
pit.weekPoints = function(outcome, own, foe)
    if outcome == 'win' then return 10 + pit.clamp(foe - own, 0, 5) end
    return outcome == 'draw' and 4 or outcome == 'loss' and 1 or 0
end

local function placeOf(week, points)
    local place = 1
    for _, rival in ipairs(rivals(week)) do
        if rival.total > points then place = place + 1 end
    end
    return place
end

-- This week's table so far. The rivals earn an even part of their score every day.
pit.weekTable = function(player)
    local now, week = GetSystemTime(), pit.week()
    local day = math.floor((now - 345600) / 86400) % 7 + 1
    local mine = HandheldPitWeek(player:getID(), week)
    local list = { { name = player:getName(), points = mine.points } }
    for _, rival in ipairs(rivals(week)) do list[#list + 1] = { name = rival.name, points = math.floor(rival.total * day / 7) } end
    table.sort(list, function(a, b) return a.points > b.points or a.points == b.points and a.name < b.name end)
    return list, mine
end

-- Settles finished weeks, at most twelve per visit. A week without a match has no row
-- and pays nothing, however many of them have passed.
pit.settle = function(player)
    local owner = player:getID()
    for _, row in ipairs(HandheldPitOpenWeeks(owner, pit.week())) do
        local place = placeOf(row.week, row.points)
        if HandheldPitSettle(owner, row.week, place, placePay[place]) then
            pit.note(player, string.format('An earlier week is settled: place %d of %d with %d points. Prize: %d jettons.', place, RIVALS + 1, row.points, placePay[place]))
        end
    end
end

-----------------------------------
-- What a result changes
-----------------------------------
-- Adds the standings to a result. The native side saves all of it in one transaction.
pit.standing = function(owner, row, result)
    result.week = pit.week()
    result.points = pit.weekPoints(result.outcome, row.own, row.foe)
    if row.ladder == 0 or result.outcome ~= 'win' then return end
    local nextUp = pit.nextTrainer(HandheldPitRecords(owner), row.ladder)
    if row.trainer ~= nextUp then return end -- A rematch moves nobody.
    local ladder = pit.ladders[row.ladder]
    local last = row.trainer == #pit.trainers[row.ladder]
    result.beaten = row.trainer
    result.source = row.ladder .. '.' .. row.trainer
    result.reward = ladder.purse + (last and ladder.crown or 0)
    result.title = last and ladder.title or 0
end

-- Pays every prize that waits. Returns a line for the player, or nil.
pit.collectPrizes = function(player)
    local prizes = HandheldPitClaim(player)
    if not prizes then return nil end
    for _, title in ipairs(prizes.titles) do player:addTitle(title) end
    return string.format('Prize money: %d jettons.%s', prizes.jettons, #prizes.titles > 0 and ' You also have a new title.' or '')
end

-- Total wins decide what Zandjarl offers.
pit.wins = function(player)
    local total = 0
    for _, record in pairs(HandheldPitRecords(player:getID())) do total = total + record.wins end
    return total
end
