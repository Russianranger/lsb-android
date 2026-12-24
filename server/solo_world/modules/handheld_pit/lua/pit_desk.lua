-----------------------------------
-- Local Pankration: registrars, cage officials and the !pit command.
-----------------------------------
require('modules/module_utils')

local module = Module:new('handheld_pit_desk')
xi.handheldPit = xi.handheldPit or {}
local pit = xi.handheldPit

-- Saves a booking. The reflector stays with its owner and is compared at the gong.
local function book(player, npc, index, ladder, trainer, own, foe)
    local answer = HandheldPitBook(player, ladder, index, trainer, own, foe)
    if answer == 'booked' then
        local row = HandheldPitMatch(player:getID())
        local opponent = pit.opponent(row)
        pit.say(player, npc, string.format('%s (level %d) will meet %s\'s %s (level %d).', pit.monsterName(row.monster), own, opponent.trainer, pit.monsterName(opponent), foe))
        pit.menu(player, 'Your match is booked.', {
            { 'To the platform', function(p)
                local booked = pit.match(p)
                local ok, why = booked and booked.state == 'booked' and pit.start(p, booked)
                if not ok and why then pit.say(p, npc, why) end
            end },
            { 'Not yet', function(p) pit.say(p, npc, string.format('Talk to me or to %s when you are ready.', string.gsub(pit.cages[index].official, '_', ' '))) end },
        })
    elseif answer == 'open' then
        pit.say(player, npc, 'You already have a match.')
    elseif answer == 'monster' then
        pit.say(player, npc, 'Carry your official soul reflector in your inventory.')
    else
        pit.say(player, npc, 'I could not write that down. Please ask again.')
    end
end

-- The carried monster if it may fight here, or nil after telling the player why not.
local function contender(player, npc)
    local _, monster = pit.carried(player)
    if not monster then
        pit.say(player, npc, 'Carry an official soul reflector with a monster in it, and I will sign you up.')
    elseif not pit.species(monster.poolId) then
        pit.say(player, npc, 'The cage cannot show this monster. It cannot fight here.')
    else
        return monster
    end
end

