-- Parties, behaviour, outfits, orders and advanced rules through the companion's
-- own request path, with the real Trust AI on the stock map engine.
local squad = xi.handheldSquad

local function ask(player, action, args)
    args = args or {}
    if not squad.reads[action] then args.revision = squad.menuRequest(player, 'list').roster.revision end
    return squad.menuRequest(player, action, args)
end

local function must(player, action, args)
    local reply = ask(player, action, args)
    assert(reply.ok, action .. ' was refused: ' .. tostring(reply.message))
    return reply
end

local function mate(player, slot) return squad.api.activeMate(player, slot) end

-- Both clocks of a running server: the steady one and the wall clock.
local function pass(seconds)
    for _ = 1, math.max(1, math.floor(seconds / 2)) do
        local minutes = VanadielHour() * 60 + VanadielMinute() + 1
        if minutes < 1438 then xi.test.world:setVanaTime(math.floor(minutes / 60), minutes % 60) end
        xi.test.world:skipTime(2)
    end
end

-- Training is ordinary EXP. Feed the same native function until the level is reached.
local function train(player, slot, level)
    local guard = 0
    while guard < 4000 do
        local saved = HandheldSquadRoster(player:getID())[slot]
        if saved.jobs[saved.main].level >= level then return end
        HandheldSquadGainXp(player:getID(), slot, saved.main, 60000)
        guard = guard + 1
    end
end

local function recruit(player, names)
    for slot = 1, 6 do
        local saved = HandheldSquadRoster(player:getID())[slot]
        if saved then HandheldSquadRelease(player:getID(), slot, saved.name) end
    end
    for slot, entry in ipairs(names) do
        assert(HandheldSquadCreate(player:getID(), slot, entry[1], xi.job[entry[2]], 12), 'could not save ' .. entry[1])
        train(player, slot, entry[3] or 12)
    end
end

local function owner(zone, job, level)
    local player = xi.test.world:spawnPlayer({ zone = zone or xi.zone.WEST_RONFAURE, job = job or xi.job.WAR, level = level or 75 })
    xi.test.world:setVanaTime(8, 0)
    player:setUnkillable(true)
    return player
end

