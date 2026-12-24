-- Saved party presets, behaviour, situational outfits and advanced rules.
-- Nothing here is seeded. A world without any row keeps the previous behaviour.
-- Deleting a mate also removes it from every preset, so a new recruit in the
-- same slot cannot inherit an older mate's place, outfit or rules.
CREATE TABLE IF NOT EXISTS handheld_squad_presets (
    charid INT UNSIGNED NOT NULL,
    preset TINYINT UNSIGNED NOT NULL,
    name VARCHAR(20) NOT NULL,
    PRIMARY KEY (charid, preset),
    CONSTRAINT handheld_preset_number CHECK (preset BETWEEN 1 AND 5),
    CONSTRAINT handheld_preset_owner FOREIGN KEY (charid) REFERENCES chars(charid) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE IF NOT EXISTS handheld_squad_preset_mates (
    charid INT UNSIGNED NOT NULL,
    preset TINYINT UNSIGNED NOT NULL,
    position TINYINT UNSIGNED NOT NULL,
    slot TINYINT UNSIGNED NOT NULL,
    main_job TINYINT UNSIGNED NOT NULL,
    sub_job TINYINT UNSIGNED NOT NULL DEFAULT 0,
    role VARCHAR(12) NOT NULL DEFAULT 'auto',
    use_gear TINYINT UNSIGNED NOT NULL DEFAULT 1,
    use_rules TINYINT UNSIGNED NOT NULL DEFAULT 1,
    PRIMARY KEY (charid, preset, position),
    UNIQUE KEY handheld_preset_mate (charid, preset, slot),
    KEY handheld_preset_member (charid, slot),
    CONSTRAINT handheld_preset_position CHECK (position BETWEEN 1 AND 5),
    CONSTRAINT handheld_preset_parent FOREIGN KEY (charid, preset)
        REFERENCES handheld_squad_presets(charid, preset) ON DELETE CASCADE,
    CONSTRAINT handheld_preset_member FOREIGN KEY (charid, slot)
        REFERENCES handheld_squad_mates(charid, slot) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- One row per changed behaviour setting. Missing settings use the role default.
CREATE TABLE IF NOT EXISTS handheld_squad_settings (
    charid INT UNSIGNED NOT NULL,
    slot TINYINT UNSIGNED NOT NULL,
    setting VARCHAR(24) NOT NULL,
    value INT NOT NULL,
    PRIMARY KEY (charid, slot, setting),
    CONSTRAINT handheld_setting_owner FOREIGN KEY (charid, slot)
        REFERENCES handheld_squad_mates(charid, slot) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- handheld_squad_gear stays the combat outfit. These rows replace individual
-- equipment slots while idle, resting, casting or using a weapon skill.
CREATE TABLE IF NOT EXISTS handheld_squad_gear_sets (
    charid INT UNSIGNED NOT NULL,
    slot TINYINT UNSIGNED NOT NULL,
    job TINYINT UNSIGNED NOT NULL,
    situation VARCHAR(8) NOT NULL,
    equip_slot TINYINT UNSIGNED NOT NULL,
    itemid SMALLINT UNSIGNED NOT NULL,
    PRIMARY KEY (charid, slot, job, situation, equip_slot),
    CONSTRAINT handheld_gear_set_slot CHECK (equip_slot < 16),
    CONSTRAINT handheld_gear_set_owner FOREIGN KEY (charid, slot)
        REFERENCES handheld_squad_mates(charid, slot) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- Advanced rules use identifiers from the server's allowlist. The map validates
-- each row again when a mate is called, so a damaged row is skipped and reported.
CREATE TABLE IF NOT EXISTS handheld_squad_rules (
    charid INT UNSIGNED NOT NULL,
    slot TINYINT UNSIGNED NOT NULL,
    job TINYINT UNSIGNED NOT NULL,
    position TINYINT UNSIGNED NOT NULL,
    enabled TINYINT UNSIGNED NOT NULL DEFAULT 1,
    target VARCHAR(12) NOT NULL,
    cond1 VARCHAR(16) NOT NULL,
    arg1 INT NOT NULL DEFAULT 0,
    cond2 VARCHAR(16) NOT NULL DEFAULT '',
    arg2 INT NOT NULL DEFAULT 0,
    action VARCHAR(12) NOT NULL,
    choice INT NOT NULL DEFAULT 0,
    cooldown SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    gear VARCHAR(8) NOT NULL DEFAULT '',
    PRIMARY KEY (charid, slot, job, position),
    CONSTRAINT handheld_rule_position CHECK (position BETWEEN 1 AND 16),
    CONSTRAINT handheld_rule_owner FOREIGN KEY (charid, slot)
        REFERENCES handheld_squad_mates(charid, slot) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
