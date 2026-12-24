describe('Handheld guild contracts', function()
    local wood  = xi.guild.WOODWORKING
    local smith = xi.guild.SMITHING

    local function visitingCrafter()
        local p = xi.test.world:spawnPlayer()
        -- Use the same visited-zone prerequisite as LSB's Northern San d'Oria shop tests.
        local status = p:getMissionStatus(xi.mission.log_id.SOA)
        p:setMissionStatus(xi.mission.log_id.SOA, utils.mask.setBit(status, 0, true))
        p:gotoZone(xi.zone.NORTHERN_SAN_DORIA)
        return p
    end

    local function sign(player, representative, event)
        player.entities:gotoAndTrigger(representative, { eventId = event, finishOption = 0xFFFFFFFF })
    end

    it('preserves a returning crafter while both representatives accept and spend their own points', function()
        local p = visitingCrafter()
        p:setSkillRank(xi.skill.WOODWORKING, xi.craftRank.NOVICE)
        p:setSkillRank(xi.skill.SMITHING, xi.craftRank.NOVICE)

        -- This is the complete contract state of an old save, including today's tally.
        p:setCharVar('[GUILD]currentGuild', wood + 1)
        local woodItem, woodCap = p:getCurrentGPItem(wood)
        p:setCharVar('[GUILD]daily_points', woodCap - 2, JstMidnight())
        p:setCurrency('guild_woodworking', 543)
        p:setCurrency('guild_smithing', 800)

        local smithItem, smithCap = p:getCurrentGPItem(smith)
        sign(p, 'Macuillie', 729)
        assert(p:getCharVar('[GUILD]currentGuild') == wood + 1)
        assert(p:getCharVar('[HHGuild]contract_' .. smith) == 1)
        assert(select(2, p:getCurrentGPItem(wood)) == 2)
        assert(select(2, p:getCurrentGPItem(smith)) == smithCap)

        p:addItem(woodItem)
        p.actions:tradeNpc('Andreas', { woodItem }, { eventId = 732 })
        assert(p:getCurrency('guild_woodworking') == 545)
        assert(select(2, p:getCurrentGPItem(wood)) == 0)
        assert(select(2, p:getCurrentGPItem(smith)) == smithCap)

        p:addItem(smithItem)
        p.actions:tradeNpc('Macuillie', { smithItem }, { eventId = 730 })
        local earned = p:getCurrency('guild_smithing') - 800
        assert(earned > 0 and select(2, p:getCurrentGPItem(smith)) == smithCap - earned)
        sign(p, 'Macuillie', 729)
        assert(select(2, p:getCurrentGPItem(smith)) == smithCap - earned, 'signing twice reset the allowance')

        -- Buy one Inferno Crystal using the actual union shop event.
        p.entities:gotoAndTrigger('Macuillie', { eventId = 729, updates = { 512 + 32 } })
        assert(p:hasItem(xi.item.INFERNO_CRYSTAL))
        assert(p:getCurrency('guild_smithing') == 800 + earned - 200)
        assert(p:getCurrency('guild_woodworking') == 545)

        -- 26 Vana'diel days advances the test's wall clock past Japanese midnight.
        xi.test.world:skipVanaDays(26)
        assert(p:getCharVar('[GUILD]daily_points') == 0)
        assert(p:getCharVar('[HHGuild]daily_' .. smith) == 0)
        assert(select(2, p:getCurrentGPItem(wood)) > 0)
        assert(select(2, p:getCurrentGPItem(smith)) > 0)
        assert(p:getCharVar('[HHGuild]contract_' .. smith) == 1)
        assert(p:getCurrency('guild_smithing') == 800 + earned - 200)
    end)

    it('requires the rank and an actual contract for each individual character', function()
        local p = visitingCrafter()
        sign(p, 'Macuillie', 729)
        assert(p:getCharVar('[GUILD]currentGuild') == 0)
        p:setSkillRank(xi.skill.SMITHING, xi.craftRank.NOVICE)
        local item = p:getCurrentGPItem(smith)
        p:addItem(item)
        p.actions:tradeNpc('Macuillie', { item })
        assert(p:hasItem(item) and p:getCurrency('guild_smithing') == 0)
        sign(p, 'Macuillie', 729)
        assert(p:getCharVar('[GUILD]currentGuild') == smith + 1)
        p.actions:tradeNpc('Macuillie', { item }, { eventId = 730 })
        assert(p:getCurrency('guild_smithing') > 0)
    end)
end)
