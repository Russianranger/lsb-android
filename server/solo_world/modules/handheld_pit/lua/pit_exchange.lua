-----------------------------------
-- Local Pankration: Zandjarl's prizes and services.
--
-- His stock exchange is untouched. XI: Forever Offline's prize rings need items and
-- icons that the player's client does not have. These prizes are existing items with
-- working effects, and one timed course in place of its combat and magic rings.
-----------------------------------
require('modules/module_utils')

local module = Module:new('handheld_pit_exchange')
xi.handheldPit = xi.handheldPit or {}
local pit = xi.handheldPit

-- wins: matches won before he offers it. charges: what a recharge restores.
pit.prizes =
{
    { name = 'Chariot Band',    item = xi.item.CHARIOT_BAND,   price = 1000, wins = 3,  charges = 7, recharge = 500,  note = '+75% experience, up to 10,000 per charge' },
    { name = 'Empress Band',    item = xi.item.EMPRESS_BAND,   price = 1500, wins = 10, charges = 7, recharge = 750,  note = '+50% experience, up to 15,000 per charge' },
    { name = 'Emperor Band',    item = xi.item.EMPEROR_BAND,   price = 2000, wins = 25, charges = 3, recharge = 1000, note = '+50% experience, up to 30,000 per charge' },
    { name = 'Shaper\'s Shawl', item = xi.item.SHAPERS_SHAWL,  price = 3000, wins = 15, note = 'crafting skill rises more often while worn' },
    { name = 'Pelican Ring',    item = xi.item.PELICAN_RING,   price = 1500, wins = 5,  charges = 180, recharge = 500, note = 'fishing skill rises more often after use' },
}

-- The course replaces the skill rings: faster combat and magic skill gains for an hour.
pit.course = { price = 300, wins = 5, percent = 100, minutes = 60, wait = 20 * 3600 }

local function jettons(player) return string.format('%d jettons', player:getCurrency('jetton')) end

local function offered(player, npc, prize)
    local wins = pit.wins(player)
    if wins >= prize.wins then return true end
    pit.say(player, npc, string.format('Come back with %d wins in the Pit. You have %d.', prize.wins, wins))
    return false
end

local function reply(player, npc, answer, price, done)
    if answer == 'done' then return pit.say(player, npc, done) end
    pit.say(player, npc, answer == 'jettons' and string.format('That costs %d, and you have %s.', price, jettons(player)) or
        answer == 'bag' and 'Your bags are full. Make room first.' or 'That did not work. You paid nothing. Please ask again.')
end

local function prizeMenu(player, npc, prize)
    if not offered(player, npc, prize) then return end
    local held = player:findItem(prize.item)
    if held and not prize.recharge then return pit.say(player, npc, string.format('You already have a %s.', prize.name)) end
    if held then
        return pit.menu(player, string.format('Recharge %s for %d?', prize.name, prize.recharge), {
            { 'Recharge it', function(p)
                local answer = HandheldPitPay(p, prize.recharge, { recharge = prize.item, charges = prize.charges })
                if answer == 'full' then return pit.say(p, npc, 'It still has every charge.') end
                if answer == 'missing' then return pit.say(p, npc, 'Carry it in your inventory and take it off first.') end
                reply(p, npc, answer, prize.recharge, string.format('It holds %d charges again. You have %s left.', prize.charges, jettons(p)))
            end },
            { 'Never mind', function() end },
        })
    end
    pit.say(player, npc, string.format('%s: %s.', prize.name, prize.note))
    pit.menu(player, string.format('%s for %d jettons?', prize.name, prize.price), {
        { 'Buy it', function(p)
            local answer = HandheldPitPay(p, prize.price, { item = prize.item })
            if answer == 'done' then p:messageSpecial(zones[xi.zone.THE_COLOSSEUM].text.ITEM_OBTAINED, prize.item) end
            reply(p, npc, answer, prize.price, string.format('It is yours. You have %s left.', jettons(p)))
        end },
        { 'Never mind', function() end },
    })
end

