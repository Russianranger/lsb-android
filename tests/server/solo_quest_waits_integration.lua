-- Exercise the original quest and NPC handlers through the packet-based test client.
describe('Handheld solo quest waits', function()
    local permit = Quest:new(xi.questLog.JEUNO, xi.quest.id.jeuno.THE_ROAD_TO_AHT_URHGAN)

    -- Avoid unrelated expansion introduction events on entering a city.
    local function skipIntroductions(player)
        player:addMission(xi.mission.log_id.ASA, xi.mission.id.asa.BURGEONING_DREAD)
        player:addMission(xi.mission.log_id.ACP, xi.mission.id.acp.A_CRYSTALLINE_PROPHECY_FIN)
        player:addMission(xi.mission.log_id.ROV, xi.mission.id.rov.A_RHAPSODY_FOR_THE_AGES)
        player:addMission(xi.mission.log_id.SOA, xi.mission.id.soa.ABOMINATION)
    end

    local function visitFaursel()
        local player = xi.test.world:spawnPlayer()
        skipIntroductions(player)
        player:gotoZone(xi.zone.LOWER_JEUNO)
        permit:begin(player)
        permit:setVar(player, 'Prog', 1)
        return player
    end

    local function returnToJeuno(player)
        player:gotoZone(xi.zone.PORT_JEUNO)
        player:gotoZone(xi.zone.LOWER_JEUNO)
    end

    it('keeps the item hand-in and zone change for the boarding permit', function()
        local player = visitFaursel()
        player:addItem(xi.item.DAVOI_COFFER_KEY)
        player.actions:tradeNpc('Faursel', { xi.item.DAVOI_COFFER_KEY }, { eventId = 10069 })
        assert(not player:hasItem(xi.item.DAVOI_COFFER_KEY))
        assert(permit:getVar(player, 'Prog') == 3 and permit:getMustZone(player))
        player.entities:gotoAndTrigger('Faursel', { eventId = 10072 })
        assert(not player:hasKeyItem(xi.keyItem.BOARDING_PERMIT))
        returnToJeuno(player)
        -- A saved pre-update order can still have a future Vana'diel deadline.
        permit:setVar(player, 'Timer', VanadielUniqueDay() + 1)
        player.entities:gotoAndTrigger('Faursel', { eventId = 10070 })
        assert(player:hasKeyItem(xi.keyItem.BOARDING_PERMIT))
        player.entities:gotoAndTrigger('Faursel', { eventId = 10071 })
    end)

    it('charges the normal 500000 gil and keeps the paid permit cutscene', function()
        local player = visitFaursel()
        player:setGil(499999)
        player.entities:gotoAndTrigger('Faursel', { eventId = 10064, finishOption = 3 })
        assert(player:getGil() == 499999 and permit:getVar(player, 'Prog') == 1)
        player:setGil(500000)
        player.entities:gotoAndTrigger('Faursel', { eventId = 10064, finishOption = 3 })
        assert(player:getGil() == 0 and permit:getVar(player, 'Prog') == 2)
        player.entities:gotoAndTrigger('Faursel', { eventId = 10066 })
        returnToJeuno(player)
        permit:setVar(player, 'Timer', VanadielUniqueDay() + 1)
        player.entities:gotoAndTrigger('Faursel', { eventId = 10067 })
        assert(permit:getVar(player, 'Prog') >= 4)
    end)

    local function visitGhatsad()
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.AHT_URHGAN_WHITEGATE, job = xi.job.PUP, level = 50 })
        player:completeQuest(xi.questLog.AHT_URHGAN, xi.quest.id.ahtUrhgan.NO_STRINGS_ATTACHED)
        return player
    end

    it('requires both materials and currency before delivering the frame and head', function()
        local player = visitGhatsad()
        player:setCharVar('PUP_AttachmentStatus', 2) -- Selected Valoredge
        local items = { xi.item.BRASS_SHEET, xi.item.WAMOURA_COCOON, xi.item.CHUNK_OF_IMPERIAL_CERMET, xi.item.PATAS }
        for _, item in ipairs(items) do
            player:addItem(item)
        end
        player.actions:tradeNpc('Ghatsad', items, { eventId = 624 })
        player.entities:gotoAndTrigger('Ghatsad', { eventId = 624 })
        assert(not player:hasAttachment(xi.item.VALOREDGE_FRAME))
        player:addItem(xi.item.IMPERIAL_SILVER_PIECE, 3)
        player.actions:tradeNpc('Ghatsad', { { itemId = xi.item.IMPERIAL_SILVER_PIECE, quantity = 3 } }, { eventId = 625 })
        assert(player:getItemCount(xi.item.IMPERIAL_SILVER_PIECE) == 0)
        player.entities:gotoAndTrigger('Ghatsad', { eventId = 627 })
        assert(player:hasAttachment(xi.item.VALOREDGE_FRAME) and player:hasAttachment(xi.item.VALOREDGE_HEAD))
        assert(player:getCharVar('PUP_AttachmentStatus') == 0 and player:getCharVar('PUP_AttachmentReady') == 0)
    end)

    it('requires a valid turban recipe and finishes a multi-day head order without coffee', function()
        local player = visitGhatsad()
        for _, head in ipairs({ xi.item.VALOREDGE_HEAD, xi.item.SHARPSHOT_HEAD, xi.item.STORMWAKER_HEAD }) do
            player:unlockAttachment(head)
        end
        player:setCharVar('PUP_AttachmentStatus', 11)
        local coins = { itemId = xi.item.IMPERIAL_MYTHRIL_PIECE, quantity = 2 }
        player:addItem(coins.itemId, coins.quantity)
        player:addItem(xi.item.WHITE_PUPPET_TURBAN)
        player:addItem(xi.item.CUP_OF_IMPERIAL_COFFEE)
        player.actions:tradeNpc('Ghatsad', { xi.item.WHITE_PUPPET_TURBAN, coins, xi.item.CUP_OF_IMPERIAL_COFFEE })
        assert(player:getCharVar('PUP_AttachmentStatus') == 11 and player:hasItem(xi.item.WHITE_PUPPET_TURBAN))
        player:addItem(xi.item.SCROLL_OF_CURE_II)
        player.actions:tradeNpc('Ghatsad', { xi.item.WHITE_PUPPET_TURBAN, coins, xi.item.SCROLL_OF_CURE_II }, { eventId = 902 })
        assert(player:getCharVar('PUP_AttachmentStatus') == 12 and not player:hasItem(xi.item.SCROLL_OF_CURE_II))
        -- Legacy and new orders share the stock day-based save format.
        player:setCharVar('PUP_AttachmentReady', VanadielUniqueDay() + 5)
        player:setCharVar('PUP_nextCoffeeTrade', 0)
        player.actions:tradeNpc('Ghatsad', { xi.item.CUP_OF_IMPERIAL_COFFEE })
        player.entities:gotoAndTrigger('Ghatsad', { eventId = 905 })
        assert(player:hasAttachment(xi.item.SOULSOOTHER_HEAD) and player:hasItem(xi.item.CUP_OF_IMPERIAL_COFFEE))
        assert(player:getCharVar('PUP_AttachmentStatus') == 0 and player:getCharVar('PUP_AttachmentReady') == 0)
    end)

    -- Waits added in 0.9.0. The clock is the device's, never the game day.
    local function whitegate(job, quest)
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.AHT_URHGAN_WHITEGATE, job = job, level = 75 })
        player:addQuest(xi.questLog.AHT_URHGAN, quest)
        xi.test.world:setVanaDay(xi.day.WINDSDAY)
        xi.test.world:setVanaTime(6, 0) -- Far from midnight, so only the minute can end a wait
        return player
    end

    -- skipTime only moves the steady clock. These waits use the wall clock, which
    -- the simulation moves together with Vana'diel time (2.4 seconds a minute).
    local function pass(seconds)
        local minutes = VanadielHour() * 60 + VanadielMinute() + math.ceil(seconds / 2.4)
        xi.test.world:setVanaTime(math.floor(minutes / 60), minutes % 60)
    end

    local function shortWaits(on)
        SetServerVariable('[HHRule]quest_waits', on == nil and 0 or on and 2 or 1)
        xi.handheldSolo.reloadRules()
    end

    it('delivers a puppetry order after a minute, or on the next game day with the rule off', function()
        local player = whitegate(xi.job.PUP, xi.quest.id.ahtUrhgan.PUPPETMASTER_BLUES)
        local recipe = { xi.item.RUBY, xi.item.SQUARE_OF_MOBLINWEAVE, xi.item.SQUARE_OF_SCARLET_LINEN_CLOTH, xi.item.SQUARE_OF_WAMOURA_CLOTH, xi.item.IMPERIAL_GOLD_PIECE }
        player:setCharVar('[PUP]orderId', xi.item.PUPPETRY_TOBE)
        player:setCharVar('[PUP]orderStage', 1)
        for _, item in ipairs(recipe) do player:addItem(item) end
        player.actions:tradeNpc('Dhima_Polevhia', recipe, { eventId = 795 })
        for _, item in ipairs(recipe) do assert(not player:hasItem(item), 'the materials were not paid') end
        player.entities:gotoAndTrigger('Dhima_Polevhia', { eventId = 796 })
        pass(61)
        player.entities:gotoAndTrigger('Dhima_Polevhia', { eventId = 792 })
        assert(player:hasItem(xi.item.PUPPETRY_TOBE) and player:getCharVar('[PUP]orderStage') == 0, 'the piece was not delivered once')

        shortWaits(false)
        player:setCharVar('[PUP]orderId', xi.item.PUPPETRY_DASTANAS)
        player:setCharVar('[PUP]orderStage', 2)
        player:setCharVar('[PUP]orderTime', VanadielUniqueDay())
        xi.handheldSolo.startWait(player, 'PUPAF')
        pass(120)
        player.entities:gotoAndTrigger('Dhima_Polevhia', { eventId = 796 })
        xi.test.world:skipToNextVanaDay()
        player.entities:gotoAndTrigger('Dhima_Polevhia', { eventId = 792 })
        assert(player:hasItem(xi.item.PUPPETRY_DASTANAS), 'the stock day no longer counts')
        shortWaits(nil)
    end)

    it('starts the minute for an order that was paid before the update, without a second payment', function()
        local player = whitegate(xi.job.PUP, xi.quest.id.ahtUrhgan.PUPPETMASTER_BLUES)
        player:setCharVar('[PUP]orderId', xi.item.PUPPETRY_BABOUCHES)
        player:setCharVar('[PUP]orderStage', 2)
        player:setCharVar('[PUP]orderTime', VanadielUniqueDay())
        player.entities:gotoAndTrigger('Dhima_Polevhia', { eventId = 796 })
        pass(30)
        player.entities:gotoAndTrigger('Dhima_Polevhia', { eventId = 796 })
        pass(31)
        player.entities:gotoAndTrigger('Dhima_Polevhia', { eventId = 792 })
        assert(player:hasItem(xi.item.PUPPETRY_BABOUCHES), 'a pending order was lost')
    end)

    it('keeps both payments, the order slip and the area change for magus attire', function()
        local player = whitegate(xi.job.BLU, xi.quest.id.ahtUrhgan.TRANSFORMATIONS)
        player:setCharVar('[BLUAF]Remaining', 7)
        player:setCharVar('[BLUAF]Current', 1)
        local materials = { xi.item.PLATINUM_SHEET, xi.item.SQUARE_OF_VELVET_CLOTH, xi.item.SQUARE_OF_KARAKUL_LEATHER, xi.item.FLASK_OF_VENOM_POTION }
        for _, item in ipairs(materials) do player:addItem(item) end
        player.actions:tradeNpc('Lathuya', materials, { eventId = 732 })
        local fee = { itemId = xi.item.IMPERIAL_MYTHRIL_PIECE, quantity = 2 }
        player:addItem(fee.itemId, fee.quantity)
        player.actions:tradeNpc('Lathuya', { fee }, { eventId = 734 })
        assert(player:getItemCount(fee.itemId) == 0 and player:hasKeyItem(xi.keyItem.MAGUS_ORDER_SLIP), 'the fee was not taken')
        pass(61)
        player.entities:gotoAndTrigger('Lathuya', { eventId = 735 }) -- Still has to leave the area
        player:gotoZone(xi.zone.NASHMAU)
        player:gotoZone(xi.zone.AHT_URHGAN_WHITEGATE)
        player.entities:gotoAndTrigger('Lathuya', { eventId = 736 })
        assert(player:hasItem(xi.item.MAGUS_BAZUBANDS) and not player:hasKeyItem(xi.keyItem.MAGUS_ORDER_SLIP), 'the piece was not delivered')
        -- The next order waits a minute and another area change as well.
        player.entities:gotoAndTrigger('Lathuya', { eventId = 737 })
        pass(61)
        player.entities:gotoAndTrigger('Lathuya', { eventId = 737 })
        player:gotoZone(xi.zone.NASHMAU)
        player:gotoZone(xi.zone.AHT_URHGAN_WHITEGATE)
        player.entities:gotoAndTrigger('Lathuya', { eventId = 738 })
    end)

    it("keeps the payment and the area change for a corsair's commission", function()
        local corsair = HiddenQuest:new('CorArtifact')
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.BASTOK_MINES, job = xi.job.COR, level = 75 })
        skipIntroductions(player)
        player:addQuest(xi.questLog.AHT_URHGAN, xi.quest.id.ahtUrhgan.AGAINST_ALL_ODDS)
        xi.test.world:setVanaDay(xi.day.WINDSDAY)
        xi.test.world:setVanaTime(6, 0)
        corsair:setVar(player, 'Option', 2)
        corsair:setVar(player, 'Prog', 3)
        local door = GetNPCByID(zones[xi.zone.BASTOK_MINES].npc.LELEROON_BLUE_DOOR)
        local fee = { itemId = xi.item.IMPERIAL_MYTHRIL_PIECE, quantity = 4 }
        player:addItem(fee.itemId, fee.quantity)
        player.actions:tradeNpc(door, { fee }, { eventId = 524 })
        assert(player:getItemCount(fee.itemId) == 0 and corsair:getVar(player, 'Prog') == 4, 'the commission was not paid')
        pass(61)
        player.entities:gotoAndTrigger(door, { eventId = 523 })
        player:gotoZone(xi.zone.ZERUHN_MINES)
        player:gotoZone(xi.zone.BASTOK_MINES)
        player.entities:gotoAndTrigger(GetNPCByID(zones[xi.zone.BASTOK_MINES].npc.LELEROON_BLUE_DOOR), { eventId = 522 })
        assert(player:hasItem(xi.item.CORSAIRS_BOTTES), 'the piece was not delivered')
    end)

    it('shortens only the day between the last Zilart and Promathia chapters', function()
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.RULUDE_GARDENS, level = 75 })
        xi.test.world:setVanaTime(6, 0)
        local id = xi.quest.id.jeuno
        local function timer(quest) return xi.quest.getVar(player, xi.questLog.JEUNO, quest, 'Timer') end
        xi.quest.setVar(player, xi.questLog.JEUNO, id.SHADOWS_OF_THE_DEPARTED, 'Timer', VanadielUniqueDay() + 1)
        xi.handheldSolo.startWait(player, 'Shadows')
        assert(not xi.handheldSolo.waitOver(player, 'Shadows', timer(id.SHADOWS_OF_THE_DEPARTED)), 'no wait at all')
        -- An unfinished earlier chapter still blocks the next one after the minute.
        pass(61)
        assert(xi.handheldSolo.waitOver(player, 'Shadows', timer(id.SHADOWS_OF_THE_DEPARTED)), 'the minute never ended')
        player.entities:gotoAndTrigger('Nomad_Moogle')
        assert(player:getQuestStatus(xi.questLog.JEUNO, id.SHADOWS_OF_THE_DEPARTED) == xi.questStatus.QUEST_AVAILABLE, 'story order was skipped')
        -- Apocalypse Nigh keeps its own clock, separate from the earlier chapter.
        assert(not xi.handheldSolo.waitOver(player, 'Apocalypse', VanadielUniqueDay() + 1), 'two chapters share one clock')
    end)
end)
