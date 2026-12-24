-- Exercise the original quest and NPC handlers through the packet-based test client.
describe('Handheld solo quest waits', function()
    local permit = Quest:new(xi.questLog.JEUNO, xi.quest.id.jeuno.THE_ROAD_TO_AHT_URHGAN)

    local function visitFaursel()
        local player = xi.test.world:spawnPlayer()
        -- Avoid unrelated expansion introduction events on entering Jeuno.
        player:addMission(xi.mission.log_id.ASA, xi.mission.id.asa.BURGEONING_DREAD)
        player:addMission(xi.mission.log_id.ACP, xi.mission.id.acp.A_CRYSTALLINE_PROPHECY_FIN)
        player:addMission(xi.mission.log_id.ROV, xi.mission.id.rov.A_RHAPSODY_FOR_THE_AGES)
        player:addMission(xi.mission.log_id.SOA, xi.mission.id.soa.ABOMINATION)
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
end)
