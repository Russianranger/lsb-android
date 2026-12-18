-----------------------------------
-- Persistent personal companions for the local server. All gameplay runs in xi_map.
-----------------------------------
require('modules/module_utils')
require('scripts/globals/gambits')
require('scripts/globals/trust')

local module = Module:new('handheld_personal_squad')
local jobs = { 'WAR', 'MNK', 'WHM', 'BLM', 'RDM', 'THF', 'PLD', 'DRK', 'BST', 'BRD', 'RNG', 'SAM', 'NIN', 'DRG', 'SMN', 'BLU', 'COR', 'PUP', 'DNC', 'SCH' }
-- Spell IDs identify stock Trust combat scripts and client appearances. SMN and
-- BLU have no matching stock Trust. Nashmeira provides a non-passive melee base.
local templates = { 897, 933, 898, 896, 952, 901, 902, 906, 943, 911, 940, 900, 918, 915, 923, 923, 967, 923, 945, 968 }
-- The stock templates disallow these alternate named Trusts in the same party.
local alternate = { [933] = 1006, [896] = 1019, [906] = 1010, [900] = 1005, [923] = 1012, [945] = 1013 }
local slotNames = { [0] = 'main', 'sub', 'ranged', 'ammo', 'head', 'body', 'hands', 'legs', 'feet', 'neck', 'waist', 'ear1', 'ear2', 'ring1', 'ring2', 'back' }
local roles = { auto = true, tank = true, damage = true, healer = true, support = true }
local jobIds = {}
for id, name in ipairs(jobs) do
    jobIds[name] = id
end

local recallVar = '[HHSquad]Recall'
local listener = 'HANDHELD_SQUAD_XP'
local callSerial = 0
xi.handheldSquad = xi.handheldSquad or {}

local function say(player, message)
    player:printToPlayer('[Squad] ' .. message)
end

local function progress(mate, job)
    return mate.jobs[job] or { level = 1, xp = 0, needed = nil }
end

local function ownMate(player, member)
    return member:getObjType() == xi.objType.TRUST and member:getLocalVar('HANDHELD_MATE') == player:getID()
end

local function activeMate(player, slot)
    for _, member in pairs(player:getPartyWithTrusts()) do
        if ownMate(player, member) and member:getLocalVar('HH_SLOT') == slot then
            return member
        end
    end
end

-- Each digit is one unique slot in party order. A pre-upgrade single-slot
-- value already has this format. Six slots fit in an ordinary integer charvar.
local function recallOrder(player)
    local value = player:getCharVar(recallVar)
    return value == 0 and '' or tostring(value)
end

-- Only artifact quest scripts call this. Prefer the player's own main job,
-- then eligible personal mates in the order in which they were called.
xi.handheldSquad.firstArtifactJob = function(player, minimumLevel, accepts)
    local level, main = player:getMainLvl(), player:getMainJob()
    if level < minimumLevel then return nil end
    if accepts(main) then return main end

    local order = recallOrder(player)
    if order == '' then return nil end
    local members = {}
    if not player:canUseMisc(xi.zoneMisc.TRUST) and bit.band(player:getZone():getTypeMask(), xi.zoneType.CITY) ~= 0 then
        -- An already called party travels through cities where Trusts cannot
        -- spawn. Its saved jobs cannot be edited or sent away until dismissed.
        -- Read once per visit, even for an NPC shared by fifteen quest scripts.
        local data = player:getData()
        if not data.handheldArtifactParty then
            local awaySlots = HandheldVentures(player:getID())
            local party = {}
            for slot, mate in pairs(HandheldSquadRoster(player:getID())) do
                if not awaySlots[slot] and order:find(tostring(slot), 1, true) then
                    party[slot] = { job = mate.main, level = progress(mate, mate.main).level }
                end
            end
            data.handheldArtifactParty = party
        end
        members = data.handheldArtifactParty
    else
        for _, mate in pairs(player:getPartyWithTrusts()) do
            if ownMate(player, mate) and mate:isAlive() and not HandheldMateWasReleased(mate) and mate:getZoneID() == player:getZoneID() then
                members[mate:getLocalVar('HH_SLOT')] = { job = mate:getMainJob(), level = mate:getMainLvl() }
            end
        end
    end
    for digit in order:gmatch('[1-6]') do
        local mate = members[tonumber(digit)]
        if mate and mate.level >= minimumLevel and accepts(mate.job) then return mate.job end
    end
    return nil
end