local function ladderMatch(player, npc, index)
    local monster = contender(player, npc)
    if not monster then return end
    local ladder = pit.ladders[index]
    if monster.level < ladder.low then
        return pit.say(player, npc, string.format('The %s ladder starts at level %d. %s is at level %d.', ladder.name, ladder.low, pit.monsterName(monster), monster.level))
    end
    local own = math.min(monster.level, ladder.high)
    local nextUp, beaten = pit.nextTrainer(HandheldPitRecords(player:getID()), index)
    local options = {}
    local function add(label, trainer)
        options[#options + 1] = { label, function(p) book(p, npc, index, index, trainer, own, pit.trainerLevel(index, trainer)) end }
    end
    if nextUp then add(string.format('%s, level %d', pit.trainers[index][nextUp].trainer, pit.trainerLevel(index, nextUp)), nextUp) end
    if beaten > 0 then add('Rematch: ' .. pit.trainers[index][beaten].trainer, beaten) end
    options[#options + 1] = { 'Never mind', function() end }
    if own < monster.level then pit.say(player, npc, string.format('%s fights at level %d on this ladder.', pit.monsterName(monster), own)) end
    pit.menu(player, nextUp and string.format('%s ladder: %d of %d passed', ladder.name, beaten, #pit.trainers[index]) or ladder.name .. ' ladder: you lead it', options)
end

local function practice(player, npc, index)
    local monster = contender(player, npc)
    if not monster then return end
    local record = HandheldPitRecords(player:getID())[0]
    local count = #pit.trainers[index]
    local trainer = (record and record.wins + record.draws + record.losses or 0) % count + 1
    local options = {}
    for _, choice in ipairs({ { 'Even match', 0 }, { 'Stronger opponent', 3 }, { 'Weaker opponent', -3 } }) do
        local foe = pit.clamp(monster.level + choice[2], 1, pit.LEVEL_CAP)
        options[#options + 1] = { string.format('%s (%d)', choice[1], foe), function(p) book(p, npc, index, 0, trainer, monster.level, foe) end }
    end
    options[#options + 1] = { 'Never mind', function() end }
    pit.menu(player, string.format('Practice for %s, level %d', pit.monsterName(monster), monster.level), options)
end

local function standings(player, npc)
    local records = HandheldPitRecords(player:getID())
    for index, ladder in ipairs(pit.ladders) do
        local record = records[index]
        local nextUp, beaten = pit.nextTrainer(records, index)
        pit.say(player, npc, string.format('%s (level %d to %d): %d of %d passed%s%s', ladder.name, ladder.low, ladder.high, beaten, #pit.trainers[index],
            nextUp and ', next ' .. pit.trainers[index][nextUp].trainer or ', complete', record and string.format('. %d won, %d drawn, %d lost.', record.wins, record.draws, record.losses) or '.'))
    end
    local free = records[0]
    if free then pit.say(player, npc, string.format('Practice: %d won, %d drawn, %d lost.', free.wins, free.draws, free.losses)) end
end

local function weekly(player, npc)
    local list, mine = pit.weekTable(player)
    for place, row in ipairs(list) do
        if place <= 3 or row.name == player:getName() then pit.say(player, npc, string.format('%d. %s, %d points', place, row.name, row.points)) end
    end
    pit.say(player, npc, string.format('%d of your %d matches count so far. The week ends on Monday at 00:00 UTC.', math.min(mine.matches, pit.WEEK_MATCHES), pit.WEEK_MATCHES))
end

-----------------------------------
-- Collecting a result
-----------------------------------
local function pay(player, npc, row, withoutMonster)
    local after, grown = pit.afterMatch(row.monster, row)
    local answer = HandheldPitCollect(player, row.id, not withoutMonster and after or nil)
    if answer == 'monster' then
        return pit.menu(player, string.format('%s is not with you.', pit.monsterName(row.monster)), {
            { 'I will bring it', function() end },
            { 'Only the jettons', function(p)
                local current = pit.match(p)
                if current and current.id == row.id then pay(p, npc, current, true) end
            end },
        })
    elseif answer ~= 'paid' then
        return pit.say(player, npc, 'I could not pay you. Nothing was lost. Please ask again.')
    end
    if withoutMonster then
        pit.say(player, npc, string.format('Here are your %d jettons.', row.jettons))
    else
        local name = pit.monsterName(row.monster)
        pit.say(player, npc, string.format('%s gains %d experience, and here are %d jettons.%s', name, row.exp, row.jettons,
            after.level > row.monster.level and string.format(' It is now level %d.', after.level) or ''))
        local learned = {}
        if after.discipline ~= row.monster.discipline then learned[#learned + 1] = 'discipline' end
        if after.temperament ~= row.monster.temperament then learned[#learned + 1] = after.temperament > row.monster.temperament and 'a wilder temper' or 'a tamer temper' end
        if after.aggressiveness ~= row.monster.aggressiveness then learned[#learned + 1] = after.aggressiveness > row.monster.aggressiveness and 'a fiercer stance' or 'a safer stance' end
        if #learned > 0 then pit.note(player, string.format('Your orders taught %s %s.', name, table.concat(learned, ' and '))) end
        if grown > 0 then pit.note(player, string.format('%d feral skill%s gained a level.', grown, grown == 1 and '' or 's')) end
    end
    if row.ladder > 0 and row.outcome == 'win' then
        local nextUp, beaten = pit.nextTrainer(HandheldPitRecords(player:getID()), row.ladder)
        if beaten == row.trainer then
            pit.note(player, nextUp and string.format('%s ladder: %d of %d passed. Next is %s.', pit.ladders[row.ladder].name, beaten, #pit.trainers[row.ladder], pit.trainers[row.ladder][nextUp].trainer) or
                string.format('You lead the %s ladder!', pit.ladders[row.ladder].name))
        end
    end
    local prize = pit.collectPrizes(player)
    if prize then pit.note(player, prize) end
end

local function desk(player, npc, index)
    if not pit.open(player, npc) then return end
    pit.settle(player)
    local row = pit.match(player)
    if row and row.state == 'decided' then return pay(player, npc, row) end
    local prize = pit.collectPrizes(player)
    if prize then pit.say(player, npc, prize) end
    if row and row.state == 'running' then return pit.say(player, npc, 'Your match is under way. Back to the platform with you!') end
    if row then
        local cage = pit.cages[row.cage]
        local options = {}
        if row.cage == index then
            options[1] = { 'To the platform', function(p)
                local booked = pit.match(p)
                local ok, why = booked and booked.state == 'booked' and pit.start(p, booked)
                if not ok and why then pit.say(p, npc, why) end
            end }
        end
        options[#options + 1] = { 'Cancel the match', function(p)
            local booked = pit.match(p)
            if booked and booked.state == 'booked' and HandheldPitVoid(p:getID(), booked.id) then pit.say(p, npc, 'It is cancelled. It costs you nothing.') end
        end }
        options[#options + 1] = { 'Keep it', function() end }
        return pit.menu(player, string.format('You have a match in the %s cage.', cage.name), options)
    end
    pit.menu(player, string.format('%s cage', pit.cages[index].name), {
        { pit.ladders[index].name .. ' ladder', function(p) ladderMatch(p, npc, index) end },
        { 'Practice match', function(p) practice(p, npc, index) end },
        { 'Standings', function(p) standings(p, npc) end },
        { 'This week', function(p) weekly(p, npc) end },
        { 'My monster', function(p)
            local _, monster = pit.carried(p)
            if not monster then return pit.say(p, npc, 'You carry no official soul reflector.') end
            for _, line in ipairs(pit.describe(monster)) do pit.say(p, npc, line) end
        end },
        { 'Never mind', function() end },
    })
end

for index, cage in ipairs(pit.cages) do
    module:addOverride('xi.zones.The_Colosseum.npcs.' .. cage.registrar .. '.onTrigger', function(player, npc) desk(player, npc, index) end)
    -- Handing over the reflector was the retail way to sign up. It is only shown here.
    module:addOverride('xi.zones.The_Colosseum.npcs.' .. cage.registrar .. '.onTrade', function(player, npc, trade)
        if trade:getItemCount() == 1 and trade:hasItemQty(xi.item.OFFICIAL_SOUL_REFLECTOR, 1) then
            desk(player, npc, index)
        elseif pit.open(player, npc) then
            pit.say(player, npc, 'Only an official soul reflector, please.')
        end
    end)

    module:addOverride('xi.zones.The_Colosseum.npcs.' .. cage.official .. '.onTrigger', function(player, npc)
        if not pit.open(player, npc) then return end
        local row = pit.match(player)
        local registrar = string.gsub(cage.registrar, '_', ' ')
        if not row or row.state == 'decided' then
            pit.say(player, npc, string.format(row and 'Collect your result from %s first.' or 'Sign up with %s, and I will take you to the platform.', registrar))
        elseif row.cage ~= index then
            pit.say(player, npc, string.format('Your match is in the %s cage. %s will take you there.', pit.cages[row.cage].name, string.gsub(pit.cages[row.cage].official, '_', ' ')))
        elseif row.state == 'running' then
            pit.say(player, npc, 'Your match is under way. Back to the platform with you!')
        else
            local ok, why = pit.start(player, row)
            if not ok then pit.say(player, npc, why) end
        end
    end)
end

-----------------------------------
-- !pit: the same from anywhere, and orders that fit in a macro
-----------------------------------
local function command(player, action, value)
    action = string.lower(action or '')
    if not pit.enabled() then return pit.note(player, 'The Pit is closed. Your monsters, jettons and standings are kept.') end
    local match = pit.running[player:getID()]
    if action == 'order' then return pit.order(player, tonumber(value)) end
    if match and not match.over then return pit.ordersMenu(player) end
    if action == 'orders' then
        for number, order in ipairs(pit.orders) do pit.note(player, string.format('%d. %s%s', number, order.text, order.lean and ' (' .. string.lower(order.lean) .. ')' or '')) end
        return
    end
    local row = pit.match(player)
    if row then
        local cage = pit.cages[row.cage]
        pit.note(player, row.state == 'booked' and string.format('%s is signed up in the %s cage. See %s.', pit.monsterName(row.monster), cage.name, cage.registrar) or
            string.format('%s has a result to collect from %s: %d experience and %d jettons.', pit.monsterName(row.monster), cage.registrar, row.exp, row.jettons))
    end
    local _, monster = pit.carried(player)
    if monster then
        for _, line in ipairs(pit.describe(monster)) do pit.note(player, line) end
    end
    pit.note(player, string.format('You have %d jettons. During a match, !pit opens the orders and !pit order 1 to 9 gives one. !pit orders lists them.', player:getCurrency('jetton')))
end
xi.module.registerCommand('pit', { cmdprops = { permission = 0, parameters = 'ss' }, onTrigger = command })

return module
