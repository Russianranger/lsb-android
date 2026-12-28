-----------------------------------
-- Behaviour, one-shot orders and advanced rules for personal mates.
-- think() runs inside the existing Trust AI tick, at most twice a second and only
-- for a mate that has something saved. Returning false leaves the role's own
-- gambits in charge, so an empty or impossible rule never silences a mate.
-----------------------------------
require('modules/module_utils')
xi.handheldSquad = xi.handheldSquad or {}
local squad = xi.handheldSquad
squad.actions, squad.reads, squad.chat = squad.actions or {}, squad.reads or {}, squad.chat or {}

local maxRules = 16

-----------------------------------
-- Behaviour settings. Zero or a missing row keeps the role's own choice.
-----------------------------------
local settings =
{
    { id = 'join',       title = 'Join fights',        values = { 0, 1 },                   labels = { 'Fight beside me', 'Support only' } },
    { id = 'draw',       title = 'Start fighting',     values = { 0, 1 },                   labels = { 'After my first hit', 'When I draw my weapon' } },
    { id = 'reach',      title = 'Engage distance',    values = { 0, 8, 12, 16, 20, 25 },   labels = { 'Any', '8 yalms', '12 yalms', '16 yalms', '20 yalms', '25 yalms' } },
    { id = 'formation',  title = 'Formation',          values = { 0, 1, 2, 3 },             labels = { 'By role', 'Front line', 'Ranged', 'Back line' } },
    { id = 'spacing',    title = 'Distance from enemy', values = { 0, 4, 6, 8, 10, 12, 15 }, labels = { 'By formation', '4 yalms', '6 yalms', '8 yalms', '10 yalms', '12 yalms', '15 yalms' } },
    { id = 'cure_tank',  title = 'Cure the tank below', values = { 0, 25, 35, 50, 65, 75, 85 }, labels = { 'By role', '25% HP', '35% HP', '50% HP', '65% HP', '75% HP', '85% HP' } },
    { id = 'cure',       title = 'Cure anyone below',  values = { 0, 25, 35, 50, 65, 75, 85 }, labels = { 'By role', '25% HP', '35% HP', '50% HP', '65% HP', '75% HP', '85% HP' } },
    { id = 'rest_mp',    title = 'Rest between fights', values = { 0, 25, 40, 60, 80 },     labels = { 'Off', 'Below 25% MP', 'Below 40% MP', 'Below 60% MP', 'Below 80% MP' } },
    { id = 'rest_hp',    title = 'Rest when hurt',     values = { 0, 25, 40, 60, 80 },      labels = { 'Off', 'Below 25% HP', 'Below 40% HP', 'Below 60% HP', 'Below 80% HP' } },
    { id = 'fight_rest', title = 'Rest during a fight', values = { 0, 5, 10, 20, 30 },      labels = { 'Off', 'Below 5% MP', 'Below 10% MP', 'Below 20% MP', 'Below 30% MP' } },
    { id = 'weak',       title = 'While weakened',     values = { 0, 1 },                   labels = { 'Keep fighting', 'Stay back' } },
    { id = 'fallen',     title = 'After a defeat',     values = { 0, 1, 2 },                labels = { 'Call again myself', 'Wait for Raise', 'Return after the fight' } },
    { id = 'tp',         title = 'Weapon skills',      values = { 0, 1, 2, 3 },             labels = { 'By role', 'Right away', 'Open skillchains', 'Close skillchains' } },
}
local settingById = {}
for _, entry in ipairs(settings) do settingById[entry.id] = entry end

local function has(list, value)
    for _, item in ipairs(list) do
        if item == value then return true end
    end
    return false
end

-----------------------------------
-- Rule vocabulary. Only these words and operands can be saved or run.
-----------------------------------
local percent = { 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95 }
local tpSteps = { 300, 500, 1000, 1500, 2000, 2500, 3000 }
local elementNames = { 'Fire', 'Ice', 'Wind', 'Earth', 'Lightning', 'Water' }

local targets =
{
    { id = 'tank',   title = 'Main tank' },
    { id = 'party',  title = 'Party member with least HP' },
    { id = 'owner',  title = 'You' },
    { id = 'self',   title = 'This mate' },
    { id = 'enemy',  title = 'Enemy' },
    { id = 'fallen', title = 'Fallen ally' },
}

-- side: ally, enemy, or nil for both. kind describes the operand for the editor.
local conditions =
{
    { id = 'always',    title = 'Always' },
    { id = 'hp_below',  title = 'HP below',          kind = 'percent' },
    { id = 'hp_above',  title = 'HP above',          kind = 'percent' },
    { id = 'mp_below',  title = 'MP below',          kind = 'percent', side = 'ally' },
    { id = 'mp_above',  title = 'MP above',          kind = 'percent', side = 'ally' },
    { id = 'tp_above',  title = 'TP at least',       kind = 'tp' },
    { id = 'status',    title = 'Has status',        kind = 'status' },
    { id = 'no_status', title = 'Is missing status', kind = 'status' },
    { id = 'ailing',    title = 'Has a curable ailment', side = 'ally' },
    { id = 'weak_to',   title = 'Weak to',           kind = 'element', side = 'enemy' },
    { id = 'casting',   title = 'Is casting a spell', side = 'enemy' },
    { id = 'readying',  title = 'Is readying a move', side = 'enemy' },
    { id = 'chain',     title = 'Skillchain can be closed', side = 'enemy' },
    { id = 'burst',     title = 'Magic burst is open', side = 'enemy' },
    { id = 'hunted',    title = 'Is being attacked', side = 'ally' },
    { id = 'not_hunted', title = 'Is not being attacked', side = 'ally' },
    { id = 'fighting',  title = 'A fight is on' },
    { id = 'resting',   title = 'No fight is on' },
}
local conditionById = {}
for _, entry in ipairs(conditions) do conditionById[entry.id] = entry end

