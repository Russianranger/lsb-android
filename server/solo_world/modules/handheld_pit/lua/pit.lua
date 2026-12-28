-----------------------------------
-- Local Pankration: shared values and helpers.
--
-- The monster lives in its owner's official soul reflector, as it did on retail.
-- handheld_pit.cpp keeps the open match, the standings and the prizes. Nothing here
-- runs while nobody visits The Colosseum.
--
-- The match rules, orders and feral skill effects follow XI: Forever Offline's
-- Pankration module (https://github.com/Hurami89/xi-forever-offline-server, GPL-3.0,
-- reviewed at 0effd89), which cites BG Wiki, Shoya's Feral Skills Guide and Allakhazam.
-- Retail never published most of the numbers, so they are that project's or this one's.
-----------------------------------
require('modules/module_utils')
require('scripts/globals/pankration')

xi.handheldPit = xi.handheldPit or {}
local pit = xi.handheldPit

pit.LEVEL_CAP     = 50
pit.ROUND         = 180 -- seconds
pit.WARNING       = 60
pit.COUNTDOWN     = 10
pit.JETTON_LIMIT  = 100000000
pit.MAX_DISCIPLINE = 127
pit.MAX_TEMPER    = 15
pit.INNATE_SLOT   = 6
pit.EXTRA_SLOT    = 7
pit.FERAL_SLOTS   = 7

-- One set of officials per cage. Platforms stand by the speaking tubes. The monsters
-- start on the two sides of the sunken cage floor: { x, y, z, rotation }.
pit.cages =
{
    { name = 'Annihilation', registrar = 'Kaheema', official = 'Kanawawa', manager = 'Abhrem',  screener = 'Kadjayhal', forger = 'Bebo_Jhatabia',
      platform = { -554, -5.6,  43, 128 }, ally = { -568, 1.8,  46, 192 }, foe = { -568, 1.8,  34, 64 } },
    { name = 'Bloodlust',    registrar = 'Rayeewa', official = 'Kumumu',   manager = 'Idjham',  screener = 'Ghalizham', forger = 'Masya_Rhaliduva',
      platform = { -554, -5.6, -43, 128 }, ally = { -568, 1.8, -34, 192 }, foe = { -568, 1.8, -46, 64 } },
    { name = 'Carnage',      registrar = 'Tadeewa', official = 'Nalpupu',  manager = 'Biwhal',  screener = 'Wharoub',   forger = 'Saco_Alyahka',
      platform = { -502, -5.6,  43, 0 },   ally = { -488, 1.8,  46, 192 }, foe = { -488, 1.8,  34, 64 } },
    { name = 'Diablo',       registrar = 'Salyadh', official = 'Niwawa',   manager = 'Whashai', screener = 'Zhashdi',   forger = 'Vyki_Parabuji',
      platform = { -502, -5.6, -43, 0 },   ally = { -488, 1.8, -34, 192 }, foe = { -488, 1.8, -46, 64 } },
}

-- These characters have no script of their own on the supported server. Zandjarl has.
xi.module.ensureTable('xi.zones.The_Colosseum.mobs.Pit_Monster')
xi.module.ensureTable('xi.zones.The_Colosseum.npcs.Speaking_Tubes')
for _, cage in ipairs(pit.cages) do
    for _, duty in ipairs({ 'registrar', 'official', 'manager', 'screener', 'forger' }) do
        xi.module.ensureTable('xi.zones.The_Colosseum.npcs.' .. cage[duty])
    end
end

pit.enabled = function()
    return xi.handheldSolo == nil or xi.handheldSolo.enabled('pankration')
end

-- Every handler of the Pit's own staff starts here.
pit.open = function(player, npc)
    if pit.enabled() then return true end
    pit.say(player, npc, 'The Pit is closed. Your monsters, jettons and standings are kept.')
    return false
end

-----------------------------------
-- Words
-----------------------------------
pit.say = function(player, npc, text)
    player:printToPlayer(text, xi.msg.channel.SAY, npc:getPacketName())
end

pit.note = function(player, text)
    player:printToPlayer('[Pit] ' .. text, xi.msg.channel.SYSTEM_3)
end