-- Characters of earlier tests stay in the zone and keep their claim. Every fight
-- gets a rabbit that nobody has touched.
local nextRabbit = 0
local function rabbitFor(player, level)
    local list = {}
    for _, mob in pairs(player:getZone():queryEntitiesByName('Wild_Rabbit')) do list[#list + 1] = mob end
    table.sort(list, function(a, b) return a:getID() < b:getID() end)
    nextRabbit = nextRabbit % #list + 1
    local rabbit = player.entities:moveTo(list[nextRabbit])
    rabbit:setLevelRange(level or 75, level or 75)
    rabbit:respawn()
    rabbit:setPos(player:getXPos() + 1, player:getYPos(), player:getZPos())
    rabbit:setUnkillable(true)
    return rabbit
end

local function fight(player, rabbit, rounds, done)
    for _ = 1, rounds do
        rabbit:setPos(player:getXPos() + 1, player:getYPos(), player:getZPos())
        -- A Trust joins within a second of its owner's swing.
        xi.test.world:tickEntity(player)
        for slot = 1, 5 do
            local member = mate(player, slot)
            if member then xi.test.world:tickEntity(member) end
        end
        pass(2)
        if done() then return true end
    end
    return false
end

-- Ends the fight for everybody. The rabbit never tires, and a healer who has to keep
-- curing its victims is rightly too busy for anything else a test asks of her.
local function calm(player, rabbit)
    player:disengage()
    DespawnMob(rabbit:getID())
    for _, member in pairs(player:getPartyWithTrusts()) do member:setHP(member:getMaxHP()) end
    pass(16)
end

local function follow(player)
    for slot = 1, 5 do
        local member = mate(player, slot)
        if member then member:setPos(player:getXPos(), player:getYPos(), player:getZPos()) end
    end
end

describe('Handheld party presets', function()
    it('saves, checks and calls an ordered party, and keeps compatible members', function()
        local player = owner()
        recruit(player, { { 'Mira', 'WHM' }, { 'Pax', 'BLM' }, { 'Kay', 'WHM' } })
        assert(not ask(player, 'preset_save', { preset = 1 }).ok, 'saved an empty party')
        must(player, 'call', { slot = 2 })
        must(player, 'call', { slot = 1 })
        local saved = must(player, 'preset_save', { preset = 1, name = 'Magic  group' })
        local preset = saved.roster.presets[1]
        assert(preset.name == 'Magic group' and preset.members[1].name == 'Pax' and preset.members[2].name == 'Mira', 'order was not kept')
        assert(not ask(player, 'preset_save', { preset = 1 }).ok, 'replaced a party without confirmation')

        -- Kay is no member and leaves. Pax is compatible and never moves.
        must(player, 'call', { slot = 3 })
        must(player, 'dismiss', { slot = 1 })
        pass(8)
        local stays = mate(player, 2):getID()
        local check = must(player, 'preset_check', { preset = 1 }).data
        assert(#check.missing == 0 and #check.leaving == 1 and check.leaving[1] == 'Kay' and check.calls == 1, 'wrong preview')
        assert(mate(player, 3), 'a preview dismissed someone')
        must(player, 'preset_call', { preset = 1 })
        pass(10)
        assert(mate(player, 1) and mate(player, 2) and not mate(player, 3), 'the party is incomplete')
        assert(mate(player, 2):getID() == stays, 'a compatible member was called again')
        assert(player:getCharVar('[HHSquad]Recall') == 21, 'the saved order does not decide later recalls')
        assert(not player:getData().handheldCalling, 'calling never finished')

        must(player, 'preset_order', { preset = 1, index = 2, edit = 'up' })
        must(player, 'preset_order', { preset = 1, index = 1, edit = 'gear' })
        local edited = must(player, 'preset_rename', { preset = 1, name = 'Duo' }).roster.presets[1]
        assert(edited.name == 'Duo' and edited.members[1].name == 'Mira' and edited.members[1].gear == false and edited.members[1].rules, 'edit was lost')
        must(player, 'dismiss_all')
        assert(HandheldSquadRoster(player:getID())[1] and #must(player, 'list').roster.presets == 1, 'dismissal changed the roster or the preset')
        must(player, 'preset_delete', { preset = 1 })
        assert(#must(player, 'list').roster.presets == 0 and HandheldSquadRoster(player:getID())[1], 'deleting a preset touched its mates')
    end)

    it('names unavailable members first and then calls only the others', function()
        local player = owner()
        recruit(player, { { 'Mira', 'WHM' }, { 'Pax', 'BLM' }, { 'Kay', 'WAR' } })
        for slot = 1, 3 do must(player, 'call', { slot = slot }) end
        must(player, 'preset_save', { preset = 2, name = 'Trio' })
        must(player, 'dismiss_all')
        pass(8)
        must(player, 'venture_start', { slot = 2, task = HandheldVentureTasks()[1].task })
        player:setCharVar('[HHSquad]Fallen3', GetSystemTime() + 200)
        local refused = ask(player, 'preset_call', { preset = 2 })
        assert(not refused.ok and #refused.data.missing == 2 and not mate(player, 1), 'started without asking')
        must(player, 'preset_call', { preset = 2, partial = true })
        pass(8)
        assert(mate(player, 1) and not mate(player, 2) and not mate(player, 3), 'called an unavailable mate')
        -- Two ordinary Trusts and one mate leave three seats. Nobody is thrown out for a preset.
        player:setCharVar('[HHSquad]Fallen3', 0)
    end)

    it('forgets a released mate, and never gives its place to a new recruit', function()
        local player = owner()
        recruit(player, { { 'Mira', 'WHM' }, { 'Pax', 'BLM' } })
        must(player, 'call', { slot = 1 })
        must(player, 'call', { slot = 2 })
        must(player, 'preset_save', { preset = 3, name = 'Old' })
        must(player, 'behave', { slot = 1, setting = 'join', value = 1 })
        must(player, 'rule_edit', { slot = 1, edit = 'starter', name = 'healer' })
        must(player, 'dismiss_all')
        pass(8)
        must(player, 'release', { slot = 1, name = 'Mira' })
        must(player, 'new', { name = 'Nova', job = 'WAR', level = 1 })
        local preset = must(player, 'list').roster.presets[1]
        assert(#preset.members == 1 and preset.members[1].name == 'Pax', 'the new recruit inherited a place')
        assert(must(player, 'tactics', { slot = 1, page = 'behaviour' }).data.settings[1].value == 0, 'the new recruit inherited behaviour')
        assert(#must(player, 'tactics', { slot = 1, page = 'rules' }).data.rules == 0, 'the new recruit inherited rules')
        -- Another character has its own presets with the same numbers and names.
        local other = owner()
        recruit(other, { { 'Mira', 'WHM' } })
        assert(#must(other, 'list').roster.presets == 0, 'presets leaked to another character')
    end)

    it('continues after a zone line with the missing members only', function()
        local player = owner()
        recruit(player, { { 'Mira', 'WHM' }, { 'Pax', 'BLM' }, { 'Kay', 'WAR' } })
        for slot = 1, 3 do must(player, 'call', { slot = slot }) end
        must(player, 'preset_save', { preset = 1, name = 'Trio' })
        must(player, 'dismiss_all')
        pass(8)
        must(player, 'preset_call', { preset = 1 })
        assert(mate(player, 1) and not mate(player, 3), 'all mates appeared at once')
        player:gotoZone(xi.zone.EAST_RONFAURE)
        assert(player:getCharVar('[HHSquad]Calling') == 0 or not player:getData().handheldCalling, 'the old sequence survived zoning')
        pass(12)
        assert(mate(player, 1) and not mate(player, 3), 'a half-called party finished on its own')
        local here = mate(player, 1):getID()
        must(player, 'preset_call', { preset = 1 })
        pass(12)
        assert(mate(player, 1):getID() == here and mate(player, 2) and mate(player, 3), 'retry did not complete the party')
    end)
end)

describe('Handheld squad tactics', function()
    local function plan(player, slot, rules, behaviour)
        must(player, 'rule_edit', { slot = slot, edit = 'clear' })
        for _, rule in ipairs(rules or {}) do must(player, 'rule_edit', { slot = slot, edit = 'add', rule = rule }) end
        for name, value in pairs(behaviour or {}) do must(player, 'behave', { slot = slot, setting = name, value = value }) end
    end
    local function rule(target, cond1, arg1, action, choice, extra)
        local out = { enabled = true, target = target, cond1 = cond1, arg1 = arg1 or 0, cond2 = '', arg2 = 0, action = action, choice = choice or 0, cooldown = 0, gear = '' }
        for key, value in pairs(extra or {}) do out[key] = value end
        return out
    end

    it('refuses anything the editor cannot produce and skips a damaged saved rule', function()
        local player = owner()
        recruit(player, { { 'Mira', 'WHM', 40 } })
        for _, bad in ipairs({
            rule('nobody', 'always', 0, 'cure'), rule('party', 'os.exit', 0, 'cure'), rule('party', 'hp_below', 33, 'cure'),
            rule('enemy', 'always', 0, 'cure'), rule('party', 'always', 0, 'nuke'), rule('self', 'always', 0, 'spell', 0),
            rule('party', 'weak_to', 1, 'cure'), rule('fallen', 'always', 0, 'cure'), rule('self', 'always', 0, 'load') }) do
            assert(not ask(player, 'rule_edit', { slot = 1, edit = 'add', rule = bad }).ok, 'saved an invalid rule')
        end
        plan(player, 1, { rule('party', 'hp_below', 60, 'cure') })
        -- A damaged row, as after a failed disk: the valid rule still works.
        HandheldSquadSaveRules(player:getID(), 1, xi.job.WHM, { rule('party', 'gone', 1, 'cure'), rule('party', 'hp_below', 60, 'cure') })
        must(player, 'call', { slot = 1 })
        local page = must(player, 'tactics', { slot = 1, page = 'rules' }).data
        assert(page.rules[1].problem and not page.rules[2].problem and page.note:find('Rule 1'), 'the damaged rule was not reported')
        assert(#mate(player, 1):getData().handheldPlan.rules == 1, 'the damaged rule was loaded')
        for _ = 3, 16 do must(player, 'rule_edit', { slot = 1, edit = 'copy', index = 2 }) end
        assert(not ask(player, 'rule_edit', { slot = 1, edit = 'copy', index = 2 }).ok, 'more than sixteen rules')
    end)

    it('cures the tank before a weaker need, falls through without MP, and explains itself', function()
        local player = owner()
        recruit(player, { { 'Mira', 'WHM', 60 }, { 'Pax', 'PLD', 60 } })
        must(player, 'role', { slot = 2, role = 'tank' })
        plan(player, 1, { rule('tank', 'hp_below', 35, 'cure'), rule('party', 'hp_below', 60, 'cure') })
        must(player, 'call', { slot = 1 })
        must(player, 'call', { slot = 2 })
        follow(player)
        local healer, tank = mate(player, 1), mate(player, 2)
        tank:setUnkillable(true)
        healer:removeAllGambits()
        local healed = {}
        healer:addListener('MAGIC_USE', 'FIXTURE_CURES', function(_, target) healed[#healed + 1] = target:getID() end)
        local rabbit = rabbitFor(player)
        rabbit:setMod(xi.mod.ATT, -500)
        player.actions:engage(rabbit)
        player:setHP(math.floor(player:getMaxHP() * 0.5))
        tank:setHP(math.floor(tank:getMaxHP() * 0.3))
        assert(fight(player, rabbit, 12, function() return #healed >= 1 end), 'nobody was healed: ' .. tostring(healer:getData().handheldPlan.rejected))
        assert(healed[1] == tank:getID(), 'the weaker need came first')
        calm(player, rabbit)
        -- One decision without any MP. Trusts recover some between ticks on their own.
        local count = #healed
        tank:setHP(math.floor(tank:getMaxHP() * 0.3))
        healer:setMP(0)
        assert(squad.think(healer, player) == false and #healed == count, 'decided to cast without MP')
        local page = must(player, 'tactics', { slot = 1, page = 'rules' }).data
        assert(page.rejected:find('more MP') and page.used:find('Best Cure'), 'no explanation: ' .. page.rejected .. '|' .. page.used)
    end)

    it('cures an owner behind an obstacle as an ordinary Trust does, and shoots only at what it sees', function()
        local player = owner()
        recruit(player, { { 'Mira', 'WHM', 60 }, { 'Tarn', 'RNG', 60 } })
        plan(player, 1, { rule('party', 'hp_below', 60, 'cure') })
        HandheldSquadSetGear(player:getID(), 2, xi.job.RNG, { [2] = xi.item.SHORTBOW, [3] = xi.item.WOODEN_ARROW })
        must(player, 'call', { slot = 1 })
        must(player, 'call', { slot = 2 })
        local rabbit = rabbitFor(player)
        calm(player, rabbit)
        player.entities:moveTo('Vilatroire') -- He stands on firm ground.
        rabbit:respawn()
        rabbit:setPos(player:getXPos() + 1, player:getYPos(), player:getZPos())
        local healer, archer = mate(player, 1), mate(player, 2)
        -- From below its floor, the meadow itself stands between a mate and everybody on it.
        local function place(member, depth) member:setPos(player:getXPos(), player:getYPos() + depth, player:getZPos()) end
        local function aim(depth)
            place(archer, depth)
            local answer = HandheldMateAct(archer, 'shot', 0, rabbit, true)
            return answer
        end
        assert(aim(0) == 'ready', 'the archer cannot shoot at all: ' .. aim(0))
        assert(aim(6) == 'range', 'the meadow hides nothing here: ' .. aim(6))
        place(healer, 6)
        player:setHP(math.floor(player:getMaxHP() * 0.4))
        assert(squad.think(healer, player), 'left the owner hurt: ' .. tostring(healer:getData().handheldPlan.rejected))
    end)

    it('uses one selected weapon skill per 1,000 TP and never fires an order at a new enemy', function()
        local player = owner()
        recruit(player, { { 'Pax', 'WAR', 60 } })
        must(player, 'call', { slot = 1 })
        follow(player)
        local fighter = mate(player, 1)
        fighter:setUnkillable(true)
        local skills = HandheldMateSkills(fighter)
        assert(#skills > 0, 'the combat style has no weapon skills')
        fighter:setTrustTPSkillSettings(ai.tp.CLOSER, ai.s.HIGHEST) -- The role alone would hold its TP forever here
        plan(player, 1, { rule('enemy', 'hp_above', 10, 'ws', skills[1].id, { cooldown = 5 }) })
        fighter:setTrustTPSkillSettings(ai.tp.CLOSER, ai.s.HIGHEST)
        local rabbit = rabbitFor(player)
        player.actions:engage(rabbit)
        local used = 0
        fighter:addListener('WEAPONSKILL_USE', 'FIXTURE_WS', function(_, _, skill) if skill:getID() == skills[1].id then used = used + 1 end end)
        assert(fight(player, rabbit, 10, function() return fighter:isEngaged() end), 'the mate never joined the fight')
        fighter:setTP(1000)
        assert(fight(player, rabbit, 10, function() return used > 0 end), 'weapon skill rule never fired: ' .. tostring(fighter:getData().handheldPlan.rejected))
        assert(used == 1 and fighter:getTP() < 1000, 'TP was not spent exactly once')

        -- An order waits while the mate cannot act, then belongs to that enemy only.
        plan(player, 1, {})
        fighter:setTP(3000)
        fighter:setPos(player:getXPos() + 30, player:getYPos(), player:getZPos())
        local reply = must(player, 'order', { slot = 1, kind = 'ws', id = skills[1].id })
        assert(reply.message:find('next') and fighter:getData().handheldPlan.order, 'the order was not kept: ' .. reply.message)
        player:disengage()
        fighter:disengage()
        local second = rabbitFor(player)
        player.actions:engage(second)
        local before = used
        fight(player, second, 4, function() return false end)
        assert(used == before and not fighter:getData().handheldPlan.order, 'a delayed order reached another enemy')
        assert(fighter:getData().handheldPlan.orderResult:find('changed') or fighter:getData().handheldPlan.orderResult:find('ran out'), 'the order ended without a word')
        assert(not ask(player, 'order', { slot = 1, kind = 'ws', id = 9999 }).ok and not ask(player, 'order', { slot = 1, kind = 'spell', id = 144 }).ok, 'accepted an unknown action')
    end)

    it('rests only out of danger and stands up for trouble, without bouncing', function()
        local player = owner()
        recruit(player, { { 'Mira', 'WHM', 40 } })
        plan(player, 1, {}, { rest_mp = 60 })
        must(player, 'call', { slot = 1 })
        follow(player)
        local healer = mate(player, 1)
        healer:setUnkillable(true)
        healer:setMP(math.floor(healer:getMaxMP() * 0.2))
        pass(4)
        assert(HandheldMateIsResting(healer) and healer:getAnimation() == xi.animation.HEALING, 'did not sit down')
        local before = healer:getMP()
        pass(40)
        assert(healer:getMP() > before, 'resting restored nothing')
        assert(HandheldMateIsResting(healer), 'stood up before the goal')
        local rabbit = rabbitFor(player)
        rabbit:addEnmity(healer, 100, 100)
        rabbit:updateEnmity(healer)
        pass(6)
        assert(not HandheldMateIsResting(healer), 'kept kneeling under attack')
        for _ = 1, 3 do
            pass(2)
            assert(not HandheldMateIsResting(healer), 'sat down again at once')
        end
    end)

    it('keeps a support-only mate out of the fight and a forward one in it', function()
        local player = owner()
        recruit(player, { { 'Pax', 'WAR', 40 }, { 'Kay', 'WAR', 40 } })
        must(player, 'behave', { slot = 1, setting = 'join', value = 1 })
        must(player, 'behave', { slot = 2, setting = 'draw', value = 1 })
        must(player, 'call', { slot = 1 })
        must(player, 'call', { slot = 2 })
        follow(player)
        for slot = 1, 2 do mate(player, slot):setUnkillable(true) end
        local rabbit = rabbitFor(player)
        player:setMod(xi.mod.ACC, -1000)
        player.actions:engage(rabbit)
        assert(fight(player, rabbit, 8, function() return mate(player, 2):isEngaged() end), 'the eager mate never joined')
        assert(not mate(player, 1):isEngaged(), 'a support-only mate drew a weapon')
        must(player, 'behave', { slot = 1, setting = 'join', value = 0 })
        player:setMod(xi.mod.ACC, 1000)
        assert(fight(player, rabbit, 12, function() return mate(player, 1):isEngaged() end), 'the role default did not return')
    end)

    it('keeps five mates and their rules through a spell above their level, a zone line in mid-cast and a deleted outfit', function()
        local player = owner()
        recruit(player, { { 'Mira', 'WHM', 70 }, { 'Pax', 'PLD', 60 }, { 'Kay', 'WAR', 60 }, { 'Lune', 'BLM', 60 }, { 'Brio', 'RDM', 60 } })
        local ring = 14667 -- Carect Ring, MP +20
        HandheldSquadSaveGearSet(player:getID(), 1, xi.job.WHM, 'cast', { [13] = ring })
        plan(player, 1, { rule('party', 'hp_below', 75, 'spell', xi.magic.spell.CURE_V), rule('party', 'hp_below', 75, 'cure', 0, { gear = 'cast' }) })
        -- At the owner's level the first rule names a spell that the healer does not know yet.
        player:setLevel(50)
        for slot = 1, 5 do must(player, 'call', { slot = slot }) end
        follow(player)
        assert(#player:getPartyWithTrusts() == 6 and mate(player, 1):getMainLvl() == 50, 'not everyone came')
        local healer = mate(player, 1)
        local spells = {}
        local function watch(member)
            -- Nobody else may cure the owner first.
            for slot = 1, 5 do mate(player, slot):removeAllGambits() end
            member:addListener('MAGIC_USE', 'FIXTURE_FIVE', function(_, _, spell) spells[#spells + 1] = spell:getID() end)
        end
        watch(healer)
        local rabbit = rabbitFor(player, 50)
        rabbit:setMod(xi.mod.ATT, -500)
        player.actions:engage(rabbit)
        player:setHP(math.floor(player:getMaxHP() * 0.4))
        assert(fight(player, rabbit, 12, function() return #spells > 0 end), 'the second rule was never reached: ' .. tostring(healer:getData().handheldPlan.rejected))
        assert(spells[1] ~= xi.magic.spell.CURE_V, 'cast a spell above its level')
        for slot = 1, 5 do assert(mate(player, slot), 'mate ' .. slot .. ' left the fight') end
        calm(player, rabbit)

        -- The owner crosses a zone line while the healer is casting in the casting outfit.
        local before = healer:getMaxMP()
        assert(HandheldMateAct(healer, 'spell', xi.magic.spell.CURE, player) == 'ok', 'the healer was not free')
        assert(healer:getMaxMP() ~= before, 'the casting outfit was not worn')
        local order = player:getCharVar('[HHSquad]Recall')
        player:gotoZone(xi.zone.EAST_RONFAURE)
        pass(12)
        assert(player:getCharVar('[HHSquad]Recall') == order and #player:getPartyWithTrusts() == 6, 'the squad did not follow')
        healer = mate(player, 1)
        assert(healer:getMaxMP() == before, string.format('the casting outfit stayed on: %d instead of %d', healer:getMaxMP(), before))

        -- A rule may name an outfit that is deleted later. It still acts, in combat gear.
        must(player, 'outfit_edit', { slot = 1, set = 'cast', edit = 'clear' })
        assert(#must(player, 'tactics', { slot = 1, page = 'rules' }).data.rules == 2, 'deleting an outfit cost a rule')
        follow(player)
        watch(healer)
        local count = #spells
        player:setHP(math.floor(player:getMaxHP() * 0.4))
        for _ = 1, 12 do
            if #spells > count then break end
            squad.think(healer, player)
            pass(2)
        end
        assert(#spells > count and healer:getMaxMP() == before, 'the rule died with its outfit')
    end)

    it('holds a weakened mate back until it has recovered', function()
        local player = owner()
        recruit(player, { { 'Pax', 'WAR', 60 } })
        must(player, 'behave', { slot = 1, setting = 'weak', value = 1 })
        must(player, 'call', { slot = 1 })
        follow(player)
        local fighter = mate(player, 1)
        fighter:setUnkillable(true)
        fighter:addStatusEffect(xi.effect.WEAKNESS, { power = 1, duration = 300, origin = fighter })
        local rabbit = rabbitFor(player)
        player.actions:engage(rabbit)
        fight(player, rabbit, 8, function() return false end)
        assert(not fighter:isEngaged(), 'a weakened mate fights on')
        fighter:delStatusEffect(xi.effect.WEAKNESS)
        assert(fight(player, rabbit, 12, function() return fighter:isEngaged() end), 'a recovered mate never came back')
    end)

    it('picks the weakest element and never feeds a target that absorbs it', function()
        local player = owner()
        recruit(player, { { 'Pax', 'BLM', 70 } })
        must(player, 'call', { slot = 1 })
        local caster = mate(player, 1)
        local rabbit = rabbitFor(player)
        local ranks = { xi.mod.FIRE_RES_RANK, xi.mod.ICE_RES_RANK, xi.mod.WIND_RES_RANK, xi.mod.EARTH_RES_RANK, xi.mod.THUNDER_RES_RANK, xi.mod.WATER_RES_RANK }
        local absorbs = { xi.mod.FIRE_ABSORB, xi.mod.ICE_ABSORB, xi.mod.WIND_ABSORB, xi.mod.EARTH_ABSORB, xi.mod.LTNG_ABSORB, xi.mod.WATER_ABSORB }
        for element = 1, 6 do
            for other = 1, 6 do rabbit:setMod(ranks[other], other == element and -3 or 4) end
            local spell = HandheldMateBestNuke(caster, rabbit)
            assert(spell > 0 and GetSpell(spell):getElement() == element, 'wrong element ' .. element)
            rabbit:setMod(absorbs[element], 100)
            spell = HandheldMateBestNuke(caster, rabbit)
            assert(spell > 0 and GetSpell(spell):getElement() ~= element, 'cast an absorbed element ' .. element)
            rabbit:setMod(absorbs[element], 0)
        end
        for _, absorb in ipairs(absorbs) do rabbit:setMod(absorb, 100) end
        assert(HandheldMateBestNuke(caster, rabbit) == 0, 'cast into a full absorb')
        for _, absorb in ipairs(absorbs) do rabbit:setMod(absorb, 0) end
        caster:setMP(0)
        assert(HandheldMateBestNuke(caster, rabbit) == 0, 'chose a spell without MP')
    end)

    it('keeps a fallen mate raisable for a bounded time without a hidden party seat', function()
        local player = owner(nil, xi.job.WHM)
        recruit(player, { { 'Pax', 'WAR', 40 }, { 'Mira', 'WHM', 60 } })
        must(player, 'behave', { slot = 1, setting = 'fallen', value = 1 })
        must(player, 'call', { slot = 1 })
        must(player, 'call', { slot = 2 })
        local rabbit = rabbitFor(player)
        local fallen = mate(player, 1)
        fallen:takeDamage(fallen:getMaxHP() + 1, rabbit, xi.attackType.PHYSICAL, xi.damageType.SLASHING)
        xi.test.world:tickEntity(fallen)
        pass(4)
        assert(not mate(player, 1) and #player:getPartyWithTrusts() == 2, 'the fallen mate still holds a seat')
        local slot = must(player, 'list').roster.slots[1]
        assert(slot.fallen > 200 and slot.state == 'ready', 'the roster does not show the Raise')
        assert(not ask(player, 'call', { slot = 1 }).ok, 'calling ignored the choice to wait')
        local healer = mate(player, 2)
        local mp = healer:getMP()
        local reply = must(player, 'raise', { slot = 1 })
        assert(mate(player, 1) and mate(player, 1):hasStatusEffect(xi.effect.WEAKNESS) and healer:getMP() < mp, 'Raise was free: ' .. reply.message)
        assert(mate(player, 1):getHPP() <= 50 and must(player, 'list').roster.slots[1].fallen == 0, 'returned in full health')
        -- The wait ends on its own.
        fallen = mate(player, 1)
        fallen:takeDamage(fallen:getMaxHP() + 1, rabbit, xi.attackType.PHYSICAL, xi.damageType.SLASHING)
        xi.test.world:tickEntity(fallen)
        pass(310)
        must(player, 'call', { slot = 1 })
    end)
end)

describe('Handheld squad outfits', function()
    it('suggests only owned, legal items with reasons and saves nothing the owner lacks', function()
        local player = owner(nil, xi.job.WAR)
        recruit(player, { { 'Pax', 'WAR', 60 } })
        local function page(set, equip) return must(player, 'outfit', { slot = 1, set = set, equip = equip }).data end
        assert(page('combat').pieces[1].best == nil, 'suggested an item nobody owns')
        for _, item in ipairs({ xi.item.BRONZE_AXE, xi.item.LEATHER_BANDANA, xi.item.RAJAS_RING, xi.item.BRASS_RING, xi.item.LAUAN_SHIELD }) do player:addItem(item) end
        local head
        for _, piece in ipairs(page('combat').pieces) do if piece.equip == 4 then head = piece end end
        assert(head.best == xi.item.LEATHER_BANDANA and #head.reasons > 0, 'no explained suggestion')
        local rings = page('combat', 13).candidates
        assert(#rings >= 1 and rings[1].reasons[1], 'rings are not ranked')
        must(player, 'outfit_edit', { slot = 1, set = 'combat', edit = 'piece', equip = 13, item = xi.item.BRASS_RING })
        assert(not ask(player, 'outfit_edit', { slot = 1, set = 'combat', edit = 'piece', equip = 14, item = xi.item.BRASS_RING }).ok, 'one ring was worn twice')
        player:addItem(xi.item.BRASS_RING)
        must(player, 'outfit_edit', { slot = 1, set = 'combat', edit = 'piece', equip = 14, item = xi.item.BRASS_RING })
        assert(not ask(player, 'outfit_edit', { slot = 1, set = 'combat', edit = 'piece', equip = 5, item = 12579 --[[ Scorpion Harness ]] }).ok, 'saved an item the player does not own')
        assert(not ask(player, 'outfit_edit', { slot = 1, set = 'idle', edit = 'piece', equip = 0, item = xi.item.BRONZE_AXE }).ok, 'a weapon entered a situational outfit')
        must(player, 'outfit_edit', { slot = 1, set = 'combat', edit = 'best' })
        local count = player:getItemCount(xi.item.LEATHER_BANDANA)
        assert(HandheldSquadRoster(player:getID())[1].gear[4] == xi.item.LEATHER_BANDANA and count == 1, 'the original item was moved')
    end)

    it('wears a situational piece for its moment and returns to the combat outfit', function()
        local player = owner(nil, xi.job.WHM)
        recruit(player, { { 'Mira', 'WHM', 40 } })
        local id = player:getID()
        -- Two hats with clearly different MP make the swap visible.
        HandheldSquadSetGear(id, 1, xi.job.WHM, { [4] = xi.item.BRONZE_CAP })
        local hairpin, ring = 12495, 14667 -- Silver Hairpin, MP +15. Carect Ring, MP +20
        HandheldSquadSaveGearSet(id, 1, xi.job.WHM, 'idle', { [4] = hairpin })
        HandheldSquadSaveGearSet(id, 1, xi.job.WHM, 'cast', { [13] = ring })
        must(player, 'call', { slot = 1 })
        follow(player)
        local healer = mate(player, 1)
        local plain = healer:getMaxMP()
        pass(6)
        local idle = healer:getMaxMP()
        assert(idle == plain + GetItemByID(hairpin):getMod(xi.mod.MP), string.format('idle outfit: %d after %d', idle, plain))
        assert(HandheldMateAct(healer, 'spell', xi.magic.spell.CURE, player) == 'ok', 'the healer was not free')
        local casting = healer:getMaxMP()
        assert(casting == plain + GetItemByID(ring):getMod(xi.mod.MP), string.format('casting outfit: %d after %d', casting, plain))
        pass(10)
        assert(healer:getMaxMP() == idle, 'the outfit was not restored after the cast')
        -- Repeated swaps never leave a modifier behind.
        for _ = 1, 5 do
            squad.wear(healer, 'cast')
            squad.wear(healer, 'combat')
        end
        assert(healer:getMaxMP() == plain, 'modifiers accumulated')
        must(player, 'outfit_edit', { slot = 1, set = 'idle', edit = 'clear' })
        pass(6)
        assert(healer:getMaxMP() == plain, 'a cleared outfit is still worn')
    end)
end)

describe('Handheld guild overview', function()
    it('reads nine guilds, both kinds of contract and the three clocks without changing anything', function()
        local player = owner()
        local data = must(player, 'guilds').data
        assert(#data.guilds == 9 and data.pointsReset > 0 and data.pointsReset <= 86400 and data.delivery > 0 and data.delivery <= 3456, 'wrong clocks')
        for _, guild in ipairs(data.guilds) do
            assert(guild.contract == 'none' and guild.item == nil and guild.shop.opens < guild.shop.closes, guild.name .. ' shows an invented contract')
        end
        player:setSkillRank(xi.skill.COOKING, 3)
        player:setSkillRank(xi.skill.FISHING, 3)
        player:setCharVar('[GUILD]currentGuild', xi.guild.COOKING + 1)
        player:setCharVar('[HHGuild]contract_' .. xi.guild.FISHING, 1)
        player:setCharVar('[HHGuild]daily_' .. xi.guild.FISHING, 100)
        local rows = {}
        for _, guild in ipairs(must(player, 'guilds').data.guilds) do rows[guild.name] = guild end
        local fish, food = rows.Fishing, rows.Cooking
        assert(food.contract == 'primary' and fish.contract == 'extra' and rows.Smithing.contract == 'none', 'contract kinds')
        local item, remaining = player:getCurrentGPItem(xi.guild.FISHING)
        assert(fish.item == item and fish.remaining == remaining and fish.held == player:getItemCount(item), 'differs from the representative')
        player:setCharVar('[GUILD]daily_points', 1)
        for _, guild in ipairs(must(player, 'guilds').data.guilds) do
            if guild.name == 'Cooking' then assert(guild.waiting and guild.remaining == 0, 'the old cooldown is hidden') end
        end
        assert(player:getCharVar('[HHGuild]daily_' .. xi.guild.FISHING) == 100, 'reading changed a tally')
    end)
end)