xi.handheldSquad.meetsArtifactJob = function(player, job, minimumLevel)
    return xi.handheldSquad.firstArtifactJob(player, minimumLevel or 1, function(candidate)
        return candidate == job
    end) ~= nil
end

local function forgetSlot(player, slot)
    local order, removed = recallOrder(player):gsub(tostring(slot), '')
    if removed > 0 then player:setCharVar(recallVar, tonumber(order) or 0) end
end

xi.handheldSquad.isCalled = function(player, slot)
    return activeMate(player, slot) ~= nil or recallOrder(player):find(tostring(slot), 1, true) ~= nil
end

local function away(player, slot)
    return xi.handheldSquad.ventureAway and xi.handheldSquad.ventureAway(player, slot)
end

local function unlocked(player, job)
    return job and (job <= 6 or player:hasJob(job))
end

-- Only a called mate installs this listener. The engine sends the actual monster
-- and the owner's final EXP award. No scan of other zones or periodic DB writes.
local function gainExperience(player, mob, gain)
    if not mob or not gain or gain <= 0 then
        return
    end
    for _, mate in pairs(player:getPartyWithTrusts()) do
        if ownMate(player, mate) and mate:isAlive() and not HandheldMateWasReleased(mate) and mate:getLocalVar('HH_LEVEL') < 75 and
            mate:getZoneID() == mob:getZoneID() and mate:checkDistance(mob) < 100 then
            local level = HandheldSquadGainXp(player:getID(), mate:getLocalVar('HH_SLOT'), mate:getMainJob(), gain)
            if level > mate:getLocalVar('HH_LEVEL') then
                mate:setLocalVar('HH_LEVEL', level)
                say(player, string.format('%s reached %s %d. Their new stats apply on the next call.', mate:getPacketName(), jobs[mate:getMainJob()], level))
            end
        end
    end
end

local function removeIdleListener(player)
    for slot = 1, 6 do
        if player:getLocalVar('HH_CALL' .. slot) ~= 0 then return end
    end
    player:removeListener(listener)
    player:setLocalVar('HH_XP_LISTENER', 0)
end

local function healing(mate, threshold)
    mate:addGambit(ai.t.PARTY, { ai.c.HPP_LT, threshold }, { ai.r.MA, ai.s.HIGHEST, xi.magic.spellFamily.CURE })
end

local function blueMagic(mate, role)
    local function spell(target, condition, value, id, cooldown)
        if HandheldCanCastSpell(mate, id) then
            mate:addGambit(target, { condition, value }, { ai.r.MA, ai.s.SPECIFIC, id }, cooldown)
        end
    end
    -- The spell container applies the pinned database's job level restrictions.
    if role ~= 'damage' then
        spell(ai.t.PARTY, ai.c.HPP_LT, 65, 593, 3) -- Magic Fruit
        spell(ai.t.PARTY, ai.c.HPP_LT, 65, 578, 3) -- Wild Carrot
        spell(ai.t.SELF, ai.c.HPP_LT, 60, 549, 3)  -- Pollen
    end
    for _, id in ipairs({ 611, 560, 554, 569, 623, 529, 597, 577 }) do
        spell(ai.t.TARGET, ai.c.ALWAYS, 0, id, 12)
    end
end

local function dances(mate, level, role, mainDancer)
    -- HIGHEST_WALTZ checks the dancer's current TP and main level, then aims
    -- the highest affordable tier at the injured ally. It cannot rank /DNC.
    if mainDancer and level >= 15 then
        local threshold = role == 'healer' and 82 or (role == 'damage' and 40 or 65)
        mate:addGambit(ai.t.PARTY, { ai.c.HPP_LT, threshold }, { ai.r.JA, ai.s.HIGHEST_WALTZ, xi.ja.CURING_WALTZ })
    end
    if level >= 5 then
        local samba, tp = xi.ja.DRAIN_SAMBA, 100
        if level >= 45 and (role == 'support' or role == 'damage') then
            samba, tp = xi.ja.HASTE_SAMBA, 350
        elseif level >= 65 then
            samba, tp = xi.ja.DRAIN_SAMBA_III, 400
        elseif level >= 35 then
            samba, tp = xi.ja.DRAIN_SAMBA_II, 250
        end
        mate:addGambit(ai.t.SELF, { { ai.c.NO_SAMBA, 0 }, { ai.c.TP_GTE, tp } }, { ai.r.JA, ai.s.SPECIFIC, samba })
    end
    if level >= 20 then
        -- Check the dancer's TP, then use the step on its combat target.
        mate:addGambit(ai.t.TRIGGER_SELF_ACTION_TARGET, { ai.c.TP_GTE, 100 }, { ai.r.JA, ai.s.SPECIFIC, xi.ja.QUICKSTEP }, 20)
    end