-- A menu travels in one chat packet, and the client answers with the title and the
-- chosen option in another. Long lists continue on a next page. Two options of one menu
-- never share a label.
local MENU_BYTES, ANSWER_BYTES = 150, 80
pit.menu = function(player, title, options)
    local function page(first)
        local size, shown, longest = #title + 2, {}, 0
        for index = first, #options do
            local label = options[index][1]
            local more = index < #options and #'More' + 2 or 0
            if #shown > 0 and size + #label + 2 + more > MENU_BYTES then
                shown[#shown + 1] = { 'More', function() page(index) end }
                break
            end
            size, longest = size + #label + 2, math.max(longest, #label)
            shown[#shown + 1] = options[index]
        end
        local menu = { title = string.sub(title, 1, ANSWER_BYTES - longest), options = shown }
        -- The menu being answered is cleared after its answer, so the next one waits a moment.
        player:timer(50, function(p) p:customMenu(menu) end)
    end
    page(1)
end

local words = {}
pit.word = function(enum, value)
    if not words[enum] then
        local list = {}
        for key, entry in pairs(enum) do
            list[entry] = string.gsub(string.lower(string.gsub(key, '_', ' ')), '(%a)(%w*)', function(first, rest) return string.upper(first) .. rest end)
        end
        words[enum] = list
    end
    return words[enum][value] or '#' .. value
end

pit.monsterName = function(monster)
    return pit.word(xi.pankration.firstName, monster.nameFirst) .. ' ' .. pit.word(xi.pankration.secondName, monster.nameLast)
end

-----------------------------------
-- Monsters
-----------------------------------
-- A reflector stores only a template ID. species.txt lists what the Pit needs to show
-- it, and is searched once per monster. nil means that the Pit cannot show this one.
local shown = {}
pit.species = function(pool)
    if shown[pool] == nil then
        local file = assert(io.open('modules/handheld_pit/species.txt'))
        local model, size, hitbox, skills, family, ecosystem, name =
            string.match(file:read('*a'), '\n' .. pool .. ' (%d+) (%d+) (%d+) (%d+) (%d+) (%S+) (%S+)\n')
        file:close()
        shown[pool] = model and { pool = pool, model = tonumber(model), size = tonumber(size), hitbox = tonumber(hitbox) / 10, skills = tonumber(skills),
            family = tonumber(family), ecosystem = ecosystem, name = string.gsub(name, '_', ' ') } or false
    end
    return shown[pool] or nil
end

-- The carried monster: its item and its data, or nil.
pit.carried = function(player)
    local item = player:findItem(xi.item.OFFICIAL_SOUL_REFLECTOR, xi.inventoryLocation.INVENTORY)
    local monster = item and item:getExData()
    if monster and (monster.poolId or 0) ~= 0 then return item, monster end
end

pit.expToNext = function(level)
    return math.min(100 + 3 * level, 250)
end

-- What a match pays, by how far the opponent's level is above yours. Jettons equal experience.
local pay =
{
    { 8, 200, 100 }, { 6, 175, 75 }, { 4, 150, 50 }, { 2, 125, 25 }, { -1, 100, 5 }, { -3, 75, 5 }, { -5, 50, 5 }, { -7, 25, 5 }, { -99, 5, 5 },
}
pit.matchPay = function(own, foe, outcome)
    for _, row in ipairs(pay) do
        if foe - own >= row[1] then
            if outcome == 'win' then return row[2] end
            return outcome == 'draw' and math.floor(row[2] / 2) or outcome == 'loss' and row[3] or 0
        end
    end
    return 0
end

local function clamp(value, least, most)
    return math.max(least, math.min(most, value))
end
pit.clamp = clamp

-- The monster after its match, as written to the reflector when the result is collected.
pit.afterMatch = function(monster, match)
    local level, exp = monster.level, monster.exp + match.exp
    while level < pit.LEVEL_CAP and exp >= pit.expToNext(level) do
        exp = exp - pit.expToNext(level)
        level = level + 1
    end
    local skills, grown = pit.copySkills(monster.feralSkills), 0
    for _, skill in ipairs(skills) do
        if pit.skillGrows(skill.skillId) and skill.level < pit.SKILL_CAP then
            skill.level = skill.level + 1
            grown = grown + 1
        end
    end
    return
    {
        level          = level,
        exp            = level < pit.LEVEL_CAP and exp or 0,
        discipline     = clamp(monster.discipline + match.discipline, 0, pit.MAX_DISCIPLINE),
        temperament    = clamp(monster.temperament + match.temper, 0, pit.MAX_TEMPER),
        aggressiveness = clamp(monster.aggressiveness + match.aggression, 0, pit.MAX_TEMPER),
        feralSkills    = skills,
    }, grown
end

pit.describe = function(monster)
    local species = pit.species(monster.poolId)
    local lines =
    {
        string.format('%s, level %d%s. %s', pit.monsterName(monster), monster.level, species and ' ' .. species.name or '',
            monster.level < pit.LEVEL_CAP and string.format('%d of %d experience to the next level.', monster.exp, pit.expToNext(monster.level)) or 'It has reached the highest level.'),
        string.format('Discipline %s. Temperament %s. Aggressiveness %s.',
            string.lower(pit.word(xi.pankration.discipline, math.floor(monster.discipline / 16))),
            string.lower(pit.word(xi.pankration.temperament, math.floor(monster.temperament / 2))),
            string.lower(pit.word(xi.pankration.aggressiveness, math.floor(monster.aggressiveness / 2)))),
    }
    for _, line in ipairs(pit.skillLines(monster)) do lines[#lines + 1] = line end
    return lines
end

-- Weeks since Monday 1970-01-05 00:00 UTC. The weekly competition turns over on
-- Monday at 00:00 UTC, like XI: Forever Offline's, not at conquest's Japanese midnight.
pit.week = function(now)
    return math.floor(((now or GetSystemTime()) - 345600) / 604800)
end
