-- A saved mate keeps its slot and assignment until its owner claims the result.
require('modules/module_utils')
xi.handheldSquad = xi.handheldSquad or {}

local itemNames = { [833] = 'Moko Grass', [736] = 'Silver Ore' }

local function say(player, message)
    player:printToPlayer('[Ventures] ' .. message)
end

local function rewards(row)
    local result = { string.format('%d mate XP', row.xp) }
    if row.gil > 0 then result[#result + 1] = string.format('%d gil', row.gil) end
    if row.quantity > 0 then
        result[#result + 1] = string.format('%d %s', row.quantity, itemNames[row.item] or ('item #' .. row.item))
    end
    return table.concat(result, ', ')
end

local function validSlot(value)
    local slot = tonumber(value)
    if slot and slot == math.floor(slot) and slot >= 1 and slot <= 6 then return slot end
end

local function status(player, slot)
    local assignments = HandheldVentures(player:getID())
    local count = 0
    for i = 1, 6 do
        local row = assignments[i]
        if row and (not slot or slot == i) then
            local when = row.seconds == 0 and 'ready to claim' or string.format('%d min left', math.ceil(row.seconds / 60))
            say(player, string.format('%d. %s: %s, %s (%s).', i, row.name, row.task, when, rewards(row)))
            count = count + 1
        end
    end
    if count == 0 then say(player, slot and 'This slot has no venture.' or 'No mates are on a venture.') end
end

xi.handheldSquad.ventureAway = function(player, slot)
    return HandheldVentures(player:getID())[slot] ~= nil
end

xi.handheldSquad.ventureSummary = function(row)
    return { task = row.task, seconds = row.seconds, rewards = rewards(row) }
end

-- The native transaction decides readiness and delivery, even if the timer
-- reaches zero between rendering a slot and pressing Claim.
xi.handheldSquad.ventureAction = function(player, action, slot, selection)
    local owner = player:getID()
    if action == 'claim' then
        local result = HandheldVentureClaim(owner, slot)
        local messages = {
            claimed = 'Mate XP awarded. Pick up the supplies or gil at your Delivery Box.',
            capped = 'Your mate waits at your level limit until your next limit break. Pick up the rest at your Delivery Box.',
            away = 'Your mate is still away. Check !venture status.',
            missing = 'No venture to claim for that slot.',
            mailbox = 'Your delivery queue is full. Collect earlier parcels, then claim again.',
            retry = 'The reward could not be delivered. The assignment can be claimed again.',
        }
        local done = result == 'claimed' or result == 'capped'
        if done then player:getData().handheldSquadMenu = nil end
        return done, messages[result] or 'Check !venture status before claiming again.'
    elseif action == 'start' then
        local task = type(selection) == 'string' and string.lower(selection) or ''
        local chosen
        for _, row in ipairs(HandheldVentureTasks()) do
            if row.task == task then chosen = row end
        end
        if not chosen then return false, 'Choose a task from !venture help.' end
        if xi.handheldSquad.isCalled(player, slot) then return false, 'Dismiss this mate before starting a venture.' end
        if not HandheldVentureStart(owner, slot, task) then
            return false, 'Choose a saved mate who is home and has no unclaimed venture.'
        end
        player:getData().handheldSquadMenu = nil
        return true, string.format('Slot %d left to %s for %d h. Use !venture claim %d when ready.', slot, task, chosen.seconds / 3600, slot)
    end
    return false, 'Use !venture help for commands and rewards.'
end

xi.handheldSquad.ventureCommand = function(player, action, slotText, selection)
    action = string.lower(action or '')
    local slot = validSlot(slotText)
    if action == '' or action == 'help' then
        say(player, '!venture start SLOT TASK | !venture status [SLOT] | !venture claim SLOT')
        for _, row in ipairs(HandheldVentureTasks()) do
            say(player, string.format('%s: %d h, %s.', row.task, row.seconds / 3600, rewards(row)))
        end
        return
    end
    if action == 'status' and (not slotText or slotText == '' or slot) then return status(player, slot) end
    if not slot then return say(player, 'Choose a saved slot from 1 through 6.') end
    local _, message = xi.handheldSquad.ventureAction(player, action, slot, selection)
    return say(player, message)
end

xi.module.registerCommand('venture', { cmdprops = { permission = 0, parameters = 'sss' }, onTrigger = xi.handheldSquad.ventureCommand })