end

local function scholar(mate, role)
    local level = mate:getMainLvl()
    local white = role == 'healer' or role == 'support'
    if level >= 10 then
        local arts = white and xi.effect.LIGHT_ARTS or xi.effect.DARK_ARTS
        local addendum = white and xi.effect.ADDENDUM_WHITE or xi.effect.ADDENDUM_BLACK
        mate:addGambit(ai.t.SELF, { { ai.c.NOT_STATUS, arts }, { ai.c.NOT_STATUS, addendum } },
            { ai.r.JA, ai.s.SPECIFIC, white and xi.ja.LIGHT_ARTS or xi.ja.DARK_ARTS })
        if white or level >= 30 then
            mate:addGambit(ai.t.SELF, { ai.c.STATUS, arts },
                { ai.r.JA, ai.s.SPECIFIC, white and xi.ja.ADDENDUM_WHITE or xi.ja.ADDENDUM_BLACK })
        end
    end
    -- Family selectors read the spell list built from the mate's actual jobs
    -- at the effective level. Adelheid's scripted, unconditional Stun is omitted.
    if role == 'auto' or role == 'damage' then
        healing(mate, role == 'damage' and 40 or 65)
    end
    if white then
        mate:addGambit(ai.t.PARTY, { { ai.c.HPP_LT, 80 }, { ai.c.NOT_STATUS, xi.effect.REGEN } }, { ai.r.MA, ai.s.HIGHEST, xi.magic.spellFamily.REGEN })
    end
    if level >= 41 then
        mate:addGambit(ai.t.SELF, { ai.c.NO_STORM, 0 }, { ai.r.MA, ai.s.STORM_DAY, 0 })
    end
    if not white and HandheldCanCastSpell(mate, xi.magic.spell.STONE) then
        if level >= 18 then
            mate:addGambit(ai.t.TARGET, { ai.c.NOT_STATUS, xi.effect.HELIX }, { ai.r.MA, ai.s.HELIX_DAY, 0 })
        end
        mate:addGambit(ai.t.TARGET, { ai.c.ALWAYS, 0 }, { ai.r.MA, ai.s.BEST_AGAINST_TARGET, 0 }, 8)
        mate:addGambit(ai.t.TARGET, { ai.c.ALWAYS, 0 }, { ai.r.MA, ai.s.HIGHEST, xi.magic.spellFamily.STONE }, 8)
    end
end

local function applyRole(mate, job, sub, role)
    if role ~= 'auto' or job == xi.job.DNC or job == xi.job.SCH then
        mate:removeAllGambits()
        mate:setAutoAttackEnabled(true)
        mate:setMobMod(xi.mobMod.TRUST_DISTANCE, xi.trust.movementType.MELEE)
        if job == xi.job.DNC then
            dances(mate, mate:getMainLvl(), role, true)
        end
        if role == 'tank' then
            if (job == 1 and mate:getMainLvl() >= 5) or (sub == 1 and mate:getSubLvl() >= 5) then
                mate:addGambit(ai.t.SELF, { ai.c.NOT_HAS_TOP_ENMITY, 0 }, { ai.r.JA, ai.s.SPECIFIC, xi.ja.PROVOKE })
            end
            if HandheldCanCastSpell(mate, xi.magic.spell.FLASH) then
                mate:addGambit(ai.t.TARGET, { ai.c.NOT_STATUS, xi.effect.FLASH }, { ai.r.MA, ai.s.SPECIFIC, xi.magic.spell.FLASH }, 30)
            end
            healing(mate, 45)
        elseif role == 'healer' or role == 'support' then
            if job ~= xi.job.DNC and (job ~= xi.job.SCH or HandheldCanCastSpell(mate, xi.magic.spell.CURE)) then
                mate:setMobMod(xi.mobMod.TRUST_DISTANCE, xi.trust.movementType.MID_RANGE)
            end
            healing(mate, role == 'healer' and 82 or 58)
            mate:addGambit(ai.t.PARTY, { ai.c.NOT_STATUS, xi.effect.PROTECT }, { ai.r.MA, ai.s.HIGHEST, xi.magic.spellFamily.PROTECT })
            if HandheldCanCastSpell(mate, xi.magic.spell.HASTE) then
                mate:addGambit(ai.t.PARTY, { ai.c.NOT_STATUS, xi.effect.HASTE }, { ai.r.MA, ai.s.SPECIFIC, xi.magic.spell.HASTE })
            end
            if job == 10 then
                mate:addGambit(ai.t.SELF, { ai.c.NOT_STATUS, xi.effect.MARCH }, { ai.r.MA, ai.s.HIGHEST, xi.magic.spellFamily.MARCH })
            end
        elseif role == 'damage' and job == 4 then
            mate:addGambit(ai.t.TARGET, { ai.c.ALWAYS, 0 }, { ai.r.MA, ai.s.BEST_AGAINST_TARGET, 0 }, 8)
        end
    elseif job == 15 and (sub == 3 or sub == 5) then
        healing(mate, 75)
    end
    if job == 16 then
        blueMagic(mate, role)
    elseif job == xi.job.SCH then
        scholar(mate, role)
    end
    if sub == xi.job.DNC then dances(mate, mate:getSubLvl(), role, false) end
