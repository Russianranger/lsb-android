-----------------------------------
-- Five named parties per character. A preset stores saved mates by roster slot.
-- Permanently releasing a mate deletes its places, so a later recruit in the same
-- slot never inherits them. Calling reuses the ordinary per-mate checks.
-----------------------------------
require('modules/module_utils')
xi.handheldSquad = xi.handheldSquad or {}
local squad = xi.handheldSquad
squad.actions, squad.reads, squad.chat = squad.actions or {}, squad.reads or {}, squad.chat or {}

local module = Module:new('handheld_squad_presets')
local maxPresets = 5
local currentVar = '[HHSquad]Preset'  -- The party that was summoned last
local callingVar = '[HHSquad]Calling' -- A party that is still being called. It outlives a zone line
local plainVar = '[HHSquad]Plain'     -- Bits 0-5: without saved outfits. Bits 6-11: without advanced rules

local function cleanName(name)
    local text = tostring(name or ''):gsub('[^%w %-%.&!]', ''):gsub('%s+', ' '):match('^%s*(.-)%s*$')
    return #text >= 1 and #text <= 20 and text or nil
end

local function bitFor(slot, offset) return bit.lshift(1, slot - 1 + offset) end

-- Whether a called mate uses its saved outfits and advanced rules.
squad.memberFlags = function(player, slot)
    local plain = player:getCharVar(plainVar)
    return bit.band(plain, bitFor(slot, 0)) == 0, bit.band(plain, bitFor(slot, 6)) == 0
end

squad.setMemberFlags = function(player, slot, gear, rules)
    local before = player:getCharVar(plainVar)
    local plain = bit.band(before, bit.bnot(bit.bor(bitFor(slot, 0), bitFor(slot, 6))))
    if not gear then plain = bit.bor(plain, bitFor(slot, 0)) end
    if not rules then plain = bit.bor(plain, bitFor(slot, 6)) end
    if plain ~= before then player:setCharVar(plainVar, plain) end
end

local function clock(seconds) return string.format('%d:%02d', math.floor(seconds / 60), seconds % 60) end

-- One sentence for a reason that stops the whole party, or nil.
local function blocked(player)
    if not player:isAlive() then return 'Recover from KO before calling a party.' end
    if player:inMogHouse() then return 'Leave the Mog House before calling a party.' end
    if player:isInEvent() then return 'Finish the current event before calling a party.' end
    if player:hasEnmity() then return 'Finish the fight before calling a party.' end
    if not player:canUseMisc(xi.zoneMisc.TRUST) then return 'Mates cannot be called in this area.' end
    if player:checkSoloPartyAlliance() == 2 then return 'Leave the alliance before calling a party.' end
    local leader = player:getPartyLeader()
    if leader and leader:getID() ~= player:getID() then return 'Only the party leader can call mates.' end
    if player:isSeekingParty() then return 'Turn off party seeking before calling a party.' end
    local joined = GetSystemTime() - player:getPartyLastMemberJoinedTime()
    if joined < 120 then return string.format('Someone joined recently. Mates can be called in %s.', clock(120 - joined)) end
end