local function prizes(player, npc)
    local options = {}
    for _, prize in ipairs(pit.prizes) do options[#options + 1] = { prize.name, function(p) prizeMenu(p, npc, prize) end } end
    options[#options + 1] = { 'Never mind', function() end }
    pit.menu(player, 'Prizes. You have ' .. jettons(player) .. '.', options)
end

local function course(player, npc)
    local offer = pit.course
    if not offered(player, npc, offer) then return end
    local ready = HandheldPitServices(player:getID()).course or 0
    local now = GetSystemTime()
    if ready > now then return pit.say(player, npc, string.format('You have trained enough for now. Come back in %d hours.', math.ceil((ready - now) / 3600))) end
    if player:hasStatusEffect(xi.effect.PROWESS_SKILL_RATE) then return pit.say(player, npc, 'Your last course still has an effect.') end
    pit.say(player, npc, 'For an hour after my course, your combat and magic skills rise twice as fast.')
    pit.menu(player, string.format('Course for %d jettons?', offer.price), {
        { 'Take the course', function(p)
            local answer = HandheldPitPay(p, offer.price, { service = 'course', value = GetSystemTime() + offer.wait })
            if answer == 'done' then p:addStatusEffect(xi.effect.PROWESS_SKILL_RATE, { power = offer.percent, subPower = 1, duration = offer.minutes * 60, origin = p }) end
            reply(p, npc, answer, offer.price, 'Go and use it well. The next course is possible in 20 hours.')
        end },
        { 'Never mind', function() end },
    })
end

local function services(player, npc)
    local _, monster = pit.carried(player)
    local function change(label, price, values, done)
        return { label, function(p)
            local row = pit.match(p)
            if row then return pit.say(p, npc, 'Finish or cancel your match first.') end
            if not pit.carried(p) then return pit.say(p, npc, 'Carry the official soul reflector of that monster.') end
            reply(p, npc, HandheldPitPay(p, price, values), price, done)
        end }
    end
    local options = {}
    if monster then
        options[#options + 1] = change('Calm its temper (500)', 500, { monster = { temperament = 7, aggressiveness = 7 } }, 'Its temper is back in the middle.')
        options[#options + 1] = change('Forget discipline (500)', 500, { monster = { discipline = 0 } }, 'It has forgotten every lesson.')
    end
    if not HandheldPitServices(player:getID()).slot then
        options[#options + 1] = { 'Extra skill slot (5000)', function(p)
            if HandheldPitServices(p:getID()).slot then return end
            reply(p, npc, HandheldPitPay(p, 5000, { service = 'slot', value = 1 }), 5000, 'Each of your monsters can hold a sixth skill now, within its feral points.')
        end }
    end
    options[#options + 1] = { 'Never mind', function() end }
    pit.menu(player, 'Services. You have ' .. jettons(player) .. '.', options)
end

module:addOverride('xi.zones.The_Colosseum.npcs.Zandjarl.onTrigger', function(player, npc)
    if not pit.enabled() or player:getLocalVar('HH_PIT_STOCK') == 1 then
        player:setLocalVar('HH_PIT_STOCK', 0)
        return super(player, npc)
    end
    pit.menu(player, 'Zandjarl, ' .. jettons(player), {
        { 'Plates and helms', function(p)
            p:setLocalVar('HH_PIT_STOCK', 1)
            HandheldPitTalk(p, npc)
        end },
        { 'Prizes', function(p) prizes(p, npc) end },
        { 'Skill course', function(p) course(p, npc) end },
        { 'Monster services', function(p) services(p, npc) end },
        { 'Never mind', function() end },
    })
end)

-- The stock server shows this effect without giving it a use. Only the course does.
local COURSE = 1 -- subPower, so the same effect from Grounds of Valor stays as it is
local function rates(target, effect, sign)
    if effect:getSubPower() ~= COURSE then return end
    target:addMod(xi.mod.COMBAT_SKILLUP_RATE, sign * effect:getPower())
    target:addMod(xi.mod.MAGIC_SKILLUP_RATE, sign * effect:getPower())
end
module:addOverride('xi.effects.prowess_skill_rate.onEffectGain', function(target, effect)
    super(target, effect)
    rates(target, effect, 1)
end)
module:addOverride('xi.effects.prowess_skill_rate.onEffectLose', function(target, effect)
    super(target, effect)
    rates(target, effect, -1)
end)

return module