end

-- manual is true for a single call by the player. It always uses the mate's own
-- outfits and rules. A preset and a recall after zoning keep their saved choice.
local function callMate(player, slot, mate, manual)
    if away(player, slot) then return false, 'This mate is away on a venture.' end
    local waiting = xi.handheldSquad.fallenSeconds and xi.handheldSquad.fallenSeconds(player, slot) or 0
    if waiting > 0 then
        return false, string.format('%s is waiting for a Raise. Cast one, or call again in %d:%02d.', mate.name, math.floor(waiting / 60), waiting % 60)
    end
    if not player:isAlive() or player:inMogHouse() or player:hasEnmity() then
        return false, 'Call your mate outside the Mog House while alive and free of enmity.'
    end
    local leader = player:getPartyLeader()
    if player:checkSoloPartyAlliance() == 2 or (leader and leader:getID() ~= player:getID()) or #player:getPartyWithTrusts() >= 6 then
        return false, 'Call as party leader or solo, with room in your party.'
    end
    if activeMate(player, slot) then
        return false, 'This mate is already in your party or is leaving it.'
    end
    local order = recallOrder(player)
    local remembered = order:find(tostring(slot), 1, true)
    if not remembered and #order >= 5 then return false, 'Five mates are already selected. Use !squad dismiss SLOT first.' end
    -- This check is shared with normal FFXI Trust spells. It includes the area's
    -- Trust flag, battlefield and key-item rules, party size and recent joins.
    -- Recruiting an independent companion doesn't grant or consume a Trust spell.
    local template = templates[mate.main]
    local spell = GetSpell(template)
    if not spell or xi.trust.canCast(player, spell, alternate[template], true) ~= 0 then
        return false, 'Normal Trust summoning rules prevent a call here or at this time.'
    end
    local ownLevel = progress(mate, mate.main).level
    local level = math.min(75, ownLevel, player:getMainLvl())
    local sub, subLevel = 0, 0
    if mate.sub > 0 and (player:hasJob(0) or player:getMainLvl() >= 18 or ownLevel >= 18) then
        subLevel = math.min(progress(mate, mate.sub).level, math.floor(level / 2))
        if subLevel > 0 then sub = mate.sub end
    end
    if manual and xi.handheldSquad.setMemberFlags then xi.handheldSquad.setMemberFlags(player, slot, true, true) end
    local useGear, useRules = true, true
    if xi.handheldSquad.memberFlags then useGear, useRules = xi.handheldSquad.memberFlags(player, slot) end
    mate.useGear, mate.useRules = useGear, useRules
    -- Revalidate saved equipment against the effective level after level sync.
    local outfit = {}
    for index, id in pairs(useGear and mate.gear or {}) do
        if HandheldCanEquip(id, mate.main, level, index) then outfit[index] = id end
    end
    local trust = SpawnHandheldMate(player, template, mate.name, mate.main, level, sub, subLevel, outfit, slot)
    if not trust then return false, 'The map could not call this mate here.' end
    trust:setLocalVar('HH_LEVEL', ownLevel)
    applyRole(trust, mate.main, sub, mate.role)
    -- Behaviour, situational outfits and advanced rules from tactics.lua. A mate
    -- without any saved choice keeps exactly the role installed above.
    if xi.handheldSquad.prepareMate then xi.handheldSquad.prepareMate(player, slot, mate, trust, outfit, level) end
    if player:getLocalVar('HH_XP_LISTENER') == 0 then
        player:addListener('EXPERIENCE_POINTS', listener, gainExperience)
        player:setLocalVar('HH_XP_LISTENER', 1)
    end
    if not remembered then player:setCharVar(recallVar, tonumber(order .. slot)) end
    callSerial = callSerial % 2147483647 + 1
    local token = callSerial
    player:setLocalVar('HH_CALL' .. slot, token)
    local function forget(entity)
        -- A dead Trust detaches from its master before the engine emits DEATH.
        local owner = entity:getMaster() or GetPlayerByID(entity:getLocalVar('HANDHELD_MATE'))
        if owner and owner:getZoneID() == entity:getZoneID() and owner:getLocalVar('HH_CALL' .. slot) == token then
            owner:setLocalVar('HH_CALL' .. slot, 0)
            forgetSlot(owner, slot)
            removeIdleListener(owner)
        end
    end
    trust:addListener('DEATH', 'HANDHELD_SQUAD_FALL', function(entity)
        local owner = entity:getMaster() or GetPlayerByID(entity:getLocalVar('HANDHELD_MATE'))
        forget(entity)
        if owner and xi.handheldSquad.mateFell then xi.handheldSquad.mateFell(owner, slot, entity) end
    end)
    trust:addListener('HANDHELD_MATE_RELEASE', 'HANDHELD_SQUAD_RELEASE', forget)
    return true, string.format('%s joined you as %s %d (%s).', mate.name, jobs[mate.main], level, mate.role)
