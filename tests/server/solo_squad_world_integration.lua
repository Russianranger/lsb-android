-- On a disposable, Solo World-enabled server, copy this file into
-- scripts/tests/systems/handheld_squad_live.lua. Link the two handheld_squad
-- C++ modules into xi_test as described in native-solo-tests.md.
local ffi = require('ffi')

-- Send a normal client Say packet. Its payload starts after the header, mode and padding.
local function command(client, text)
    local message = '!' .. text
    local size = 4 * math.ceil((6 + #message + 1) / 4)
    local packet = ffi.new('uint8_t[?]', size)
    ffi.copy(packet + 6, message, #message)
    client.packets:send(0x0B5, packet, size)
end

describe('Handheld native integration', function()
    local function active(p, slot)
        for _, mate in ipairs(p:getPartyWithTrusts()) do
            if mate:isTrust() and mate:getLocalVar('HANDHELD_MATE') == p:getID() and (not slot or mate:getLocalVar('HH_SLOT') == slot) then
                return mate
            end
        end
    end

    it('recruits, calls and dismisses from the typed menu using the actual roster and Trust', function()
        local client = xi.test.world:spawnPlayer({ zone = xi.zone.WEST_RONFAURE, level = 10, job = xi.job.WAR })
        local p = GetPlayerByID(client:getID())
        local menu = xi.handheldSquad.menuRequest
        local first = menu(p, 'list', {})
        assert(first.ok and first.roster.character.id == p:getID() and first.roster.character.name == p:getName())
        assert(first.roster.maxStartLevel == 10 and #first.roster.slots == 0)
        local eligible = {}
        for _, job in ipairs(first.roster.jobs) do eligible[job] = true end
        assert(eligible.WHM and not eligible.GEO, 'invalid recruitment options for the character')

        local invalid = menu(p, 'new', { revision = first.roster.revision, name = 'Mira', job = 'WHM', level = 11 })
        assert(not invalid.ok and #invalid.message > 0 and not HandheldSquadRoster(p:getID())[1], 'menu bypassed the starting level limit')
        local empty = menu(p, 'list', {}).roster
        local saved = menu(p, 'new', { revision = empty.revision, name = 'Mira', job = 'WHM', level = 10 })
        assert(saved.ok, saved.message)
        local row = saved.roster.slots[1]
        assert(row.slot == 1 and row.name == 'Mira' and row.mainJob == 'WHM' and row.role == 'auto')
        assert(row.level == 10 and row.xp == 0 and row.needed > 0 and row.state == 'ready')
        assert(HandheldSquadRoster(p:getID())[1].jobs[xi.job.WHM].level == row.level)
        local repeated = menu(p, 'new', { revision = empty.revision, name = 'Erin', job = 'WHM', level = 10 })
        assert(not repeated.ok and not HandheldSquadRoster(p:getID())[2], 'old recruitment form wrote a second row')

        local beforeCall = menu(p, 'list', {}).roster
        local joined = menu(p, 'call', { revision = beforeCall.revision, slot = row.slot })
        assert(joined.ok, joined.message)
        assert(joined.roster.slots[1].state == 'active' and active(p, 1):getPacketName() == 'Mira')
        local stale = menu(p, 'dismiss', { revision = beforeCall.revision, slot = row.slot })
        assert(not stale.ok and active(p, 1), 'a stale dismissal removed the newly called mate')
        local beforeDismiss = menu(p, 'list', {}).roster
        local left = menu(p, 'dismiss', { revision = beforeDismiss.revision, slot = row.slot })
        assert(left.ok, left.message)
        xi.test.world:skipTime(3)
        assert(not active(p, 1) and p:getCharVar('[HHSquad]Recall') == 0)
        assert(menu(p, 'list', {}).roster.slots[1].state == 'ready')

        local function change(action, args)
            args.revision = menu(p, 'list', {}).roster.revision
            return menu(p, action, args)
        end
        local role = change('role', { slot = 1, role = 'healer' })
        assert(role.ok and role.roster.slots[1].role == 'healer')
        assert(change('sub', { slot = 1, job = 'WAR' }).ok)
        local switched = change('job', { slot = 1, job = 'WAR' })
        assert(switched.ok and switched.roster.slots[1].subJob == '' and switched.roster.slots[1].level == 1)
        local trained = change('job', { slot = 1, job = 'WHM' })
        assert(trained.ok and trained.roster.slots[1].levels:find('WHM 10', 1, true))
        assert(change('unequip', { slot = 1 }).roster.slots[1].gear == 'Template gear')
        assert(not change('release', { slot = 1, name = 'Another' }).ok)
        assert(#trained.roster.tasks > 0 and trained.roster.extended)
        local dispatch = change('venture_start', { slot = 1, task = 'forage' })
        assert(dispatch.ok, dispatch.message)
        local away = dispatch.roster
        assert(away.slots[1].state == 'away' and HandheldVentures(p:getID())[1].task == 'forage')
        assert(away.slots[1].venture.seconds > 0 and away.slots[1].venture.rewards:find('Moko Grass', 1, true))
        assert(not change('venture_claim', { slot = 1 }).ok)
        assert(not change('release', { slot = 1, name = 'Mira' }).ok)
        local denied = menu(p, 'call', { revision = away.revision, slot = 1 })
        assert(not denied.ok and not active(p, 1), 'menu called a mate who is away on a venture')
    end)

    it('rejects menu actions from another character or an earlier occupant of the same slot', function()
        local owner = xi.test.world:spawnPlayer({ zone = xi.zone.WEST_RONFAURE, level = 10 })
        local other = xi.test.world:spawnPlayer({ zone = xi.zone.WEST_RONFAURE, level = 10 })
        local p, stranger = GetPlayerByID(owner:getID()), GetPlayerByID(other:getID())
        command(owner, 'squad new Mira WHM')
        command(other, 'squad new Mira WHM')
        local menu = xi.handheldSquad.menuRequest
        local original = menu(p, 'list', {}).roster
        local foreign = menu(stranger, 'call', { revision = original.revision, slot = 1 })
        assert(not foreign.ok and not active(stranger, 1), 'another character could reuse the roster revision')

        -- Replace the mate through normal player commands. The new occupant has identical visible attributes.
        command(owner, 'squad release 1 Mira')
        assert(not HandheldSquadRoster(p:getID())[1])
        command(owner, 'squad new Mira WHM')
        assert(HandheldSquadRoster(p:getID())[1].name == 'Mira')
        local replaced = menu(p, 'call', { revision = original.revision, slot = 1 })
        assert(not replaced.ok and not active(p, 1), 'an old request targeted a replacement mate')
        local oldRelease = menu(p, 'release', { revision = original.revision, slot = 1, name = 'Mira' })
        assert(not oldRelease.ok and HandheldSquadRoster(p:getID())[1], 'an old confirmation removed a replacement')
        local current = menu(p, 'list', {}).roster
        local accepted = menu(p, 'call', { revision = current.revision, slot = 1 })
        assert(accepted.ok and active(p, 1) and not active(stranger, 1), 'fresh request did not call the replacement')

        command(owner, 'squad dismiss 1')
        xi.test.world:skipTime(3)
        command(owner, 'squad call 1')
        assert(active(p, 1))
        local staleDismiss = menu(p, 'dismiss', { revision = accepted.roster.revision, slot = 1 })
        assert(not staleDismiss.ok and active(p, 1), 'an old dismissal removed a newly summoned instance')
    end)

    it('persists a WHM, fights, zones, releases with the normal menu, and recalls', function()
        local owner = xi.test.world:spawnPlayer({ zone = xi.zone.WEST_RONFAURE, level = 12, job = xi.job.WAR })
        local id = owner:getID()
        local p = GetPlayerByID(id)
        assert(p, 'zone lookup of the fixture player failed')
        assert(p:getGMLevel() == 0, 'expected an ordinary character')
        assert(xi.commands.squad.cmdprops.permission == 0, 'command missing or privileged')
        command(owner, 'squad new June WHM 10')
        local roster = HandheldSquadRoster(id)
        assert(roster[1] and roster[1].name == 'June' and roster[1].jobs[3].level == 10, 'new roster not persisted')
        command(owner, 'squad call 1')
        xi.test.world:skipTime(1)
        local mate = active(p)
        assert(mate, string.format('native template missing: call policy=%s owner=%s partySize=%d, alive=%s enmity=%s',
            tostring(xi.trust.canCast(p, GetSpell(xi.magic.spell.KUPIPI))), p:getName(),
            #p:getPartyWithTrusts(), tostring(p:isAlive()), tostring(p:hasEnmity())))
        assert(mate:getMainJob() == xi.job.WHM and mate:getMainLvl() == 10, 'expected WHM level 10')
        assert(mate:getPacketName() == 'June' and mate:getTrustID() == xi.magic.spell.KUPIPI, 'expected named Kupipi template')
        assert(mate:getMaxMP() > 0 and #p:getPartyWithTrusts() == 2, 'expected caster MP and one mate')
        command(owner, 'squad call 1')
        assert(#p:getPartyWithTrusts() == 2, 'duplicate call accepted')

        -- The normal packet engage path and actual EXP distribution, with a controlled target.
        local rabbit = owner.entities:moveTo('Wild_Rabbit')
        rabbit:setLevelRange(12, 12)
        rabbit:respawn()
        owner:setUnkillable(true)
        owner:setMod(xi.mod.ACC, 1000)
        owner:setMod(xi.mod.ATT, 1000)
        mate:setPos(owner:getXPos(), owner:getYPos(), owner:getZPos())
        local cure = false
        mate:addListener('MAGIC_USE', 'FIXTURE_CURE_OBSERVER', function(caster, target, spell)
            if target:getID() == id and spell:getID() >= 1 and spell:getID() <= 6 then
                cure = true
            end
        end)
        rabbit:setUnkillable(true)
        owner:setHP(math.max(2, math.floor(owner:getMaxHP() / 8)))
        owner.actions:engage(rabbit)
        -- Keep the roaming rabbit in melee range for the owner's first swing.
        rabbit:updateEnmity(p)
        for _ = 1, 20 do
            xi.test.world:tickEntity(owner)
            xi.test.world:tickEntity(mate)
            xi.test.world:skipTime(2)
            if cure then
                break
            end
        end
        rabbit:setUnkillable(false)
        assert(cure, 'summoned WHM did not complete a Cure on its injured owner during combat')
        owner:claimAndKillMob(rabbit)
        xi.test.world:skipTime(4)
        assert(not rabbit:isAlive(), 'engaged target survived')
        local gained = HandheldSquadRoster(id)[1].jobs[3]
        assert(gained.level > 10 or gained.xp > 0, 'no squad XP on real claimed mob death')
        owner:gotoZone(xi.zone.EAST_RONFAURE)
        xi.test.world:skipTime(10)
        p = GetPlayerByID(id)
        mate = active(p)
        assert(mate and mate:getPacketName() == 'June', 'zoning failed to restore mate')
        owner.entities:moveTo(mate)
        owner.actions:trigger(mate)
        assert(p:getCharVar('[HHSquad]Recall') == 0, 'menu release failed to clear the persisted recall slot immediately')
        xi.test.world:skipTime(3)
        xi.test.world:tickEntity(owner)
        xi.test.world:skipTime(2)
        assert(not active(p), 'menu release failed to remove the active mate')
        assert(p:getCharVar('[HHSquad]Recall') == 0, 'menu removed the mate but left the persisted recall slot set')

        owner:gotoZone(xi.zone.WEST_RONFAURE)
        xi.test.world:skipTime(10)
        p = GetPlayerByID(id)
        assert(not active(p), 'released mate returned after zoning')
        command(owner, 'squad call 1')
        assert(active(p), 'manual recall of persisted mate failed')

        -- Release and cross the zone line before the client animation has completed.
        owner.actions:trigger(active(p))
        owner:gotoZone(xi.zone.EAST_RONFAURE)
        xi.test.world:skipTime(10)
        p = GetPlayerByID(id)
        assert(not active(p) and p:getCharVar('[HHSquad]Recall') == 0, 'immediate zoning resurrected a released mate')
        command(owner, 'squad call 1')
        mate = active(p)
        assert(mate, 'manual recall after immediate zoning failed')

        -- A normal Trust and the personal companion can be released independently.
        owner:spawnTrust(xi.magic.spell.NAJI)
        xi.test.world:skipTime(1)
        local guest
        for _, member in ipairs(p:getPartyWithTrusts()) do
            if member:isTrust() and member:getTrustID() == xi.magic.spell.NAJI then
                guest = member
            end
        end
        assert(guest, 'ordinary control Trust did not spawn')
        owner.actions:trigger(guest)
        xi.test.world:skipTime(3)
        assert(active(p) and p:getCharVar('[HHSquad]Recall') == 1, 'releasing a different Trust cleared the personal recall')

        local died = false
        mate:addListener('DEATH', 'FIXTURE_MATE_DEATH', function() died = true end)
        local attacker = owner.entities:moveTo('Wild_Rabbit')
        mate:takeDamage(mate:getMaxHP() + 1, attacker, xi.attackType.PHYSICAL, xi.damageType.SLASHING)
        xi.test.world:tickEntity(mate)
        xi.test.world:skipTime(3)
        assert(died, 'lethal damage failed to trigger a real Trust death')
        assert(not active(p), 'fallen mate remained in the party')
        assert(p:getCharVar('[HHSquad]Recall') == 0, 'fallen mate kept its recall slot')
        assert(HandheldSquadRoster(id)[1].jobs[3].xp == gained.xp, 'fallen mate lost saved job progress')
        owner:gotoZone(xi.zone.WEST_RONFAURE)
        xi.test.world:skipTime(10)
        assert(not active(GetPlayerByID(id)), 'fallen mate returned automatically on zoning')
    end)

    it('fills five personal seats and recalls only surviving, unreleased squad members', function()
        local owner = xi.test.world:spawnPlayer({ zone = xi.zone.WEST_RONFAURE, level = 12, job = xi.job.WAR })
        local id = owner:getID()
        local p = GetPlayerByID(id)
        for _, name in ipairs({ 'Eve', 'Fae', 'Gil', 'Hal', 'Ian', 'Jen' }) do
            command(owner, 'squad new ' .. name .. ' WHM 10')
        end
        owner:spawnTrust(xi.magic.spell.NAJI)
        command(owner, 'squad call 1')
        assert(active(p, 1) and xi.trust.canCast(p, GetSpell(xi.magic.spell.KUPIPI)) ~= 0, 'ordinary duplicate Trust spell became summonable')
        for slot = 2, 5 do command(owner, 'squad call ' .. slot) end
        assert(#p:getPartyWithTrusts() == 6 and active(p, 4) and not active(p, 5), 'ordinary Trust did not take a party seat')
        assert(active(p, 1):getID() ~= active(p, 2):getID() and active(p, 1):getTrustID() == active(p, 2):getTrustID(),
            'two named WHMs did not get separate native identities')
        local guest
        for _, member in ipairs(p:getPartyWithTrusts()) do
            if member:isTrust() and member:getTrustID() == xi.magic.spell.NAJI then guest = member end
        end
        owner.entities:moveTo(guest)
        owner.actions:trigger(guest)
        xi.test.world:skipTime(3)
        xi.test.world:tickEntity(owner)
        command(owner, 'squad call 5')
        command(owner, 'squad call 6')
        assert(#p:getPartyWithTrusts() == 6 and active(p, 5) and not active(p, 6), 'failed to enforce the five personal seats')
        local rabbit = owner.entities:moveTo('Wild_Rabbit')
        rabbit:setLevelRange(12, 12)
        rabbit:respawn()
        for slot = 1, 5 do active(p, slot):setPos(owner:getXPos(), owner:getYPos(), owner:getZPos()) end
        owner:claimAndKillMob(rabbit)
        xi.test.world:skipTime(4)
        local roster = HandheldSquadRoster(id)
        local first = roster[1].jobs[xi.job.WHM]
        assert(first.level > 10 or first.xp > 0, 'active party received no XP')
        for slot = 2, 5 do
            local other = roster[slot].jobs[xi.job.WHM]
            assert(other.level == first.level and other.xp == first.xp, 'XP credited unevenly within the active party')
        end
        assert(roster[6].jobs[xi.job.WHM].level == 10 and roster[6].jobs[xi.job.WHM].xp == 0, 'uncalled mate gained XP')
        command(owner, 'squad dismiss 2')
        local releasing = active(p, 4)
        owner.entities:moveTo(releasing)
        owner.actions:trigger(releasing)
        assert(p:getCharVar('[HHSquad]Recall') == 135, 'targeted dismiss/release altered unrelated slots')
        owner:gotoZone(xi.zone.EAST_RONFAURE)
        xi.test.world:skipTime(10)
        p = GetPlayerByID(id)
        assert(#p:getPartyWithTrusts() == 4 and active(p, 1) and active(p, 3) and active(p, 5), 'wrong squad after zoning')
        command(owner, 'squad dismiss')
        xi.test.world:skipTime(3)
        assert(not active(p) and p:getCharVar('[HHSquad]Recall') == 0, 'group dismiss left an active or recalled slot')
    end)

    it('sends one matching party slot per player and companion to a second client', function()
        local owner = xi.test.world:spawnPlayer({ zone = xi.zone.WEST_RONFAURE, level = 12 })
        local guest = xi.test.world:spawnPlayer({ zone = xi.zone.WEST_RONFAURE, level = 12 })
        owner.actions:inviteToParty(guest)
        guest.actions:acceptPartyInvite()
        -- Normal Trust policy also applies the 120-second delay after a PC joins.
        xi.test.world:skipTime(125)
        local p = GetPlayerByID(owner:getID())
        for slot, name in ipairs({ 'Ada', 'Bea', 'Cee', 'Dee', 'Ena' }) do
            command(owner, 'squad new ' .. name .. ' WHM')
            command(owner, 'squad call ' .. slot)
        end
        assert(#p:getPartyWithTrusts() == 6 and active(p, 4) and not active(p, 5))
        local function u32(bytes, i)
            return bytes[i] + 256 * bytes[i+1] + 65536 * bytes[i+2] + 16777216 * bytes[i+3]
        end
        -- GROUP_LIST_REQ asks for the normal full refresh. GROUP_TBL defines
        -- the slot order; each GROUP_LIST entry must refer to that same actor.
        guest.packets:clear()
        local request = ffi.new('uint8_t[8]')
        guest.packets:send(0x076, request, ffi.sizeof(request))
        local defined, listed, count = {}, {}, 0
        for _, packet in ipairs(guest.packets:getIncoming()) do
            if packet.type == 0x0C8 then
                for slot = 0, 5 do defined[slot] = u32(packet.data, 8 + 12 * slot) end
            elseif packet.type == 0x0DD then
                local slot = packet.data[0x1A]
                assert(slot < 6 and not listed[slot], 'duplicate or invalid party-list slot')
                listed[slot] = u32(packet.data, 4)
                count = count + 1
            end
        end
        assert(count == 6, 'incomplete party snapshot for second player')
        for slot = 0, 5 do assert(defined[slot] == listed[slot], 'party packet slot disagreement') end
        for slot = 1, 4 do assert(listed[slot + 1] == active(p, slot):getID(), 'companion appeared in the wrong party slot') end
        command(owner, 'squad dismiss')
    end)

    it('reads native hobby settings and lets the player claim one expanded casket', function()
        assert(xi.test.world:getSetting('map.CRAFT_SPECIALIZATION_POINTS') == 3200, 'native crafting settings')
        assert(xi.test.world:getSetting('map.FISHING_ENABLE') == true, 'native fishing settings')
        assert(xi.test.world:getSetting('main.MAX_LEVEL') == 99, 'native character level cap')
        xi.test.world:setSetting('main.CASKET_DROP_RATE', 1)
        local owner = xi.test.world:spawnPlayer({ zone = xi.zone.GHELSBA_OUTPOST, level = 12, job = xi.job.WAR })
        owner:setUnkillable(true)
        owner:setMod(xi.mod.ACC, 1000)
        owner:setMod(xi.mod.ATT, 1000)
        local mob = owner.entities:moveTo('Orcish_Grunt')
        mob:setLevelRange(12, 12)
        mob:respawn()
        owner:claimAndKillMob(mob)
        xi.test.world:skipTime(3)
        assert(not mob:isAlive(), 'eligible monster did not die')
        local p = GetPlayerByID(owner:getID())
        local chests = p:getZone():queryEntitiesByName('DE_Handheld_Casket')
        assert(#chests == 1 and chests[1]:getLocalVar('Reward') > 0, 'expected one real casket with a valid item')
        local chest = chests[1]
        assert(chest:getLocalVar('Owner') == p:getLeaderID(), 'claim is not owned by the killer')
        owner.entities:moveTo(chest)
        local gil = p:getGil()
        owner.actions:trigger(chest)
        xi.test.world:skipTime(1)
        assert(p:getGil() > gil, 'casket trigger did not award its claimed gil')
    end)

    it('calls and dismisses all twenty jobs with their stock Trust identities', function()
        local owner = xi.test.world:spawnPlayer({ zone = xi.zone.WEST_RONFAURE, level = 75, job = xi.job.WAR })
        local p = GetPlayerByID(owner:getID())
        local jobNames = {
            'WAR', 'MNK', 'WHM', 'BLM', 'RDM', 'THF', 'PLD', 'DRK', 'BST', 'BRD',
            'RNG', 'SAM', 'NIN', 'DRG', 'SMN', 'BLU', 'COR', 'PUP', 'DNC', 'SCH',
        }
        local templates = {
            897, 933, 898, 896, 952, 901, 902, 906, 943, 911,
            940, 900, 918, 915, 923, 923, 967, 923, 945, 968,
        }
        for jobId, job in ipairs(jobNames) do
            p:unlockJob(jobId)
            command(owner, 'squad new Field ' .. job .. ' 12')
            command(owner, 'squad call 1')
            xi.test.world:skipTime(1)
            local mate = active(p)
            assert(mate and mate:getMainJob() == jobId and mate:getMainLvl() == 12, job .. ' job or level')
            assert(mate:getPacketName() == 'Field' and mate:getTrustID() == templates[jobId], job .. ' Trust identity')
            if jobId == xi.job.SCH then
                assert(HandheldCanCastSpell(mate, xi.magic.spell.CURE) and HandheldCanCastSpell(mate, xi.magic.spell.STONE),
                    'level 12 Scholar missing its real job spell access')
                assert(not HandheldCanCastSpell(mate, xi.magic.spell.STUN), 'Scholar inherited the Trust model Stun')
            end
            command(owner, 'squad dismiss')
            xi.test.world:skipTime(3)
            assert(not active(p), 'dismiss of ' .. job)
            command(owner, 'squad release 1 Field')
            assert(not HandheldSquadRoster(p:getID())[1], 'roster release of ' .. job)
        end
    end)
end)
