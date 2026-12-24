-----------------------------------
-- Personal mates in battlefields and instances.
--
-- The owner alone registers, pays, earns progress and opens chests. A mate joins
-- only beside an owner who is already inside, at the owner's capped level and with
-- the owner's locks. The stock Trust rules still decide for ordinary Trusts.
-----------------------------------
require('modules/module_utils')
require('scripts/globals/battlefield')

local module = Module:new('handheld_squad_encounters')
xi.handheldSquad = xi.handheldSquad or {}
local squad = xi.handheldSquad

local function enabled()
    return xi.handheldSolo == nil or xi.handheldSolo.enabled('battlefield_mates')
end

local function mates(player)
    local list = {}
    for _, member in pairs(player:getPartyWithTrusts()) do
        if squad.api.ownMate(player, member) and member:isAlive() and not HandheldMateWasReleased(member) then list[#list + 1] = member end
    end
    return list
end

-----------------------------------
-- Battlefields
-----------------------------------
-- xi.trust.canCast asks this only for a personal mate and only where the battle
-- refuses ordinary Trusts. Battles for one player stay battles for one player.
squad.battleAllows = function(player)
    if not enabled() then return false end
    local battlefield = player:getBattlefield()
    local content = battlefield and xi.battlefield.contents[battlefield:getID()]
    return content ~= nil and content.maxPlayers >= 3 and battlefield:getStatus() < xi.battlefield.status.WON and
        player:hasStatusEffect(xi.effect.BATTLEFIELD) and (content.levelCap == 0 or player:hasStatusEffect(xi.effect.LEVEL_RESTRICTION))
end

-- Why a mate cannot come here. nil means that the ordinary checks may decide.
squad.refusal = function(player)
    local battlefield = player:getBattlefield()
    if battlefield then
        local content = xi.battlefield.contents[battlefield:getID()]
        if battlefield:getStatus() >= xi.battlefield.status.WON then return 'This battle is over.' end
        if content and not content.allowTrusts and content.maxPlayers < 3 then return 'This battle admits only you.' end
        if #battlefield:getPlayersAndTrusts() >= battlefield:getMaxParticipants() then
            return string.format('This battle has no free place. It admits %d.', battlefield:getMaxParticipants())
        end
    end
    local zone = player:getZone()
    if zone and bit.band(zone:getTypeMask(), xi.zoneType.INSTANCED) ~= 0 and not player:getInstance() then
        return 'You are not registered for this area.'
    end
end

-- Brings the remembered party back to its owner. Calls wait for a cutscene or an
-- attack at the entrance to end, for as long as the given number of tries.
local function rejoin(player, delay, tries)
    local serial = player:getLocalVar('HH_REJOIN') + 1
    player:setLocalVar('HH_REJOIN', serial)
    player:timer(delay, function(owner)
        if owner:getLocalVar('HH_REJOIN') ~= serial or not owner:isAlive() then return end
        if tries > 0 and (owner:isInEvent() or owner:hasEnmity()) then return rejoin(owner, 3000, tries - 1) end
        if owner:isInEvent() then return end
        local order, roster, outside = squad.api.recallOrder(owner), nil, {}
        for digit in order:gmatch('[1-6]') do
            local slot = tonumber(digit)
            if not squad.api.activeMate(owner, slot) then
                roster = roster or HandheldSquadRoster(owner:getID())
                if not roster[slot] then
                    squad.api.forgetSlot(owner, slot)
                else
                    local why = squad.refusal(owner)
                    if why then
                        outside[#outside + 1] = roster[slot].name
                        outside.why = why
                    else
                        local _, message = squad.api.callMate(owner, slot, roster[slot])
                        squad.api.say(owner, message)
                    end
                end
            end
        end
        if #outside > 0 then squad.api.say(owner, outside.why .. ' Waiting outside: ' .. table.concat(outside, ', ') .. '.') end
    end)
end
squad.rejoin = rejoin

-- Entering sends every Trust away before the battle's own script runs. Leaving
-- discards the owner's timers, so the engine itself reports that moment. A capped
-- battle then has to return each mate to their full level, and mates who waited
-- outside join again.
module:addOverride('Battlefield.onBattlefieldEnter', function(self, player, battlefield)
    super(self, player, battlefield)
    local capped = self.levelCap > 0
    player:removeListener('HANDHELD_SQUAD_LEFT')
    player:addListener('HANDHELD_BATTLE_LEFT', 'HANDHELD_SQUAD_LEFT', function(left)
        left:timer(2000, function(owner)
            owner:removeListener('HANDHELD_SQUAD_LEFT')
            if not enabled() or owner:getBattlefield() or squad.api.recallOrder(owner) == '' then return end
            for _, mate in ipairs(capped and mates(owner) or {}) do
                local slot = mate:getLocalVar('HH_SLOT')
                owner:setLocalVar('HH_CALL' .. slot, 0) -- Sent away for a moment, not dismissed.
                DismissHandheldMate(owner, slot)
            end
            rejoin(owner, 4000, 20)
        end)
    end)
    if enabled() and squad.api.recallOrder(player) ~= '' then rejoin(player, 5000, 10) end
end)

-----------------------------------
-- Locks in Salvage, Nyzul Isle and Dynamis
-----------------------------------
local shared = { xi.effect.OMERTA, xi.effect.IMPAIRMENT, xi.effect.DEBILITATION }

-- A locked support job locks it for the mate too. It returns with the next call.
squad.supportJobLocked = function(player)
    return enabled() and (player:hasStatusEffect(xi.effect.SJ_RESTRICTION) or player:hasStatusEffect(xi.effect.OBLIVISCENCE))
end

squad.slotLocked = function(player, equip)
    local effect = enabled() and player:getStatusEffect(xi.effect.ENCUMBRANCE_I)
    return effect and bit.band(effect:getPower(), bit.lshift(1, equip)) ~= 0 or false
end

local function copyLock(owner, mate, id)
    local theirs, ours = owner:getStatusEffect(id), mate:getStatusEffect(id)
    local wanted = theirs and theirs:getPower() or 0
    if wanted == (ours and ours:getPower() or 0) then return end
    mate:delStatusEffectSilent(id)
    if wanted > 0 then
        mate:addStatusEffect(id, { power = wanted, duration = math.floor(theirs:getTimeRemaining() / 1000), origin = owner, silent = true })
    end
end

squad.shareLocks = function(owner, mate)
    if not enabled() then return end
    for _, member in ipairs(mate and { mate } or mates(owner)) do
        for _, id in ipairs(shared) do copyLock(owner, member, id) end
    end
end

local function shareInside(instance)
    if instance and enabled() then
        for _, player in pairs(instance:getChars()) do squad.shareLocks(player) end
    end
end

-- Cells free the mates together with their owner.
module:addOverride('xi.salvage.onCellItemUse', function(target, effect, value, offset)
    super(target, effect, value, offset)
    if target:getObjType() ~= xi.objType.PC or not enabled() then return end
    local list = mates(target)
    if #list == 0 then return end
    squad.shareLocks(target)
    if effect == xi.effect.OBLIVISCENCE then
        squad.api.say(target, 'Call your mates again to use their support jobs.')
    elseif effect == xi.effect.ENCUMBRANCE_I then
        for _, mate in ipairs(list) do squad.unlockOutfit(target, mate) end
        if bit.band(value, 0x0F) ~= 0 then squad.api.say(target, 'Call your mates again to hand out their weapons.') end
    end
end)

for _, name in ipairs({ 'addFloorPathos', 'removePathos' }) do
    module:addOverride('xi.nyzul.' .. name, function(instance)
        super(instance)
        shareInside(instance)
    end)
end
module:addOverride('xi.nyzul.onGearEngage', function(mob, target)
    super(mob, target)
    shareInside(mob:getInstance())
end)
module:addOverride('xi.nyzul.onGearDeath', function(mob, player, optParams)
    super(mob, player, optParams)
    if optParams.isKiller or optParams.noKiller then shareInside(mob:getInstance()) end
end)

-----------------------------------
-- Salvage doors
-----------------------------------
-- The pinned server has the Remnants permit and complete floors for these areas,
-- but leaves every entrance shut. Arrapago and the Silver Sea stay shut.
for door, area in pairs({ _20v = xi.zone.ZHAYOLM_REMNANTS, _20w = xi.zone.BHAFLAU_REMNANTS }) do
    module:addOverride('xi.zones.Alzadaal_Undersea_Ruins.npcs.' .. door .. '.onTrigger', function(player, npc)
        if not xi.instance.onTrigger(player, npc, area) then super(player, npc) end
    end)
end

-----------------------------------
-- Nyzul Isle
-----------------------------------
-- The pinned server ships the investigation switched off.
xi.settings.main.NYZUL_ENABLED = true

-- One objective wants every lamp lit within the same few seconds, one person at
-- each. Every living mate in the instance takes one further lamp when the owner
-- lights theirs, through the lamp's own script. Nobody stands in for a lamp that
-- no mate is there to hold.
module:addOverride('xi.zones.Nyzul_Isle.npcs.Runic_Lamp.onEventFinish', function(player, csid, option, npc)
    super(player, csid, option, npc)
    local instance = npc:getInstance()
    if not instance or csid ~= 3 or option ~= 1 or not enabled() or
        instance:getLocalVar('[Lamp]Objective') ~= xi.nyzul.lampsObjective.ACTIVATE_ALL
    then
        return
    end
    local helpers = #mates(player)
    local first, names = zones[xi.zone.NYZUL_ISLE].npc.RUNIC_LAMP_OFFSET, 0
    for id = first, first + instance:getLocalVar('[Lamp]count') do
        local lamp = GetNPCByID(id, instance)
        if helpers > names and lamp and lamp:getID() ~= npc:getID() and lamp:getAnimationSub() ~= 1 and lamp:getLocalVar('[Lamp]Wait') <= GetSystemTime() then
            names = names + 1
            super(player, csid, option, lamp)
        end
    end
    if names > 0 then squad.api.say(player, string.format('Your mates light %d more lamp%s.', names, names == 1 and '' or 's')) end
end)