end

local function describe(player, slot, mate)
    local p = progress(mate, mate.main)
    say(player, string.format('%d. %s  %s %d%s  XP %d%s  role %s', slot, mate.name, jobs[mate.main], p.level,
        mate.sub > 0 and ('/' .. jobs[mate.sub]) or '', p.xp, p.needed and p.needed > 0 and ('/' .. p.needed) or '', mate.role))
end

local function help(player)
    say(player, '!squad new NAME JOB [level] | list | call SLOT | dismiss [SLOT]. Save six mates, call up to five.')
    say(player, '!squad job SLOT JOB | sub SLOT JOB/none | role SLOT auto/tank/damage/healer/support.')
    say(player, '!squad equip SLOT copies eligible worn gear. !squad unequip SLOT clears copied gear for this job.')
    say(player, '!squad gear SLOT shows gear. !squad levels SLOT lists trained jobs.')
    say(player, '!squad release SLOT NAME permanently removes a saved mate and frees their slot.')
    say(player, '!squad preset [save|call|delete] 1-5 [NAME] keeps five parties. !squad order SLOT ws|spell|ability NAME asks once.')
    if xi.handheldSquad.ventureCommand then say(player, '!squad venture status | start SLOT TASK | claim SLOT.') end
end

local function recruit(player, roster, name, jobName, level)
    local job = jobIds[string.upper(jobName)]
    if not name:match('^[A-Za-z]+$') or #name < 3 or #name > 15 or not unlocked(player, job) then
        return false, 'Use 3-15 letters and an unlocked job through SCH.'
    end
    if not level or level ~= math.floor(level) or level < 1 or level > math.min(12, player:getMainLvl()) then
        return false, 'Starting level must be between 1 and your level, up to 12.'
    end
    local free
    for i = 1, 6 do
        if roster[i] and roster[i].name:lower() == name:lower() then return false, 'That name is already on your roster.' end
        if not free and not roster[i] then free = i end
    end
    if not free then return false, 'All six saved slots are occupied.' end
    if not HandheldSquadCreate(player:getID(), free, name, job, level) then return false, 'The mate could not be saved.' end
    -- A replacement can have the same name, job, and slot as a released mate.
    player:getData().handheldSquadMenu = nil
    player:setCharVar('[HHSquad]Fallen' .. free, 0)
    if xi.handheldSquad.setMemberFlags then xi.handheldSquad.setMemberFlags(player, free, true, true) end
    return true, 'Saved ' .. name .. '.', free
end

local function dismissSlot(player, slot)
    if not xi.handheldSquad.isCalled(player, slot) then return false, 'This mate is not called.' end
    forgetSlot(player, slot)
    player:setLocalVar('HH_CALL' .. slot, 0)
    DismissHandheldMate(player, slot)
    removeIdleListener(player)
    return true, string.format('Dismissed personal mate in slot %d.', slot)
end

local function dismissAll(player)
    player:setCharVar(recallVar, 0)
    for slot = 1, 6 do player:setLocalVar('HH_CALL' .. slot, 0) end
    DismissHandheldMate(player)
    removeIdleListener(player)
    return 'Your personal mates have been dismissed.'
