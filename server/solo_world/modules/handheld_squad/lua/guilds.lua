-----------------------------------
-- Read-only guild overview for the companion screen. It calls the functions the
-- representatives use, and never rolls a shop over, grants points or signs anything.
-----------------------------------
require('modules/module_utils')
xi.handheldSquad = xi.handheldSquad or {}
local squad = xi.handheldSquad
squad.actions, squad.reads = squad.actions or {}, squad.reads or {}

-- One city shop per craft. Its hours come from the same table as the shop itself.
local crafts =
{
    { id = xi.guild.FISHING,      name = 'Fishing',      shop = 'Babubu',          place = 'Port Windurst' },
    { id = xi.guild.WOODWORKING,  name = 'Woodworking',  shop = 'Chaupire',        place = "Northern San d'Oria" },
    { id = xi.guild.SMITHING,     name = 'Smithing',     shop = 'Doggomehr',       place = "Northern San d'Oria" },
    { id = xi.guild.GOLDSMITHING, name = 'Goldsmithing', shop = 'Visala',          place = 'Bastok Markets' },
    { id = xi.guild.CLOTHCRAFT,   name = 'Clothcraft',   shop = 'Kuzah_Hpirohpon', place = 'Windurst Woods' },
    { id = xi.guild.LEATHERCRAFT, name = 'Leathercraft', shop = 'Kueh_Igunahmori', place = "Southern San d'Oria" },
    { id = xi.guild.BONECRAFT,    name = 'Bonecraft',    shop = 'Shih_Tayuun',     place = 'Windurst Woods' },
    { id = xi.guild.ALCHEMY,      name = 'Alchemy',      shop = 'Maymunah',        place = 'Bastok Mines' },
    { id = xi.guild.COOKING,      name = 'Cooking',      shop = 'Kopopo',          place = 'Windurst Waters' },
}
local ranks = { [0] = 'Amateur', 'Recruit', 'Initiate', 'Novice', 'Apprentice', 'Journeyman', 'Craftsman', 'Artisan', 'Adept', 'Veteran', 'Expert', 'Authority' }
local days = { [0] = 'Firesday', 'Earthsday', 'Watersday', 'Windsday', 'Iceday', 'Lightningday', 'Lightsday', 'Darksday' }

-- One Vana'diel minute lasts 2.4 seconds.
local function realSeconds(minutes) return math.ceil(minutes * 2.4) end

local function shopHours(craft, now)
    local shop = xi.data and xi.data.guildShops and xi.data.guildShops[craft.shop]
    if not shop or not shop.hours then return nil end
    local opens, closes = shop.hours[1] * 60, shop.hours[2] * 60
    local closedToday = xi.settings.main.GUILD_SHOP_HOLIDAYS and shop.holiday == VanadielDayOfTheWeek()
    local row = { name = craft.shop:gsub('_', ' '), place = craft.place, opens = shop.hours[1], closes = shop.hours[2],
        holiday = xi.settings.main.GUILD_SHOP_HOLIDAYS and days[shop.holiday] or nil }
    if not closedToday and now >= opens and now < closes then
        row.open, row.changes = true, realSeconds(closes - now)
    else
        -- A weekly holiday moves the next opening one more day ahead.
        local wait = now < opens and opens - now or 1440 - now + opens
        local nextDay = now < opens and VanadielDayOfTheWeek() or (VanadielDayOfTheWeek() + 1) % 8
        if xi.settings.main.GUILD_SHOP_HOLIDAYS and shop.holiday == nextDay then wait = wait + 1440 end
        row.open, row.changes = false, realSeconds(wait)
    end
    return row
end

squad.reads.guilds = true
squad.actions.guilds = function(player, roster)
    local now = VanadielHour() * 60 + VanadielMinute()
    local primary = player:getCharVar('[GUILD]currentGuild') - 1
    local data =
    {
        character = player:getName(), guilds = {}, ventures = {}, pointsReset = math.max(0, JstMidnight() - GetSystemTime()),
        delivery = realSeconds(1440 - now), hour = VanadielHour(), minute = VanadielMinute(), day = days[VanadielDayOfTheWeek()],
    }
    for _, craft in ipairs(crafts) do
        -- Skill and currency come from the representatives' own table.
        local skill, currency = xi.crafting.guildTable[craft.id][1], xi.crafting.guildTable[craft.id][2]
        local rank = player:getSkillRank(skill)
        local contract = craft.id == primary and 'primary' or player:getCharVar('[HHGuild]contract_' .. craft.id) ~= 0 and 'extra' or 'none'
        local row =
        {
            id = craft.id, name = craft.name, contract = contract, rank = rank, rankName = ranks[rank] or 'Rank ' .. rank,
            skill = player:getCharSkillLevel(skill) / 10, points = player:getCurrency(currency), shop = shopHours(craft, now),
            canSign = contract == 'none' and rank >= 3,
        }
        if contract ~= 'none' then
            local item, remaining = player:getCurrentGPItem(craft.id)
            local wanted = item and item > 0 and GetItemByID(item)
            row.item = wanted and item or 0
            row.itemName = wanted and wanted:getName():gsub('_', ' ') or ''
            row.held = wanted and player:getItemCount(item) or 0
            row.remaining = remaining or 0
            -- The original single-contract rule stores 1 for the day of a guild change.
            row.waiting = contract == 'primary' and player:getCharVar('[GUILD]daily_points') == 1
        end
        data.guilds[#data.guilds + 1] = row
    end
    for slot, assignment in pairs(HandheldVentures(player:getID())) do
        data.ventures[#data.ventures + 1] =
        {
            slot = slot, name = roster[slot] and roster[slot].name or 'Slot ' .. slot, task = assignment.task, seconds = math.max(0, assignment.seconds or 0),
        }
    end
    table.sort(data.ventures, function(a, b) return a.seconds < b.seconds end)
    return true, '', data
end
