-----------------------------------
-- Local Pankration: the trainers who are always in the Pit, from the bottom of each
-- ladder to its top. pool is the monster's template on the supported server, and the
-- two name parts are numbers of xi.pankration.firstName and secondName.
-----------------------------------
require('modules/module_utils')

xi.handheldPit = xi.handheldPit or {}

local first, last = xi.pankration.firstName, xi.pankration.secondName

xi.handheldPit.trainers =
{
    { -- Novice
        { trainer = 'Yasheef',          pool = 583,  name = { first.NIMBLE, last.CRITTER }, temperament = 8, aggressiveness = 9, skills = {} }, -- yellow bee
        { trainer = 'Tipo-Ripo',        pool = 97,   name = { first.THE, last.DANCER }, temperament = 5, aggressiveness = 6, skills = { 'HP_MAX_50' } }, -- mandragora
        { trainer = 'Dahmira',          pool = 378,  name = { first.HYPER, last.CRITTER }, temperament = 11, aggressiveness = 10, skills = { 'EVASION_15PCT' } }, -- rabbit
        { trainer = 'Obrusk',           pool = 28,   name = { first.WRITHING, last.BEAST }, temperament = 3, aggressiveness = 4, skills = { 'DEFENSE_15PCT' } }, -- worm
        { trainer = 'Lanni',            pool = 663,  name = { first.POISON, last.MONSTER }, temperament = 6, aggressiveness = 5, skills = { 'POISONING_ATTACK' } }, -- funguar
        { trainer = 'Cazeed',           pool = 254,  name = { first.COMBAT, last.CARNIFEX }, temperament = 4, aggressiveness = 3, skills = { 'DEFENSE_BONUS' } }, -- crab
        { trainer = 'Mimbo-Nambo',      pool = 41,   name = { first.SILENT, last.HOWL }, temperament = 9, aggressiveness = 8, skills = { 'INSTANT_BLINK', 'HP_MAX_50' } }, -- bat
        { trainer = 'Fairuza',          pool = 539,  name = { first.MIGHTY, last.BEAST }, temperament = 7, aggressiveness = 11, skills = { 'VIT_25', 'HP_MAX_BONUS' } }, -- sheep
        { trainer = 'Grettel',          pool = 67,   name = { first.DEADLY, last.BUTCHER }, temperament = 12, aggressiveness = 12, skills = { 'ATTACK_15PCT', 'POISONING_ATTACK' } }, -- spider
        { trainer = 'Halmaad',          pool = 337,  name = { first.SAVAGE, last.FANG }, temperament = 10, aggressiveness = 13, skills = { 'ATTACK_BONUS', 'INSTANT_PROTECT' } }, -- hill lizard
    },
    { -- Veteran
        { trainer = 'Zubeyda',          pool = 394,  name = { first.WRITHING, last.CRITTER }, temperament = 4, aggressiveness = 5, skills = { 'INSTANT_PROTECT' } }, -- crawler
        { trainer = 'Kolgrim',          pool = 244,  name = { first.INVINCIBLE, last.BEAST }, temperament = 5, aggressiveness = 3, skills = { 'DEFENSE_BONUS' } }, -- beetle
        { trainer = 'Sorelle',          pool = 77,   name = { first.NIMBLE, last.CYCLONE }, temperament = 10, aggressiveness = 9, skills = { 'ACCURACY_BONUS' } }, -- bird
        { trainer = 'Pano-Tano',        pool = 476,  name = { first.DARK, last.DARKNESS }, temperament = 6, aggressiveness = 6, skills = { 'BLINDING_ATTACK' } }, -- hecteye
        { trainer = 'Rashidah',         pool = 515,  name = { first.RADIANT, last.DANCER }, temperament = 7, aggressiveness = 8, skills = { 'INSTANT_BLINK', 'VIT_BONUS' } }, -- sapling
        { trainer = 'Jorgun',           pool = 163,  name = { first.POISON, last.FANG }, temperament = 12, aggressiveness = 12, skills = { 'POISONING_ATTACK', 'ATTACK_BONUS' } }, -- scorpion
        { trainer = 'Qamra',            pool = 38,   name = { first.PUTRID, last.MONSTER }, temperament = 3, aggressiveness = 4, skills = { 'INSTANT_PHALANX', 'HP_MAX_BONUS' } }, -- slime
        { trainer = 'Vessane',          pool = 578,  name = { first.GIANT, last.BEAST }, temperament = 8, aggressiveness = 7, skills = { 'HP_MAX_15PCT', 'STR_25' } }, -- dhalmel
        { trainer = 'Bibisu',           pool = 271,  name = { first.RABID, last.CRITTER }, temperament = 13, aggressiveness = 10, skills = { 'EVASION_BONUS', 'DISPELLING_ATTACK' } }, -- fly
        { trainer = 'Tarjik',           pool = 962,  name = { first.BRUTAL, last.FLAYER }, temperament = 11, aggressiveness = 13, skills = { 'DOUBLE_ATTACK_RATE_15PCT', 'ATTACK_15PCT' } }, -- raptor
        { trainer = 'Inaya',            pool = 371,  name = { first.MERCILESS, last.BUTCHER }, temperament = 9, aggressiveness = 11, skills = { 'SLOWING_ATTACK', 'HP_MAX_15PCT' } }, -- flytrap
        { trainer = 'Stonefoot',        pool = 1181, name = { first.SERPENTINE, last.FIST }, temperament = 5, aggressiveness = 9, skills = { 'PARALYZING_ATTACK', 'DEFENSE_BONUS' } }, -- eft
        { trainer = 'Alarique',         pool = 667,  name = { first.RAGING, last.FANG }, temperament = 14, aggressiveness = 14, skills = { 'DOUBLE_ATTACK', 'ATTACK_BONUS' } }, -- tiger
        { trainer = 'Koppu-Toppu',      pool = 596,  name = { first.HOSTILE, last.DANCER }, temperament = 10, aggressiveness = 8, skills = { 'INSTANT_HASTE', 'ACCURACY_BONUS' } }, -- sabotender
        { trainer = 'Nadirah',          pool = 1191, name = { first.MIGHTY, last.GLADIATOR }, temperament = 8, aggressiveness = 12, skills = { 'HP_MAX_RATE_BONUS', 'ATTACK_BONUS', 'INSTANT_PROTECT' } }, -- goobbue
    },
    { -- Master
        { trainer = 'Shahrazin',        pool = 765,  name = { first.NIMBLE, last.DANCER }, temperament = 12, aggressiveness = 9, skills = { 'EVASION_BONUS', 'INSTANT_HASTE' } }, -- colibri
        { trainer = 'Ogrim',            pool = 361,  name = { first.BRUTAL, last.BEAST }, temperament = 6, aggressiveness = 10, skills = { 'ATTACK_BONUS', 'HP_MAX_15PCT' } }, -- bugard
        { trainer = 'Melisande',        pool = 136,  name = { first.PUTRID, last.HOWL }, temperament = 5, aggressiveness = 6, skills = { 'INSTANT_PHALANX', 'POISONING_ATTACK', 'SLOWING_ATTACK' } }, -- morbol
        { trainer = 'Chachapo',         pool = 197,  name = { first.HYPER, last.CYCLONE }, temperament = 13, aggressiveness = 11, skills = { 'DOUBLE_ATTACK', 'ACCURACY_BONUS' } }, -- apkallu
        { trainer = 'Yildrim',          pool = 586,  name = { first.CYCLOPEAN, last.BUTCHER }, temperament = 7, aggressiveness = 7, skills = { 'DEFENSE_BONUS', 'DAMAGE_RESISTANCE_15PCT' } }, -- antlion
        { trainer = 'Brannoc',          pool = 362,  name = { first.RAGING, last.GLADIATOR }, temperament = 14, aggressiveness = 14, skills = { 'ATTACK_BONUS', 'DOUBLE_ATTACK', 'STR_25' } }, -- ram
        { trainer = 'Samiyya',          pool = 280,  name = { first.DEADLY, last.HOWL }, temperament = 9, aggressiveness = 8, skills = { 'CURSE_ATTACK', 'INSTANT_PROTECT', 'EVASION_15PCT' } }, -- cockatrice
        { trainer = 'Durgrun',          pool = 289,  name = { first.INVINCIBLE, last.FIST }, temperament = 3, aggressiveness = 2, skills = { 'DAMAGE_RESISTANCE_BONUS', 'DEFENSE_BONUS' } }, -- golem
        { trainer = 'Evarelle',         pool = 52,   name = { first.BLOODY, last.HEART }, temperament = 15, aggressiveness = 13, skills = { 'ATTACK_BONUS', 'ADDITIONAL_FIRE_DAMAGE_25', 'INSTANT_BLAZE_SPIKES' } }, -- bomb
        { trainer = 'Popolo-Mopolo',    pool = 288,  name = { first.SILENT, last.DARKNESS }, temperament = 2, aggressiveness = 4, skills = { 'INSTANT_PHALANX', 'DAMAGE_RESISTANCE_15PCT', 'MAGIC_DEFENSE_15PCT' } }, -- magic pot
        { trainer = 'Khazin',           pool = 281,  name = { first.TENEBROUS, last.FANG }, temperament = 11, aggressiveness = 12, skills = { 'TRIPLE_ATTACK_RATE_15PCT', 'ACCURACY_BONUS', 'PARALYZING_ATTACK' } }, -- coeurl
        { trainer = 'Torvald',          pool = 553,  name = { first.THE, last.GLADIATOR }, temperament = 8, aggressiveness = 11, skills = { 'HP_MAX_RATE_BONUS', 'ATTACK_BONUS', 'STR_BONUS' } }, -- buffalo
        { trainer = 'Zahrine',          pool = 36,   name = { first.CELESTIAL, last.CYCLONE }, temperament = 10, aggressiveness = 7, skills = { 'INSTANT_BLINK', 'ADDITIONAL_FIRE_DAMAGE', 'EVASION_BONUS' } }, -- wamoura
        { trainer = 'Ironjaw',          pool = 3057, name = { first.MERCILESS, last.FLAYER }, temperament = 12, aggressiveness = 14, skills = { 'TRIPLE_ATTACK', 'ATTACK_BONUS' } }, -- orobon
        { trainer = 'Celestine',        pool = 286,  name = { first.DRACHEN, last.ERUDITE }, temperament = 4, aggressiveness = 5, skills = { 'DAMAGE_RESISTANCE_BONUS', 'INSTANT_SHELL', 'INSTANT_PROTECT', 'DISPELLING_ATTACK' } }, -- doll
        { trainer = 'Nanagu',           pool = 335,  name = { first.NECRO, last.HOWL }, temperament = 13, aggressiveness = 12, skills = { 'DRAINING_ATTACK', 'DOUBLE_ATTACK_RATE_15PCT', 'ATTACK_15PCT' } }, -- hound
        { trainer = 'Farrokh',          pool = 1007, name = { first.RELENTLESS, last.CARNIFEX }, temperament = 11, aggressiveness = 13, skills = { 'ATTACK_BONUS', 'DOUBLE_ATTACK', 'HP_MAX_RATE_BONUS' } }, -- manticore
        { trainer = 'Wulfrun',          pool = 199,  name = { first.DARK, last.GLADIATOR }, temperament = 15, aggressiveness = 15, skills = { 'STORE_TP', 'ATTACK_BONUS', 'ACCURACY_BONUS' } }, -- evil weapon
        { trainer = 'Laylani',          pool = 647,  name = { first.RADIANT, last.CYCLONE }, temperament = 9, aggressiveness = 9, skills = { 'INSTANT_HASTE', 'DOUBLE_ATTACK', 'EVASION_BONUS', 'INSTANT_BLINK' } }, -- puk
        { trainer = 'Basirah',          pool = 768,  name = { first.CYCLOPEAN, last.HEART }, temperament = 6, aggressiveness = 8, skills = { 'AUTO_REGEN', 'HP_MAX_RATE_BONUS', 'DEFENSE_BONUS' } }, -- treant
    },
    { -- Champion
        { trainer = 'Old Rafiq',        pool = 769,  name = { first.WRITHING, last.CARNIFEX }, temperament = 8, aggressiveness = 7, skills = { 'INSTANT_PHALANX', 'HP_MAX_RATE_BONUS', 'SLOWING_ATTACK', 'AUTO_REGEN' } }, -- sea monk
        { trainer = 'Ysolde',           pool = 431,  name = { first.TENEBROUS, last.DANCER }, temperament = 14, aggressiveness = 10, skills = { 'AMNESIA_ATTACK', 'EVASION_BONUS', 'INSTANT_HASTE' } }, -- imp
        { trainer = 'Gromm',            pool = 952,  name = { first.HOWLING, last.CYCLONE }, temperament = 12, aggressiveness = 13, skills = { 'TRIPLE_ATTACK_RATE_15PCT', 'ATTACK_BONUS', 'ACCURACY_BONUS', 'INSTANT_PROTECT' } }, -- roc
        { trainer = 'Tetewa-Potewa',    pool = 106,  name = { first.PUTRID, last.BUTCHER }, temperament = 5, aggressiveness = 6, skills = { 'DAMAGE_RESISTANCE_BONUS', 'HP_MAX_RATE_BONUS', 'POISONING_ATTACK', 'VIRAL_ATTACK' } }, -- ameretat
        { trainer = 'Azhar the Quiet',  pool = 607,  name = { first.SILENT, last.FLAYER }, temperament = 10, aggressiveness = 12, skills = { 'DRAINING_ATTACK', 'DOUBLE_ATTACK', 'ATTACK_BONUS', 'STR_25' } }, -- skeleton
        { trainer = 'Serafine',         pool = 1787, name = { first.GIANT, last.GLADIATOR }, temperament = 7, aggressiveness = 9, skills = { 'HP_MAX_RATE_BONUS', 'DEFENSE_BONUS', 'ATTACK_BONUS', 'DOUBLE_ATTACK' } }, -- marid
        { trainer = 'Mordekk',          pool = 4355, name = { first.SERPENTINE, last.DARKNESS }, temperament = 9, aggressiveness = 11, skills = { 'DAMAGE_RESISTANCE_BONUS', 'ATTACK_BONUS', 'DOUBLE_ATTACK', 'ACCURACY_BONUS' } }, -- wivre
        { trainer = 'Shirin',           pool = 338,  name = { first.UNDEAD, last.HEART }, temperament = 13, aggressiveness = 8, skills = { 'INSTANT_DREAD_SPIKES', 'CURSE_ATTACK', 'STORE_TP' } }, -- ghost
        { trainer = 'Aldemund',         pool = 1327, name = { first.DRACHEN, last.FANG }, temperament = 11, aggressiveness = 13, skills = { 'ATTACK_SPEED_BONUS', 'ATTACK_BONUS', 'ACCURACY_BONUS' } }, -- wyvern
        { trainer = 'Zahir',            pool = 2222, name = { first.TRIPLE, last.MONSTER }, temperament = 15, aggressiveness = 15, skills = { 'ATTACK_SPEED_BONUS', 'DOUBLE_ATTACK', 'ATTACK_BONUS' } }, -- khimaira
    },
}