end

local function trainedLevels(mate)
    local parts = {}
    for id, name in ipairs(jobs) do
        if mate.jobs[id] or id == mate.main then parts[#parts + 1] = name .. ' ' .. progress(mate, id).level end
    end
    return table.concat(parts, ', ')
end

local function gearLabels(mate, showNames)
    local parts = {}
    for index = 0, 15 do
        local id = mate.gear[index]
        if id then
            local item = showNames and GetItemByID(id)
            local label = item and item:getName():gsub('_', ' ') or tostring(id)
            parts[#parts + 1] = slotNames[index] .. '=' .. label
        end
    end
    return parts
end

local editField = { job = 'job', sub = 'job', role = 'role', release = 'name' }

-- Chat and touch use exactly the same storage and gameplay checks. A change
-- through chat must invalidate open companion forms, even for identical gear.
local function editMate(player, slot, mate, action, value)
    if xi.handheldSquad.isCalled(player, slot) then return false, 'Dismiss this mate before changing their setup.' end
    if away(player, slot) then return false, 'This mate is away on a venture.' end
    if action == 'release' then
        if type(value) ~= 'string' or value:lower() ~= mate.name:lower() then
            return false, 'To permanently remove this mate and their progress, enter !squad release ' .. slot .. ' ' .. mate.name .. '.'
        end
        if not HandheldSquadRelease(player:getID(), slot, mate.name) then return false, 'The mate could not be removed.' end
        player:getData().handheldSquadMenu = nil
        return true, mate.name .. ' has left your saved squad.'
    elseif action == 'equip' or action == 'unequip' then
        local gear, count = {}, 0
        if action == 'equip' then
            for index = 0, 15 do
                local id = player:getEquipID(index)
                if id > 0 and HandheldCanEquip(id, mate.main, progress(mate, mate.main).level, index) then
                    gear[index] = id
                    count = count + 1
                end
            end
            if count == 0 then return false, 'No worn items are eligible for this job and level. Your saved gear was kept.' end
        end
        if not HandheldSquadSetGear(player:getID(), slot, mate.main, gear) then return false, 'The outfit could not be saved.' end
        player:getData().handheldSquadMenu = nil
        if action == 'unequip' then return true, 'Restored template gear for ' .. jobs[mate.main] .. '.' end
        return true, string.format('Saved %d eligible base items from your current outfit for %s.', count, jobs[mate.main])
    end
    local main, sub, role = mate.main, mate.sub, mate.role
    if action == 'role' then
        role = string.lower(value or '')
        if not roles[role] then return false, 'Roles are auto, tank, damage, healer and support. Auto uses the job template.' end
    elseif action == 'job' or action == 'sub' then
        local job = jobIds[string.upper(value or '')]
        if action == 'sub' and string.lower(value or '') == 'none' then
            sub = 0
        elseif not unlocked(player, job) then
            return false, 'Choose an unlocked job between WAR and SCH.'
        elseif action == 'job' then
            main = job
            if sub == job then sub = 0 end
        elseif main == job then
            return false, 'Main and support jobs must differ.'
        else
            sub = job
        end
    else
        return false, 'Unknown squad action.'
    end
    if not HandheldSquadSetProfile(player:getID(), slot, main, sub, role) then return false, 'The change could not be saved.' end
    mate.main, mate.sub, mate.role = main, sub, role
    player:getData().handheldSquadMenu = nil
    return true, 'Updated ' .. mate.name .. '.'
end

-- Presets, tactics and gear build on the same checks as chat and touch.
xi.handheldSquad.api =
{
    jobs = jobs, jobIds = jobIds, roles = roles, slotNames = slotNames, say = say, progress = progress, ownMate = ownMate,
    activeMate = activeMate, recallOrder = recallOrder, forgetSlot = forgetSlot, away = away, unlocked = unlocked,
    callMate = callMate, dismissSlot = dismissSlot, dismissAll = dismissAll,
}
-- action -> function(player, roster, args, snapshot): ok, message, data
xi.handheldSquad.actions = xi.handheldSquad.actions or {}
-- Actions that only read never need a matching roster revision.
xi.handheldSquad.reads = xi.handheldSquad.reads or {}
-- name -> function(player, words): true when the chat command was handled
xi.handheldSquad.chat = xi.handheldSquad.chat or {}

local function command(player, action, arg, value, extra)
    action = string.lower(action or '')
    local extension = xi.handheldSquad.chat[action]
    if extension then return extension(player, arg, value, extra) end
    if action == 'help' then return help(player) end
    if action == 'venture' and xi.handheldSquad.ventureCommand then
        return xi.handheldSquad.ventureCommand(player, arg, value, extra)
    end
    if action == 'dismiss' then
        if arg and arg ~= '' and arg:lower() ~= 'all' then
            local slot = tonumber(arg)
            if not slot or slot ~= math.floor(slot) or slot < 1 or slot > 6 then return say(player, 'Use !squad dismiss [SLOT].') end
            local _, message = dismissSlot(player, slot)
            return say(player, message)
        end
        return say(player, dismissAll(player))
    end
    local roster = HandheldSquadRoster(player:getID())
    if action == '' or action == 'list' then
        if next(roster) == nil then return help(player) end
        for slot = 1, 6 do
            if roster[slot] then describe(player, slot, roster[slot]) end
        end
        return
    end
    if action == 'new' then
        local level = (not extra or extra == '') and 1 or tonumber(extra)
        local ok, message, slot = recruit(player, roster, arg or '', value or '', level)
        if ok then message = message .. string.format(' Use !squad call %d.', slot) end
        return say(player, message)
    end
    local slot = (not arg or arg == '') and 1 or tonumber(arg)
    local mate = slot and roster[slot]
    if not mate then return say(player, 'Choose a saved slot from !squad list.') end
    if action == 'call' then
        local _, message = callMate(player, slot, mate, true)
        return say(player, message)
    elseif action == 'levels' then
        return say(player, trainedLevels(mate) .. '. Other accessible jobs start at 1.')
    elseif action == 'gear' then
        local parts = gearLabels(mate, false)
        if #parts == 0 then return say(player, 'Template gear. Use !squad equip SLOT to copy eligible worn equipment.') end
        for i = 1, #parts, 5 do say(player, table.concat(parts, ', ', i, math.min(i + 4, #parts))) end
        return
    end
    if not editField[action] and action ~= 'equip' and action ~= 'unequip' then return help(player) end
    local ok, message = editMate(player, slot, mate, action, value)
    if ok and (action == 'job' or action == 'sub' or action == 'role') then return describe(player, slot, mate) end
    return say(player, message)
end

xi.module.registerCommand('squad', { cmdprops = { permission = 0, parameters = 'ssss' }, onTrigger = command })

-- Revisions cover inputs to the menu actions. XP can change during combat
-- without invalidating a tap. The transport also binds requests to the launch
-- session; the per-entity cache disappears when that character leaves the map.
local menuSerial = 0
local function menuSnapshot(player, roster)
    local jobsAllowed, slots, actors = {}, {}, {}
    for id, name in ipairs(jobs) do
        if unlocked(player, id) then jobsAllowed[#jobsAllowed + 1] = name end
    end
    for _, member in pairs(player:getPartyWithTrusts()) do
        if ownMate(player, member) then actors[member:getLocalVar('HH_SLOT')] = member end
    end
    local level = player:getMainLvl()
    local order = recallOrder(player)
    local assignments = HandheldVentures(player:getID())
    local fields = { player:getZoneID(), level, order, table.concat(jobsAllowed, ',') }
    for slot = 1, 6 do
        local mate = roster[slot]
        if mate then
            local state = 'ready'
            if actors[slot] then
                state = (HandheldMateWasReleased(actors[slot]) or not actors[slot]:isAlive()) and 'leaving' or 'active'
            elseif assignments[slot] then
                state = 'away'
            elseif order:find(tostring(slot), 1, true) then
                state = 'pending'
            end
            local trained = progress(mate, mate.main)
            local fallen = xi.handheldSquad.fallenSeconds and xi.handheldSquad.fallenSeconds(player, slot) or 0
            slots[#slots + 1] = {
                fallen = fallen,
                slot = slot, name = mate.name, mainJob = jobs[mate.main], subJob = jobs[mate.sub] or '',
                role = mate.role, level = trained.level, xp = trained.xp, needed = trained.needed or mate.initialXpNeeded, state = state,
                levels = trainedLevels(mate), gear = next(mate.gear) and table.concat(gearLabels(mate, true), ', ') or 'Template gear',
                venture = assignments[slot] and xi.handheldSquad.ventureSummary(assignments[slot]),
            }
            fields[#fields + 1] = table.concat({ slot, mate.name, mate.main, mate.sub, mate.role, state,
                player:getLocalVar('HH_CALL' .. slot), assignments[slot] and assignments[slot].task or '', fallen > 0 and 'fallen' or '' }, ',')
        end
    end
    local key = table.concat(fields, '|')
    local data = player:getData()
    if not data.handheldSquadMenu or data.handheldSquadMenu.key ~= key then
        menuSerial = menuSerial + 1
        data.handheldSquadMenu = { key = key, revision = string.format('%d-%d', player:getID(), menuSerial) }
    end
    local tasks = {}
    for _, task in ipairs(HandheldVentureTasks()) do
        tasks[#tasks + 1] = xi.handheldSquad.ventureSummary(task)
    end
    return {
        extended = true, tasks = tasks, presets = xi.handheldSquad.presetSummary and xi.handheldSquad.presetSummary(player, roster) or {},
        calling = xi.handheldSquad.presetProgress and xi.handheldSquad.presetProgress(player) or nil,
        character = { id = player:getID(), name = player:getName(), level = level },
        revision = data.handheldSquadMenu.revision, jobs = jobsAllowed, slots = slots, maxStartLevel = math.min(level, 12),
    }
end

-- Called on the map thread with the authenticated live character. Ordinary
-- chat and this menu share the same recruitment, Trust and dismissal paths.
xi.handheldSquad.menuRequest = function(player, action, args)
    local roster = HandheldSquadRoster(player:getID())
    local snapshot = menuSnapshot(player, roster)
    if action == 'list' then return { ok = true, message = '', roster = snapshot } end
    local extension = xi.handheldSquad.actions[action]
    if extension and xi.handheldSquad.reads[action] then
        local ok, message, data = extension(player, roster, args or {}, snapshot)
        return { ok = ok, message = message or '', roster = snapshot, data = data }
    end
    if type(args) ~= 'table' or args.revision ~= snapshot.revision then
        return { ok = false, message = 'Your squad changed. Check the refreshed roster and try again.', roster = snapshot }
    end
    if extension then
        local ok, message, data = extension(player, roster, args, snapshot)
        return { ok = ok, message = message or '', roster = menuSnapshot(player, HandheldSquadRoster(player:getID())), data = data }
    end
    local ok, message = false, 'Unknown squad action.'
    if action == 'new' then
        local level = args.level
        if level == nil then level = 1 end
        if type(args.name) == 'string' and type(args.job) == 'string' and type(level) == 'number' then
            ok, message = recruit(player, roster, args.name, args.job, level)
        else
            message = 'Choose a name, job and starting level.'
        end
    elseif action == 'dismiss_all' then
        ok, message = true, dismissAll(player)
    else
        local slot = args.slot
        if type(slot) ~= 'number' or not roster[slot] then
            message = 'Choose an occupied squad slot.'
        elseif action == 'call' then
            ok, message = callMate(player, slot, roster[slot], true)
        elseif action == 'dismiss' then
            ok, message = dismissSlot(player, slot)
        elseif action == 'venture_start' or action == 'venture_claim' then
            ok, message = xi.handheldSquad.ventureAction(player, action == 'venture_start' and 'start' or 'claim', slot, args.task)
        elseif action == 'equip' or action == 'unequip' then
            ok, message = editMate(player, slot, roster[slot], action)
        elseif editField[action] then
            local value = args[editField[action]]
            if type(value) == 'string' then
                ok, message = editMate(player, slot, roster[slot], action, value)
            else
                message = 'Confirm the selected mate and setting.'
            end
        end
    end
    if ok then
        player:getData().handheldSquadMenu = nil
        snapshot = menuSnapshot(player, HandheldSquadRoster(player:getID()))
    end
    return { ok = ok, message = message, roster = snapshot }
end

module:addOverride('xi.player.onGameIn', function(player, firstLogin, zoning)
    super(player, firstLogin, zoning)
    player:getData().handheldArtifactParty = nil
    local order = recallOrder(player)
    if order == '' then return end
    if not zoning then
        player:setCharVar(recallVar, 0)
    elseif not player:inMogHouse() then
        player:timer(7000, function(owner)
            local wanted = recallOrder(owner)
            if wanted == '' then return end
            local roster = HandheldSquadRoster(owner:getID())
            for digit in order:gmatch('[1-6]') do
                local slot = tonumber(digit)
                if wanted:find(digit, 1, true) and not activeMate(owner, slot) then
                    if roster[slot] then
                        local _, message = callMate(owner, slot, roster[slot])
                        say(owner, message)
                    else
                        forgetSlot(owner, slot)
                    end
                end
            end
        end)
    end
end)