-- side: who the action can be aimed at. kind names the list that choice comes from.
local deeds =
{
    { id = 'cure',      title = 'Best Cure',            side = 'ally' },
    { id = 'remove',    title = 'Cure an ailment',      side = 'ally' },
    { id = 'raise',     title = 'Raise',                side = 'fallen' },
    { id = 'nuke',      title = 'Best elemental spell', side = 'enemy' },
    { id = 'interrupt', title = 'Interrupt',            side = 'enemy' },
    { id = 'ws',        title = 'Weapon skill',         side = 'enemy', kind = 'skills' },
    { id = 'spell',     title = 'Spell',                kind = 'spells' },
    { id = 'ability',   title = 'Job ability',          kind = 'abilities' },
    { id = 'shoot',     title = 'Ranged attack',        side = 'enemy' },
    { id = 'rest',      title = 'Rest',                 side = 'self' },
}
local deedById = {}
for _, entry in ipairs(deeds) do deedById[entry.id] = entry end

local statusChoices = {}
do
    local names = { 'POISON', 'PARALYSIS', 'BLINDNESS', 'SILENCE', 'PETRIFICATION', 'DISEASE', 'CURSE_I', 'SLEEP_I', 'BIND', 'WEIGHT', 'SLOW',
        'PROTECT', 'SHELL', 'HASTE', 'REGEN', 'REFRESH', 'STONESKIN', 'BLINK', 'PHALANX', 'DIA', 'BIO', 'FLASH', 'ELEGY', 'REQUIEM', 'MARCH', 'MINUET', 'BALLAD',
        'BERSERK', 'DEFENDER', 'HASSO', 'SEIGAN', 'MEDITATE', 'SNEAK_ATTACK', 'LIGHT_ARTS', 'DARK_ARTS' }
    for _, name in ipairs(names) do
        if xi.effect[name] then
            local label = name:gsub('_I$', ''):gsub('_', ' '):lower()
            statusChoices[#statusChoices + 1] = { id = xi.effect[name], title = label:sub(1, 1):upper() .. label:sub(2) }
        end
    end
end
local statusById = {}
for _, entry in ipairs(statusChoices) do statusById[entry.id] = entry.title end

local function side(targetId)
    if targetId == 'enemy' then return 'enemy' end
    return targetId == 'fallen' and 'fallen' or 'ally'
end

local function operandOk(condition, value)
    if not condition.kind then return value == 0 end
    if condition.kind == 'percent' then return has(percent, value) end
    if condition.kind == 'tp' then return has(tpSteps, value) end
    if condition.kind == 'element' then return value >= 1 and value <= #elementNames end
    return statusById[value] ~= nil
end

-- Returns nil and a reason for anything the editor could not have produced.
local function checkRule(rule)
    if type(rule) ~= 'table' then return nil, 'is damaged' end
    local out = { enabled = rule.enabled ~= false, target = rule.target, gear = rule.gear or '' }
    local side_ = nil
    for _, entry in ipairs(targets) do
        if entry.id == rule.target then side_ = side(rule.target) end
    end
    if not side_ then return nil, 'has an unknown target' end
    for _, key in ipairs({ '1', '2' }) do
        local id = rule['cond' .. key] or ''
        local value = math.floor(tonumber(rule['arg' .. key]) or 0)
        if key == '1' or id ~= '' then
            local condition = conditionById[id]
            if not condition then return nil, 'has an unknown condition' end
            if condition.side and side_ ~= condition.side then return nil, 'has a condition that does not fit its target' end
            if not operandOk(condition, value) then return nil, 'has an unsupported value' end
        else
            value = 0
        end
        out['cond' .. key], out['arg' .. key] = id, value
    end
    local deed = deedById[rule.action]
    if not deed then return nil, 'has an unknown action' end
    if deed.side == 'self' and rule.target ~= 'self' then return nil, 'can only be used on this mate' end
    if (deed.side == 'enemy' or deed.side == 'fallen') and side_ ~= deed.side then return nil, 'has an action that does not fit its target' end
    if deed.side == 'ally' and side_ ~= 'ally' then return nil, 'has an action that does not fit its target' end
    if side_ == 'fallen' and deed.side ~= 'fallen' then return nil, 'can only Raise a fallen ally' end
    out.action = rule.action
    out.choice = deed.kind and math.max(0, math.floor(tonumber(rule.choice) or 0)) or 0
    if deed.kind and deed.id ~= 'ws' and out.choice == 0 then return nil, 'needs a choice' end
    out.cooldown = math.max(0, math.min(600, math.floor(tonumber(rule.cooldown) or 0)))
    if out.gear ~= '' and not has({ 'cast', 'ws', 'idle' }, out.gear) then return nil, 'has an unknown outfit' end
    return out
end
squad.checkRule = checkRule

-----------------------------------
-- Starter profiles: complete rule lists that need no editing.
-----------------------------------
local function rule(target, cond1, arg1, action, choice, extra)
    local out = { enabled = true, target = target, cond1 = cond1, arg1 = arg1 or 0, cond2 = '', arg2 = 0, action = action, choice = choice or 0, cooldown = 0, gear = '' }
    for key, value in pairs(extra or {}) do out[key] = value end
    return out
end

local starters =
{
    { id = 'healer', title = 'Healer', rules = {
        rule('tank', 'hp_below', 35, 'cure'),
        rule('party', 'hp_below', 60, 'cure'),
        rule('fallen', 'always', 0, 'raise'),
        rule('party', 'ailing', 0, 'remove', 0, { cooldown = 5 }),
        rule('tank', 'hp_below', 75, 'cure'),
        rule('self', 'mp_below', 25, 'rest', 0, { cond2 = 'resting' }) } },
    { id = 'caster', title = 'Caster', rules = {
        rule('enemy', 'casting', 0, 'interrupt', 0, { cooldown = 20 }),
        rule('enemy', 'burst', 0, 'nuke'),
        rule('enemy', 'hp_below', 95, 'nuke', 0, { cooldown = 12 }),
        rule('self', 'mp_below', 25, 'rest', 0, { cond2 = 'resting' }) } },
    { id = 'fighter', title = 'Fighter', rules = {
        rule('enemy', 'chain', 0, 'ws', 0, { cond2 = '', cooldown = 2 }),
        rule('enemy', 'hp_above', 10, 'ws', 0, { cooldown = 2 }),
        rule('self', 'hp_below', 40, 'rest', 0, { cond2 = 'resting' }) } },
    { id = 'support', title = 'Support', rules = {
        rule('party', 'hp_below', 50, 'cure'),
        rule('enemy', 'casting', 0, 'interrupt', 0, { cooldown = 20 }),
        rule('party', 'ailing', 0, 'remove', 0, { cooldown = 5 }),
        rule('self', 'mp_below', 25, 'rest', 0, { cond2 = 'resting' }) } },
}

-----------------------------------
-- Reading the situation
-----------------------------------
local function elementRanks()
    return { xi.mod.FIRE_RES_RANK, xi.mod.ICE_RES_RANK, xi.mod.WIND_RES_RANK, xi.mod.EARTH_RES_RANK, xi.mod.THUNDER_RES_RANK, xi.mod.WATER_RES_RANK }
end

-- Spell that removes each ailment. Sleep ends with any damage or Cure.
local cures = {}
for effect, spell in pairs({ POISON = 'POISONA', PARALYSIS = 'PARALYNA', BLINDNESS = 'BLINDNA', SILENCE = 'SILENA', PETRIFICATION = 'STONA',
    DISEASE = 'VIRUNA', PLAGUE = 'VIRUNA', CURSE_I = 'CURSNA', SLEEP_I = 'CURE', SLEEP_II = 'CURE', SLOW = 'ERASE', WEIGHT = 'ERASE', BIND = 'ERASE',
    DIA = 'ERASE', BIO = 'ERASE', ELEGY = 'ERASE', REQUIEM = 'ERASE', ADDLE = 'ERASE', DEFENSE_DOWN = 'ERASE', ATTACK_DOWN = 'ERASE' }) do
    if xi.effect[effect] and xi.magic.spell[spell] then cures[xi.effect[effect]] = xi.magic.spell[spell] end
end

local function removalFor(mate, member)
    for effect, spell in pairs(cures) do
        if member:hasStatusEffect(effect) and HandheldMateAct(mate, 'spell', spell, member, true) == 'ready' then return spell end
    end
end

local function newContext(mate, owner)
    local enemy = mate:isEngaged() and mate:getTarget() or nil
    if not enemy and owner:isEngaged() then enemy = owner:getTarget() end
    if enemy and not enemy:isAlive() then enemy = nil end
    local context = { mate = mate, owner = owner, enemy = enemy, party = {}, fallen = {} }
    for _, member in pairs(owner:getPartyWithTrusts()) do
        if member:getZoneID() == mate:getZoneID() and mate:checkDistance(member) <= 21 then
            if member:isAlive() then
                context.party[#context.party + 1] = member
            elseif member:isPC() then
                context.fallen[#context.fallen + 1] = member
            end
        end
    end
    -- The main tank is the mate given that role, then a Paladin, then whoever the enemy is fighting.
    local held = enemy and enemy:getTarget()
    for _, member in ipairs(context.party) do
        local id = member:getID()
        if member:getLocalVar('HH_TANK') == 1 then context.tank = member break end
        if not context.tank and member:getMainJob() == xi.job.PLD then context.tank = member end
        if held and held:getID() == id then context.held = member end
    end
    context.tank = context.tank or context.held or owner
    return context
end

local function holds(id, value, who, context)
    if id == 'always' or id == '' then return true end
    if id == 'fighting' then return context.enemy ~= nil end
    if id == 'resting' then return context.enemy == nil and not context.owner:isEngaged() end
    if id == 'hp_below' then return who:getHPP() < value end
    if id == 'hp_above' then return who:getHPP() >= value end
    if id == 'mp_below' then return who:getMaxMP() > 0 and who:getMPP() < value end
    if id == 'mp_above' then return who:getMaxMP() > 0 and who:getMPP() >= value end
    if id == 'tp_above' then return who:getTP() >= value end
    if id == 'status' then return who:hasStatusEffect(value) end
    if id == 'no_status' then return not who:hasStatusEffect(value) end
    if id == 'ailing' then return removalFor(context.mate, who) ~= nil end
    if id == 'hunted' or id == 'not_hunted' then
        local hunted = context.held ~= nil and context.held:getID() == who:getID()
        return hunted == (id == 'hunted')
    end
    if id == 'casting' then return who:getCurrentAction() == xi.action.category.MAGIC_CASTING end
    if id == 'readying' then
        local now = who:getCurrentAction()
        return now == xi.action.category.MOBABILITY_USING or now == xi.action.category.WEAPONSKILL_FINISH
    end
    if id == 'chain' or id == 'burst' then
        local effect = who:getStatusEffect(xi.effect.SKILLCHAIN)
        if not effect then return false end
        if id == 'burst' then return effect:getTier() > 0 end
        -- A link only counts from three seconds after the previous weapon skill.
        return effect:getDuration() - effect:getTimeRemaining() >= 3000
    end
    if id == 'weak_to' then
        local ranks, weakest, lowest = elementRanks(), 0, nil
        for element, mod in ipairs(ranks) do
            local rank = who:getMod(mod)
            if not lowest or rank < lowest then weakest, lowest = element, rank end
        end
        return weakest == value
    end
    return false
end

local function matches(entry, who, context)
    return holds(entry.cond1, entry.arg1, who, context) and holds(entry.cond2, entry.arg2, who, context)
end

local function findTarget(entry, context)
    if entry.target == 'enemy' then
        return context.enemy and matches(entry, context.enemy, context) and context.enemy or nil
    elseif entry.target == 'fallen' then
        for _, member in ipairs(context.fallen) do
            if matches(entry, member, context) then return member end
        end
        return nil
    elseif entry.target == 'party' then
        local best
        for _, member in ipairs(context.party) do
            if matches(entry, member, context) and (not best or member:getHPP() < best:getHPP()) then best = member end
        end
        return best
    end
    local who = entry.target == 'self' and context.mate or entry.target == 'owner' and context.owner or context.tank
    return who and who:isAlive() and matches(entry, who, context) and who or nil
end

-----------------------------------
-- Acting
-----------------------------------
-- Smallest Cure that should restore what is missing, else the largest available.
local cureAmounts = { { 'CURE', 40 }, { 'CURE_II', 100 }, { 'CURE_III', 210 }, { 'CURE_IV', 410 }, { 'CURE_V', 650 }, { 'CURE_VI', 1000 } }
local function tryCure(mate, who)
    local missing, chosen = who:getMaxHP() - who:getHP(), nil
    local code, wait = 'unknown', 0
    for _, entry in ipairs(cureAmounts) do
        local spell = xi.magic.spell[entry[1]]
        local answer, left = HandheldMateAct(mate, 'spell', spell, who, true)
        if answer == 'ready' then
            chosen = spell
            if entry[2] >= missing then break end
        elseif answer ~= 'unknown' then
            code, wait = answer, left
        end
    end
    if not chosen then return code, wait end
    return HandheldMateAct(mate, 'spell', chosen, who)
end

local function tryFirst(mate, who, options)
    local code, wait = 'unknown', 0
    for _, option in ipairs(options) do
        local answer, left = HandheldMateAct(mate, option[1], option[2], who)
        if answer == 'ok' then return answer, left, option[3] end
        if answer ~= 'unknown' then code, wait = answer, left end
    end
    return code, wait
end

local function perform(entry, who, context)
    local mate, action = context.mate, entry.action
    if action == 'cure' then
        return tryCure(mate, who)
    elseif action == 'remove' then
        local spell = removalFor(mate, who)
        if not spell then return 'target', 0 end
        return HandheldMateAct(mate, 'spell', spell, who)
    elseif action == 'nuke' then
        local spell = HandheldMateBestNuke(mate, who)
        if spell == 0 then return 'mp', 0 end
        return HandheldMateAct(mate, 'spell', spell, who)
    elseif action == 'raise' then
        return tryFirst(mate, who, { { 'spell', xi.magic.spell.RAISE_III }, { 'spell', xi.magic.spell.RAISE_II }, { 'spell', xi.magic.spell.RAISE } })
    elseif action == 'interrupt' then
        return tryFirst(mate, who, { { 'spell', xi.magic.spell.STUN }, { 'ability', xi.ja.SHIELD_BASH }, { 'ability', xi.ja.WEAPON_BASH },
            { 'ability', xi.ja.VIOLENT_FLOURISH }, { 'spell', xi.magic.spell.HEAD_BUTT }, { 'spell', xi.magic.spell.SILENCE } })
    elseif action == 'spell' or action == 'ability' then
        return HandheldMateAct(mate, action, entry.choice, who)
    elseif action == 'shoot' then
        return HandheldMateAct(mate, 'shot', 0, who)
    elseif action == 'ws' then
        local options = {}
        for _, skill in ipairs(HandheldMateSkills(mate)) do
            if entry.choice == 0 or entry.choice == skill.id then table.insert(options, 1, { skill.kind, skill.id }) end
        end
        return tryFirst(mate, who, options)
    elseif action == 'rest' then
        if context.enemy and entry.builtin ~= 'fight_rest' then return 'target', 0 end
        local goal = math.min(95, (entry.arg1 > 0 and entry.arg1 < 100) and entry.arg1 + 35 or 95)
        local onHP = entry.cond1 == 'hp_below'
        return HandheldMateRest(mate, true, onHP and goal or 0, onHP and 0 or goal) and 'ok' or 'threat', 0
    end
    return 'unknown', 0
end

local reasons =
{
    recast = 'is still recharging', mp = 'needs more MP', tp = 'needs 1,000 TP', range = 'is out of reach or sight',
    target = 'has no valid target', silenced = 'is blocked by Silence', amnesia = 'is blocked by Amnesia', helpless = 'has to wait until this mate can act',
    busy = 'has to wait for the current action', unknown = 'is not known at this job and level', blocked = 'could not start here',
    threat = 'has to wait until it is safe', gone = 'ended with the mate leaving', locked = 'is locked in this area, as it is for you',
}

local function reason(code, wait)
    return (reasons[code] or 'could not be used') .. (code == 'recast' and wait > 0 and string.format(' (%d s)', wait) or '')
end

local function optionName(list, id)
    for _, entry in ipairs(list or {}) do
        if entry.id == id then return entry.name or entry.title end
    end
end

local function ruleName(entry)
    return deedById[entry.action] and deedById[entry.action].title or entry.action
end

-- One bounded explanation per mate, replaced in place. Nothing is logged.
local function remember(plan, field, text)
    plan[field] = text
    plan[field .. 'At'] = GetSystemTime()
end

squad.think = function(mate, owner)
    local plan = mate:getData().handheldPlan
    if not plan then return false end
    if squad.settle then squad.settle(mate, mate:isEngaged()) end
    local context = newContext(mate, owner)
    local now = GetSystemTime()

    if plan.weak then
        local weak = mate:hasStatusEffect(xi.effect.WEAKNESS)
        if weak ~= plan.weakened then
            plan.weakened = weak
            mate:setMobMod(xi.mobMod.TRUST_DISTANCE, weak and -2 or plan.distance)
        end
    end

    local order = plan.order
    if order then
        -- An order belongs to the enemy that was fought when it was given.
        local same = not order.enemy or (context.enemy and context.enemy:getID() == order.enemy)
        if now > order.expires or not same or (order.who and not order.who:isAlive()) then
            plan.order = nil
            remember(plan, 'orderResult', order.name .. (same and ' ran out of time.' or ' was cancelled because the enemy changed.'))
        else
            local code, wait = HandheldMateAct(mate, order.kind, order.id, order.who or context.enemy)
            if code == 'ok' then
                plan.order = nil
                remember(plan, 'orderResult', order.name .. ' was used.')
                return true
            elseif code ~= 'busy' and code ~= 'range' and code ~= 'helpless' then
                plan.order = nil
                remember(plan, 'orderResult', order.name .. ' ' .. reason(code, wait) .. '.')
            end
        end
    end

    local rejected
    for index, entry in ipairs(plan.rules) do
        if entry.enabled and now >= (entry.readyAt or 0) then
            local who = findTarget(entry, context)
            if who then
                -- The chosen outfit goes on first. It has priority over the usual one for this action.
                local outfits = entry.gear ~= '' and mate:getData().handheldOutfits
                if outfits then
                    outfits.forced = entry.gear
                    squad.wear(mate, entry.gear)
                end
                local code, wait = perform(entry, who, context)
                if outfits then outfits.forced = nil end
                if code == 'ok' then
                    entry.readyAt = now + math.max(1, entry.cooldown)
                    remember(plan, 'used', string.format('%s: %s on %s.', entry.builtin and 'Behaviour' or 'Rule ' .. index, ruleName(entry), who:getPacketName()))
                    return true
                end
                if outfits then squad.wear(mate, mate:isEngaged() and 'combat' or 'idle') end
                if not rejected and code ~= 'busy' then
                    rejected = string.format('%s: %s %s.', entry.builtin and 'Behaviour' or 'Rule ' .. index, ruleName(entry), reason(code, wait))
                end
            end
        end
    end
    if rejected then remember(plan, 'rejected', rejected) end
    return false
end

-----------------------------------
-- Building a plan from what is saved
-----------------------------------
local function builtins(values)
    local out = {}
    local function add(entry) entry.builtin, out[#out + 1] = entry.builtin or 'setting', entry end
    if (values.cure_tank or 0) > 0 then add(rule('tank', 'hp_below', values.cure_tank, 'cure')) end
    if (values.cure or 0) > 0 then add(rule('party', 'hp_below', values.cure, 'cure')) end
    if (values.fight_rest or 0) > 0 then
        add(rule('self', 'mp_below', values.fight_rest, 'rest', 0, { cond2 = 'not_hunted', cooldown = 20, builtin = 'fight_rest' }))
    end
    if (values.rest_mp or 0) > 0 then add(rule('self', 'mp_below', values.rest_mp, 'rest', 0, { cond2 = 'resting', cooldown = 15 })) end
    if (values.rest_hp or 0) > 0 then add(rule('self', 'hp_below', values.rest_hp, 'rest', 0, { cond2 = 'resting', cooldown = 15 })) end
    return out
end

local formations = { [1] = 0, [2] = 12, [3] = 10 }

-- Reads only this owner's rows, once per call or after an edit.
local function install(player, slot, mate, trust, useRules)
    local values = HandheldSquadSettings(player:getID())[slot] or {}
    for name, value in pairs(values) do
        if not settingById[name] or not has(settingById[name].values, value) then values[name] = nil end
    end
    local rules, note = {}, nil
    if useRules ~= false then
        for index, saved in ipairs(HandheldSquadRules(player:getID(), slot, mate.main)) do
            local entry, problem = checkRule(saved)
            if entry then
                rules[#rules + 1] = entry
            else
                note = note or string.format('Rule %d %s and was skipped. Edit or reset it.', index, problem)
            end
        end
    end
    for _, entry in ipairs(builtins(values)) do rules[#rules + 1] = entry end

    local data = trust:getData()
    local old = data.handheldPlan
    local base = old and old.base or trust:getMobMod(xi.mobMod.TRUST_DISTANCE)
    local distance = base
    if (values.join or 0) == 1 then
        distance = -2 -- Follows its owner and keeps supporting, without drawing a weapon.
    elseif (values.formation or 0) > 0 then
        distance = values.formation == 1 and 0 or ((values.spacing or 0) > 0 and values.spacing or formations[values.formation])
    elseif (values.spacing or 0) > 0 and base > 0 then
        distance = values.spacing
    end
    trust:setMobMod(xi.mobMod.TRUST_DISTANCE, distance)
    trust:setLocalVar('HH_DRAW', values.draw or 0)
    trust:setLocalVar('HH_REACH', values.reach or 0)
    trust:setLocalVar('HH_TANK', (mate.role == 'tank') and 1 or 0)
    if values.tp == 1 then
        trust:setTrustTPSkillSettings(ai.tp.ASAP, ai.s.RANDOM)
    elseif values.tp == 2 then
        trust:setTrustTPSkillSettings(ai.tp.OPENER, ai.s.HIGHEST, 1000)
    elseif values.tp == 3 then
        trust:setTrustTPSkillSettings(ai.tp.CLOSER_UNTIL_TP, ai.s.HIGHEST, 2500)
    end
    data.handheldPlan =
    {
        base = base, distance = distance, rules = rules, weak = (values.weak or 0) == 1, note = note,
        order = old and old.order, orderResult = old and old.orderResult, useRules = useRules,
    }
    trust:setLocalVar('HH_PLAN', (#rules > 0 or (values.weak or 0) == 1 or trust:getLocalVar('HH_SETS') == 1) and 1 or 0)
    return note
end

local function refresh(player, slot, mate)
    local trust = squad.api.activeMate(player, slot)
    local plan = trust and trust:getData().handheldPlan
    if plan then install(player, slot, mate, trust, plan.useRules) end
end
squad.refreshPlan = refresh

squad.prepareMate = function(player, slot, mate, trust, outfit, level)
    local note = install(player, slot, mate, trust, mate.useRules)
    if note then squad.api.say(player, mate.name .. ': ' .. note) end
    if squad.prepareOutfits then squad.prepareOutfits(player, slot, mate, trust, outfit, level) end
end

-----------------------------------
-- After a defeat. A fallen Trust leaves the party at once, so its seat is free.
-- The owner's choice is kept as a deadline, never as an invisible party member.
-----------------------------------
local raiseSeconds = 300
local function fallenVar(slot) return '[HHSquad]Fallen' .. slot end

squad.fallenSeconds = function(player, slot)
    local deadline = player:getCharVar(fallenVar(slot))
    return deadline > 0 and math.max(0, deadline - GetSystemTime()) or 0
end

-- A mate returns as soon as ordinary calling rules allow it, for up to ten minutes.
local function returnLater(owner, slot, name, tries)
    owner:timer(5000, function(player)
        if player:getLocalVar('HH_RETURN' .. slot) == 0 then return end
        local roster = HandheldSquadRoster(player:getID())
        local mate = roster[slot]
        if not mate or mate.name ~= name or squad.api.activeMate(player, slot) or tries <= 0 then
            player:setLocalVar('HH_RETURN' .. slot, 0)
            return
        end
        if not player:hasEnmity() and not player:isEngaged() then
            local ok, message = squad.api.callMate(player, slot, mate)
            if ok then
                player:setLocalVar('HH_RETURN' .. slot, 0)
                squad.api.say(player, message)
                return
            end
        end
        returnLater(player, slot, name, tries - 1)
    end)
end

squad.mateFell = function(owner, slot, entity)
    local choice = (HandheldSquadSettings(owner:getID())[slot] or {}).fallen or 0
    local name = entity:getPacketName()
    if choice == 1 then
        local deadline = GetSystemTime() + raiseSeconds
        owner:setCharVar(fallenVar(slot), deadline, deadline)
        squad.api.say(owner, name .. ' has fallen and waits for a Raise for five minutes.')
    elseif choice == 2 then
        owner:setLocalVar('HH_RETURN' .. slot, 1)
        squad.api.say(owner, name .. ' has fallen and will return after the fight.')
        returnLater(owner, slot, name, 120)
    end
end

-- A Raise known by the player or by a mate in the party. It costs that caster's
-- MP and recast, and the fallen mate returns weakened like anyone else.
local raises = { { 'RAISE_III', 50 }, { 'RAISE_II', 25 }, { 'RAISE', 10 } }
squad.actions.raise = function(player, roster, args)
    local slot = args.slot
    if not slot or not roster[slot] or squad.fallenSeconds(player, slot) == 0 then return false, 'This mate does not need a Raise.' end
    if player:hasEnmity() then return false, 'Finish the fight before raising anyone.' end
    local answer = 'Nobody here knows Raise with enough MP.'
    local function revive(hpp, caster)
        player:setCharVar(fallenVar(slot), 0)
        local ok, message = squad.api.callMate(player, slot, roster[slot])
        if not ok then
            local deadline = GetSystemTime() + 60
            player:setCharVar(fallenVar(slot), deadline, deadline)
            return false, message
        end
        local mate = squad.api.activeMate(player, slot)
        mate:addStatusEffect(xi.effect.WEAKNESS, { power = 1, duration = 300, origin = mate })
        mate:setHP(math.max(1, math.floor(mate:getMaxHP() * hpp / 100)))
        mate:setMP(0)
        return true, string.format('%s raised %s.', caster, roster[slot].name)
    end
    for _, entry in ipairs(raises) do
        local id = xi.magic.spell[entry[1]]
        local cost = GetSpell(id):getMPCost()
        if HandheldOwnerCanCast(player, id) then
            local ok, message = revive(entry[2], player:getName())
            if ok then
                player:delMP(cost)
                player:addRecast(xi.recast.MAGIC, id, 60)
            end
            return ok, message
        end
        for _, member in pairs(player:getPartyWithTrusts()) do
            if squad.api.ownMate(player, member) and member:isAlive() and HandheldCanCastSpell(member, id) and member:getMP() >= cost then
                local ok, message = revive(entry[2], member:getPacketName())
                if ok then member:delMP(cost) end
                return ok, message
            end
        end
    end
    return false, answer
end

-----------------------------------
-- One-shot requests
-----------------------------------
-- The jobs and levels to list actions for: those of a called mate, else the saved ones.
local function trained(mate, trust)
    if trust then return trust:getMainJob(), trust:getMainLvl(), trust:getSubJob(), trust:getSubLvl() end
    local level = math.min(75, squad.api.progress(mate, mate.main).level)
    return mate.main, level, mate.sub, mate.sub > 0 and math.min(squad.api.progress(mate, mate.sub).level, math.floor(level / 2)) or 0
end

local function known(mate, trust, kind)
    if kind == 'ws' then return trust and HandheldMateSkills(trust) or {} end
    return kind == 'spell' and HandheldJobSpells(trained(mate, trust)) or kind == 'ability' and HandheldJobAbilities(trained(mate, trust)) or nil
end

local function request(player, slot, kind, id, name)
    local trust = squad.api.activeMate(player, slot)
    if not trust or not trust:isAlive() then return false, 'Call this mate first.' end
    local enemy = trust:isEngaged() and trust:getTarget() or (player:isEngaged() and player:getTarget()) or nil
    local who = enemy
    if kind == 'spell' then
        for _, spell in ipairs(known(nil, trust, 'spell')) do
            if spell.id == id and (spell.group == 'heal' or spell.group == 'remove' or spell.group == 'support') then
                -- Help the ally the player has targeted, then whoever needs it most.
                local cursor = player:getCursorTarget()
                who = cursor and cursor:isAlive() and HandheldMateAct(trust, kind, id, cursor, true) ~= 'target' and cursor or nil
                if not who then
                    for _, member in pairs(player:getPartyWithTrusts()) do
                        if member:isAlive() and (not who or member:getHPP() < who:getHPP()) then who = member end
                    end
                end
            end
        end
    end
    local code, wait = HandheldMateAct(trust, kind, id, who or trust)
    if code == 'ok' then return true, string.format('%s uses %s.', trust:getPacketName(), name) end
    if code == 'busy' or code == 'range' then
        local data = trust:getData()
        data.handheldPlan = data.handheldPlan or { rules = {}, base = trust:getMobMod(xi.mobMod.TRUST_DISTANCE) }
        data.handheldPlan.order =
        {
            kind = kind, id = id, name = name, who = who ~= enemy and who or nil,
            enemy = enemy and enemy:getID() or nil, expires = GetSystemTime() + 5,
        }
        trust:setLocalVar('HH_PLAN', 1)
        return true, string.format('%s will use %s next.', trust:getPacketName(), name)
    end
    return false, name .. ' ' .. reason(code, wait) .. '.'
end

squad.actions.order = function(player, roster, args)
    local trust = args.slot and squad.api.activeMate(player, args.slot)
    if not trust then return false, 'Call this mate first.' end
    for _, option in ipairs(known(nil, trust, args.kind) or {}) do
        if option.id == args.id then return request(player, args.slot, option.kind or args.kind, option.id, option.name) end
    end
    return false, 'That action is not known at this job and level.'
end

squad.chat.order = function(player, slotText, kind, words)
    local slot = tonumber(slotText)
    local trust = slot and squad.api.activeMate(player, slot)
    if not trust then return squad.api.say(player, 'Use !squad order SLOT ws|spell|ability NAME with a called mate.') end
    local wanted = string.lower(words or ''):gsub('[_%-]', ' ')
    for _, option in ipairs(known(nil, trust, string.lower(kind or '')) or {}) do
        if string.lower(option.name) == wanted then
            local _, message = request(player, slot, option.kind or string.lower(kind), option.id, option.name)
            return squad.api.say(player, message)
        end
    end
    return squad.api.say(player, 'Choose ws, spell or ability and the full name of something this mate knows.')
end

-----------------------------------
-- Menu: behaviour and rules for one mate
-----------------------------------
local function options(list)
    local out = {}
    for _, entry in ipairs(list) do
        out[#out + 1] = { id = entry.id, title = entry.title or entry.name, kind = entry.kind, side = entry.side, group = entry.group, mp = entry.mp }
    end
    return out
end

local function readiness(trust, kind, entry)
    local code, wait = HandheldMateAct(trust, entry.kind or kind, entry.id, trust:getTarget() or trust, true)
    if code == 'ready' or code == 'target' or code == 'range' or code == 'busy' then return '' end
    return code == 'recast' and wait .. ' s' or code
end

-- Page names: behaviour, rules, choices and orders. Each reply stays small.
squad.reads.tactics = true
squad.actions.tactics = function(player, roster, args)
    local mate = roster[args.slot or 0]
    if not mate then return false, 'Choose an occupied squad slot.' end
    local trust = squad.api.activeMate(player, args.slot)
    local plan = trust and trust:getData().handheldPlan or {}
    local page = args.page or 'behaviour'
    local data = { slot = args.slot, name = mate.name, job = squad.api.jobs[mate.main], page = page, active = trust ~= nil }
    if page == 'behaviour' then
        local saved = HandheldSquadSettings(player:getID())[args.slot] or {}
        data.settings = {}
        for _, entry in ipairs(settings) do
            local choices = {}
            for i, value in ipairs(entry.values) do choices[i] = { id = value, title = entry.labels[i] } end
            data.settings[#data.settings + 1] = { id = entry.id, title = entry.title, value = saved[entry.id] or 0, choices = choices }
        end
    elseif page == 'rules' then
        data.rules, data.starters = {}, {}
        for index, saved in ipairs(HandheldSquadRules(player:getID(), args.slot, mate.main)) do
            local entry, problem = checkRule(saved)
            data.rules[index] = entry or { enabled = false, target = 'self', cond1 = 'always', arg1 = 0, cond2 = '', arg2 = 0, action = 'rest', choice = 0, cooldown = 0, gear = '' }
            data.rules[index].problem = problem and 'This rule ' .. problem .. '.' or nil
        end
        for _, entry in ipairs(starters) do data.starters[#data.starters + 1] = { id = entry.id, title = entry.title } end
        data.used, data.rejected, data.note = plan.used or '', plan.rejected or '', plan.note or ''
        data.limit = maxRules
    elseif page == 'vocabulary' then
        data.targets, data.conditions, data.deeds = options(targets), options(conditions), options(deeds)
        data.statuses, data.elements = options(statusChoices), {}
        for id, title in ipairs(elementNames) do data.elements[id] = { id = id, title = title } end
        data.percents, data.tps = percent, tpSteps
        -- Choices for the editor. Weapon skills follow the called mate's combat style.
        data.skills = options(known(mate, trust, 'ws'))
        data.spells = options(known(mate, trust, 'spell'))
        data.abilities = options(known(mate, trust, 'ability'))
    elseif page == 'orders' then
        if not trust then return false, 'Call this mate to see what they can use.', data end
        data.tp, data.mp, data.resting = trust:getTP(), trust:getMP(), HandheldMateIsResting(trust)
        data.skills, data.spells, data.abilities = {}, {}, {}
        for field, kind in pairs({ skills = 'ws', spells = 'spell', abilities = 'ability' }) do
            for _, entry in ipairs(known(mate, trust, kind)) do
                local row = { id = entry.id, title = entry.name, group = entry.group, mp = entry.mp, wait = readiness(trust, kind, entry) }
                table.insert(data[field], row)
            end
        end
        data.result = plan.orderResult or ''
    else
        return false, 'Unknown page.'
    end
    return true, '', data
end

squad.actions.behave = function(player, roster, args)
    local mate = roster[args.slot or 0]
    local entry = settingById[args.setting or '']
    if not mate or not entry or not has(entry.values, args.value) then return false, 'Choose one of the listed settings.' end
    local saved = HandheldSquadSaveSetting(player:getID(), args.slot, entry.id, args.value ~= 0 and args.value or nil)
    if not saved then return false, 'The setting could not be saved.' end
    refresh(player, args.slot, mate)
    return true, entry.id == 'tp' and 'Saved. It applies on the next call.' or 'Saved.'
end

local function readRule(text)
    if type(text) ~= 'table' then return nil end
    return checkRule(text)
end

squad.actions.rule_edit = function(player, roster, args)
    local mate = roster[args.slot or 0]
    if not mate then return false, 'Choose an occupied squad slot.' end
    local list = {}
    for index, saved in ipairs(HandheldSquadRules(player:getID(), args.slot, mate.main)) do list[index] = saved end
    local index, what = args.index or 0, args.edit
    if what == 'starter' then
        list = nil
        for _, entry in ipairs(starters) do
            if entry.id == args.name then list = entry.rules end
        end
        if not list then return false, 'Choose a starter profile.' end
    elseif what == 'clear' then
        list = {}
    elseif what == 'add' or what == 'save' then
        local entry, problem = readRule(args.rule)
        if not entry then return false, 'This rule ' .. (problem or 'is incomplete') .. '.' end
        if what == 'add' then
            if #list >= maxRules then return false, 'Sixteen rules are the limit for one job.' end
            list[#list + 1] = entry
        elseif list[index] then
            list[index] = entry
        else
            return false, 'That rule no longer exists.'
        end
    elseif not list[index] then
        return false, 'That rule no longer exists.'
    elseif what == 'up' or what == 'down' then
        local other = index + (what == 'up' and -1 or 1)
        if not list[other] then return false, 'This rule is already at the end of the list.' end
        list[index], list[other] = list[other], list[index]
    elseif what == 'toggle' then
        list[index].enabled = not list[index].enabled
    elseif what == 'copy' then
        if #list >= maxRules then return false, 'Sixteen rules are the limit for one job.' end
        local clone = {}
        for key, value in pairs(list[index]) do clone[key] = value end
        table.insert(list, index + 1, clone)
    elseif what == 'delete' then
        table.remove(list, index)
    else
        return false, 'Unknown rule change.'
    end
    if not HandheldSquadSaveRules(player:getID(), args.slot, mate.main, list) then return false, 'The rules could not be saved.' end
    refresh(player, args.slot, mate)
    local _, _, data = squad.actions.tactics(player, roster, { slot = args.slot, page = 'rules' })
    return true, 'Saved.', data
end

squad.tactics = { settings = settings, starters = starters, newContext = newContext, findTarget = findTarget, perform = perform, reason = reason }
