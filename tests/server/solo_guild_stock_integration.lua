-- Forget a shop completely: the map's memory and everything it saved.
local function forget(name, items)
    xi.guildShops.state[name] = nil
    for _, key in ipairs({ 'start', 'trade', 'full' }) do SetServerVariable('[HHGuild]' .. name .. ':' .. key, 0) end
    for _, id in ipairs(items or {}) do
        SetServerVariable('[HHGuild]' .. name .. ':' .. id, 0)
        SetServerVariable('[HHGuild]' .. name .. ':' .. id .. ':open', 0)
    end
end

describe('Handheld daily guild shop stock', function()
    it('opens a new shop with its full regular shelf, once', function()
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.MHAURA })
        local sheet = xi.item.BRONZE_SHEET -- The catalogue starts at 34 and targets 100
        xi.test.world:setVanaDay(xi.day.WINDSDAY)
        xi.test.world:setVanaTime(9, 0)
        player:setGil(1000000)
        forget('Kamilah', { sheet, xi.item.CHAINMAIL })
        player.entities:gotoAndTrigger('Kamilah')
        local function count() return player.actions:guildBuyList()[sheet].count end
        assert(count() == 100, 'new shop did not open full: ' .. count())
        xi.test.world:skipTime(1)
        player.actions:guildBuy(sheet, 12)
        for _ = 1, 2 do
            xi.guildShops.state.Kamilah = nil
            player.entities:gotoAndTrigger('Kamilah')
            assert(count() == 88, 'restart refilled the opening stock')
        end
        xi.test.world:skipToNextVanaDay()
        xi.test.world:setVanaTime(9, 0)
        xi.guildShops.state.Kamilah = nil
        player.entities:gotoAndTrigger('Kamilah')
        assert(count() == 100, 'next day did not return to the regular target')
    end)

    it('keeps same-day purchases, replenishes one finite delivery, and carries player sales across shutdowns', function()
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.MHAURA })
        local sheet = xi.item.BRONZE_SHEET  -- Kamilah starts with 34 and targets 100
        local armor = xi.item.CHAINMAIL     -- only other players supply it
        xi.test.world:setVanaDay(xi.day.WINDSDAY)
        xi.test.world:setVanaTime(9, 0)
        player:setGil(1000000)
        -- A shop that release 0.8.8 opened earlier today keeps its smaller stock
        -- and the prices quoted from it until the next game day.
        forget('Kamilah', { sheet, armor })
        SetServerVariable('[HHGuild]Kamilah:start', VanadielUniqueDay())
        player.entities:gotoAndTrigger('Kamilah')

        -- Purchase packets from the same character have a 250 ms cooldown.
        -- Advance the simulation's steady clock without changing the shop day.
        local function buy(id, count)
            xi.test.world:skipTime(1)
            player.actions:guildBuy(id, count)
        end

        local function quote(id)
            return player.actions:guildBuyList()[id]
        end

        local function restartShop()
            -- Drop all of the map's RAM for this shop; only the real MariaDB
            -- server_variables survive, just as when xi_map is restarted.
            xi.guildShops.state.Kamilah = nil
            player.entities:gotoAndTrigger('Kamilah')
        end

        local opening = quote(sheet)
        assert(opening and opening.count == 34, 'initial catalog stock')
        for _, count in ipairs({ 12, 12, 10 }) do
            buy(sheet, count)
        end
        assert(quote(sheet).count == 0 and player:getItemCount(sheet) == 34, 'finite purchases')
        buy(sheet, 1)
        restartShop()
        assert(quote(sheet).count == 0 and quote(sheet).price == opening.price, 'same-day reboot restocked or repriced')

        player:addItem(armor, 1)
        player:setGil(999999999)
        player.actions:guildSell(armor, 1)
        assert(player:hasItem(armor), 'refused payout consumed the item')
        assert(player.actions:guildSellList()[armor].count == 0, 'failed player sale changed stock')
        restartShop()
        assert(player.actions:guildSellList()[armor].count == 0, 'failed sale persisted')

        player:setGil(1000000)
        player.actions:guildSell(armor, 1)
        assert(not player:hasItem(armor), 'player sale did not commit')
        restartShop()
        assert(player.actions:guildSellList()[armor].count == 1 and not quote(armor), 'reboot lost sold stock or changed its opening offer')

        xi.test.world:skipToNextVanaDay()
        xi.test.world:setVanaTime(9, 0)
        restartShop()
        assert(quote(sheet).count == 100 and quote(armor).count == 1, 'offline daily delivery')
        assert(quote(sheet).price >= player.actions:guildSellList()[sheet].price, 'same-shop resale profit')
        buy(sheet, 1)
        buy(armor, 1)
        restartShop()
        assert(quote(sheet).count == 99 and quote(armor).count == 0, 'extra same-day delivery')
        xi.test.world:skipVanaDays(9)
        restartShop()
        assert(quote(sheet).count == 100 and not quote(armor), 'long absence exceeded target or manufactured player stock')
    end)

    it('uses the same stock and prices at both NPCs sharing a guild shop', function()
        local player = xi.test.world:spawnPlayer({ zone = xi.zone.SELBINA })
        local rig = xi.item.SABIKI_RIG
        xi.test.world:setVanaDay(xi.day.WINDSDAY)
        xi.test.world:setVanaTime(8, 0)
        player:setGil(1000000)
        player.entities:gotoAndTrigger('Mendoline')
        local opening = player.actions:guildBuyList()[rig]
        player.actions:guildBuy(rig, 1)
        xi.guildShops.state.Graegham = nil
        player.entities:gotoAndTrigger('Graegham')
        local after = player.actions:guildBuyList()[rig]
        assert(after.count == opening.count - 1 and after.price == opening.price, 'alias stock diverged after restart')
    end)
end)