-- What summoning would do. Nothing is dismissed before every member was checked.
local function preflight(player, roster, preset)
    local api = squad.api
    local check = { members = {}, leaving = {}, missing = {}, calls = {}, blocked = blocked(player) or '' }
    local wanted, others = {}, 1
    for _, member in pairs(player:getPartyWithTrusts()) do
        if member:getID() ~= player:getID() and not api.ownMate(player, member) then others = others + 1 end
    end
    local seats = 6 - others
    for _, member in ipairs(preset.members) do
        local mate = roster[member.slot]
        local row = { slot = member.slot, name = mate and mate.name or '?', job = api.jobs[member.main], sub = api.jobs[member.sub] or '', role = member.role,
            gear = member.gear, rules = member.rules, state = 'call', reason = '' }
        check.members[#check.members + 1] = row
        wanted[member.slot] = true
        local active = api.activeMate(player, member.slot)
        local fallen = squad.fallenSeconds(player, member.slot)
        if not mate then
            row.state, row.reason = 'missing', 'no longer saved'
        elseif api.away(player, member.slot) then
            row.state, row.reason = 'missing', 'away on a venture'
        elseif fallen > 0 then
            row.state, row.reason = 'missing', 'waiting for a Raise (' .. clock(fallen) .. ')'
        elseif not api.unlocked(player, member.main) then
            row.state, row.reason = 'missing', api.jobs[member.main] .. ' is not unlocked'
        elseif seats <= 0 then
            row.state, row.reason = 'missing', 'no free seat in the party'
        else
            seats = seats - 1
            if active and active:isAlive() and not HandheldMateWasReleased(active) then
                local same = mate.main == member.main and mate.sub == member.sub and mate.role == member.role
                row.state = same and 'active' or 'change'
                if not same then
                    row.reason = 'returns with the saved setup'
                    check.leaving[#check.leaving + 1] = mate.name
                end
            end
        end
        if row.state == 'missing' then
            check.missing[#check.missing + 1] = row.name .. ': ' .. row.reason
        elseif row.state ~= 'active' then
            check.calls[#check.calls + 1] = member
        end
    end
    check.others = {}
    for slot = 1, 6 do
        if not wanted[slot] and squad.isCalled(player, slot) then
            check.others[#check.others + 1] = slot
            check.leaving[#check.leaving + 1] = roster[slot] and roster[slot].name or 'Slot ' .. slot
        end
    end
    return check
end

squad.presetSummary = function(player, roster)
    local out = {}
    local current = player:getCharVar(currentVar)
    local saved = HandheldSquadPresets(player:getID())
    for number = 1, maxPresets do
        if saved[number] then
            local row = { preset = number, name = saved[number].name, current = number == current, members = {} }
            for _, member in ipairs(saved[number].members) do
                row.members[#row.members + 1] =
                {
                    slot = member.slot, name = roster[member.slot] and roster[member.slot].name or '?', job = squad.api.jobs[member.main],
                    sub = squad.api.jobs[member.sub] or '', role = member.role, gear = member.gear, rules = member.rules,
                }
            end
            out[#out + 1] = row
        end
    end
    return out
end

-----------------------------------
-- Calling one mate after another
-----------------------------------
squad.presetProgress = function(player)
    local run = player:getData().handheldCalling
    return run and { preset = run.preset, name = run.name, done = run.done, total = run.total } or nil
end

local function finish(player, run)
    player:getData().handheldCalling = nil
    player:setCharVar(callingVar, 0)
    -- The saved order decides later recalls and the artifact quest offer.
    local order = ''
    for _, member in ipairs(run.members) do
        if squad.api.activeMate(player, member.slot) then order = order .. member.slot end
    end
    player:setCharVar('[HHSquad]Recall', tonumber(order) or 0)
    if #run.failed == 0 then
        squad.api.say(player, string.format('%s is ready.', run.name))
    else
        squad.api.say(player, string.format('%s: %d of %d are here. %s Summon the party again to call only the missing mates.', run.name,
            run.total - #run.failed, run.total, table.concat(run.failed, ' ')))
    end
end

local function step(player, token)
    local run = player:getData().handheldCalling
    if not run or run.token ~= token then return end
    local member = run.queue[1]
    if not member then return finish(player, run) end
    local api = squad.api
    if api.activeMate(player, member.slot) and run.waits < 10 then
        run.waits = run.waits + 1 -- The previous setup is still leaving.
    else
        table.remove(run.queue, 1)
        run.waits = 0
        local mate = HandheldSquadRoster(player:getID())[member.slot]
        local ok, message = mate ~= nil, 'is no longer saved.'
        if ok and (mate.main ~= member.main or mate.sub ~= member.sub or mate.role ~= member.role) then
            ok = HandheldSquadSetProfile(player:getID(), member.slot, member.main, member.sub, member.role)
            mate.main, mate.sub, mate.role = member.main, member.sub, member.role
            message = 'could not change to the saved setup.'
        end
        if ok then
            squad.setMemberFlags(player, member.slot, member.gear, member.rules)
            ok, message = api.callMate(player, member.slot, mate)
        end
        if ok then
            run.done = run.done + 1
        else
            run.failed[#run.failed + 1] = (mate and mate.name or 'Slot ' .. member.slot) .. ': ' .. message
        end
        player:getData().handheldSquadMenu = nil
    end
    player:timer(1500, function(owner) step(owner, token) end)
end

local callSerial = 0
squad.actions.preset_call = function(player, roster, args)
    local number = args.preset or 0
    local preset = HandheldSquadPresets(player:getID())[number]
    if not preset or #preset.members == 0 then return false, 'This preset has no saved mates.' end
    if player:getData().handheldCalling then return false, 'A party is already being called.' end
    local check = preflight(player, roster, preset)
    if check.blocked ~= '' then return false, check.blocked, check end
    if #check.missing > 0 and not args.partial then
        return false, #check.missing == 1 and 'One mate is unavailable.' or #check.missing .. ' mates are unavailable.', check
    end
    if #check.missing == #preset.members then return false, 'None of these mates is available.', check end
    -- Everything was checked. Only this owner's personal mates ever leave.
    for _, slot in ipairs(check.others) do squad.api.dismissSlot(player, slot) end
    for _, member in ipairs(check.calls) do
        if squad.api.activeMate(player, member.slot) then squad.api.dismissSlot(player, member.slot) end
    end
    for _, row in ipairs(check.members) do
        if row.state == 'active' then squad.setMemberFlags(player, row.slot, row.gear, row.rules) end
    end
    callSerial = callSerial % 2147483647 + 1
    local token = callSerial
    player:setCharVar(currentVar, number)
    player:setCharVar(callingVar, number)
    local failed = {}
    for _, text in ipairs(check.missing) do failed[#failed + 1] = text .. '.' end
    player:getData().handheldCalling =
    {
        token = token, preset = number, name = preset.name, queue = check.calls, members = preset.members, failed = failed, waits = 0,
        done = #preset.members - #check.calls - #check.missing, total = #preset.members,
    }
    player:getData().handheldSquadMenu = nil
    step(player, token)
    return true, 'Calling ' .. preset.name .. '.'
end

squad.reads.preset_check = true
squad.actions.preset_check = function(player, roster, args)
    local preset = HandheldSquadPresets(player:getID())[args.preset or 0]
    if not preset then return false, 'This preset no longer exists.' end
    local check = preflight(player, roster, preset)
    check.preset, check.name = args.preset, preset.name
    check.calls, check.others = #check.calls, nil
    return true, '', check
end

-----------------------------------
-- Saving and editing
-----------------------------------
squad.actions.preset_save = function(player, roster, args)
    local number = args.preset or 0
    local saved = HandheldSquadPresets(player:getID())
    if number < 1 or number > maxPresets then return false, 'Choose one of the five presets.' end
    if saved[number] and not args.confirm then return false, string.format('Confirm to replace %s.', saved[number].name) end
    local name = cleanName(args.name) or saved[number] and saved[number].name or 'Party ' .. number
    local members = {}
    for digit in squad.api.recallOrder(player):gmatch('[1-6]') do
        local slot = tonumber(digit)
        local mate = roster[slot]
        if mate and #members < 5 then
            local gear, rules = squad.memberFlags(player, slot)
            members[#members + 1] = { slot = slot, main = mate.main, sub = mate.sub, role = mate.role, gear = gear, rules = rules }
        end
    end
    if #members == 0 then return false, 'Call the mates you want to save first.' end
    if not HandheldSquadSavePreset(player:getID(), number, name, members) then return false, 'The preset could not be saved.' end
    player:setCharVar(currentVar, number)
    return true, string.format('Saved %s with %d %s.', name, #members, #members == 1 and 'mate' or 'mates')
end

squad.actions.preset_rename = function(player, roster, args)
    local name = cleanName(args.name)
    if not name then return false, 'Use 1-20 letters, numbers or simple punctuation.' end
    if not HandheldSquadRenamePreset(player:getID(), args.preset or 0, name) then return false, 'This preset no longer exists.' end
    return true, 'Renamed to ' .. name .. '.'
end

squad.actions.preset_delete = function(player, roster, args)
    if not HandheldSquadDeletePreset(player:getID(), args.preset or 0) then return false, 'This preset no longer exists.' end
    if player:getCharVar(currentVar) == args.preset then player:setCharVar(currentVar, 0) end
    return true, 'Deleted the preset. Your mates stay on the roster.'
end

-- Edits one saved place: up, down, remove, gear or rules.
squad.actions.preset_order = function(player, roster, args)
    local number, index = args.preset or 0, args.index or 0
    local preset = HandheldSquadPresets(player:getID())[number]
    local members = preset and preset.members
    if not members or not members[index] then return false, 'This place no longer exists.' end
    if args.edit == 'up' or args.edit == 'down' then
        local other = index + (args.edit == 'up' and -1 or 1)
        if not members[other] then return false, 'This mate is already at the end of the order.' end
        members[index], members[other] = members[other], members[index]
    elseif args.edit == 'remove' then
        if #members == 1 then return false, 'Delete the preset to remove its last mate.' end
        table.remove(members, index)
    elseif args.edit == 'gear' then
        members[index].gear = not members[index].gear
    elseif args.edit == 'rules' then
        members[index].rules = not members[index].rules
    else
        return false, 'Unknown preset change.'
    end
    if not HandheldSquadSavePreset(player:getID(), number, preset.name, members) then return false, 'The preset could not be saved.' end
    return true, 'Saved.'
end

squad.chat.preset = function(player, verb, numberText, name)
    local roster = HandheldSquadRoster(player:getID())
    local number = tonumber(numberText)
    verb = string.lower(verb or '')
    if tonumber(verb) then verb, number = 'call', tonumber(verb) end
    local actions = { save = 'preset_save', call = 'preset_call', delete = 'preset_delete', rename = 'preset_rename' }
    if not actions[verb] or not number or number ~= math.floor(number) then
        local any
        for _, preset in ipairs(squad.presetSummary(player, roster)) do
            local names = {}
            for _, member in ipairs(preset.members) do names[#names + 1] = member.name .. ' ' .. member.job end
            squad.api.say(player, string.format('%d. %s: %s', preset.preset, preset.name, table.concat(names, ', ')))
            any = true
        end
        return squad.api.say(player, any and 'Use !squad preset call 1, or save, rename and delete.' or 'Call your mates, then use !squad preset save 1 NAME.')
    end
    -- Typing the command again is the confirmation that chat can offer.
    local data = player:getData()
    local key = verb .. number
    local confirmed = data.handheldPresetConfirm == key
    local ok, message, check = squad.actions[actions[verb]](player, roster, { preset = number, name = name, confirm = confirmed, partial = confirmed })
    data.handheldPresetConfirm = not ok and (verb == 'save' or verb == 'call') and key or nil
    squad.api.say(player, message)
    if check and #check.missing > 0 and not ok then
        for _, text in ipairs(check.missing) do squad.api.say(player, text .. '.') end
        squad.api.say(player, 'Repeat the command to call the others.')
    end
end

-- A zone line ends the sequence. Mates that had joined follow normally. The rest
-- are named once, and another summon only calls those.
module:addOverride('xi.player.onGameIn', function(player, firstLogin, zoning)
    super(player, firstLogin, zoning)
    local number = player:getCharVar(callingVar)
    if number == 0 then return end
    player:setCharVar(callingVar, 0)
    if not zoning then return end
    player:timer(9000, function(owner)
        local preset = HandheldSquadPresets(owner:getID())[number]
        if not preset or owner:getData().handheldCalling then return end
        local missing = {}
        local roster = HandheldSquadRoster(owner:getID())
        for _, member in ipairs(preset.members) do
            if roster[member.slot] and not squad.isCalled(owner, member.slot) then missing[#missing + 1] = roster[member.slot].name end
        end
        if #missing > 0 then
            squad.api.say(owner, string.format('Zoning interrupted %s. Still missing: %s. Summon the party again to call only those.', preset.name, table.concat(missing, ', ')))
        end
    end)
end)

return module
