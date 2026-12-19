-- Local Pankration. A monster itself lives in its owner's official soul reflector.
-- These tables hold what must survive a restart: the open match, the standings, the
-- weekly competition, prizes waiting to be collected and services already bought.
CREATE TABLE IF NOT EXISTS handheld_pit_matches (
    id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
    charid      INT UNSIGNED NOT NULL,
    live        TINYINT UNSIGNED NULL DEFAULT 1 COMMENT '1 while open, NULL once paid or void: one open match per character',
    state       ENUM('booked','running','decided','paid','void') NOT NULL DEFAULT 'booked',
    ladder      TINYINT UNSIGNED NOT NULL COMMENT '0 practice, 1 Novice, 2 Veteran, 3 Master, 4 Champion',
    cage        TINYINT UNSIGNED NOT NULL,
    trainer     TINYINT UNSIGNED NOT NULL COMMENT 'place of the trainer in the list of that ladder, or of the cage in practice',
    monster     BINARY(24) NOT NULL COMMENT 'reflector data at registration',
    own_level   TINYINT UNSIGNED NOT NULL,
    foe_level   TINYINT UNSIGNED NOT NULL,
    outcome     ENUM('none','win','loss','draw','forfeit') NOT NULL DEFAULT 'none',
    exp         SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    jettons     INT UNSIGNED NOT NULL DEFAULT 0,
    discipline  TINYINT NOT NULL DEFAULT 0,
    temper      TINYINT NOT NULL DEFAULT 0,
    aggression  TINYINT NOT NULL DEFAULT 0,
    week        INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'week the match was decided in: weeks since Monday 1970-01-05 00:00 UTC',
    booked_at   INT UNSIGNED NOT NULL DEFAULT 0,
    started_at  INT UNSIGNED NOT NULL DEFAULT 0,
    decided_at  INT UNSIGNED NOT NULL DEFAULT 0,
    closed_at   INT UNSIGNED NOT NULL DEFAULT 0,
    PRIMARY KEY (id),
    UNIQUE KEY one_open (charid, live),
    CONSTRAINT handheld_pit_matches_owner FOREIGN KEY (charid) REFERENCES chars(charid) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS handheld_pit_records (
    charid  INT UNSIGNED NOT NULL,
    ladder  TINYINT UNSIGNED NOT NULL,
    beaten  TINYINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'trainers passed, from the bottom of the ladder',
    wins    INT UNSIGNED NOT NULL DEFAULT 0,
    draws   INT UNSIGNED NOT NULL DEFAULT 0,
    losses  INT UNSIGNED NOT NULL DEFAULT 0,
    PRIMARY KEY (charid, ladder),
    CONSTRAINT handheld_pit_records_owner FOREIGN KEY (charid) REFERENCES chars(charid) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS handheld_pit_weeks (
    charid   INT UNSIGNED NOT NULL,
    week     INT UNSIGNED NOT NULL COMMENT 'weeks since Monday 1970-01-05 00:00 UTC',
    matches  SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    points   SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    place    TINYINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '0 until the week is settled',
    PRIMARY KEY (charid, week),
    CONSTRAINT handheld_pit_weeks_owner FOREIGN KEY (charid) REFERENCES chars(charid) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS handheld_pit_rewards (
    charid     INT UNSIGNED NOT NULL,
    source     VARCHAR(16) NOT NULL COMMENT 'ladder.trainer or week.number: each is granted once',
    jettons    INT UNSIGNED NOT NULL,
    title      SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    claimed_at INT UNSIGNED NOT NULL DEFAULT 0,
    PRIMARY KEY (charid, source),
    CONSTRAINT handheld_pit_rewards_owner FOREIGN KEY (charid) REFERENCES chars(charid) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS handheld_pit_services (
    charid  INT UNSIGNED NOT NULL,
    name    VARCHAR(16) NOT NULL COMMENT 'slot, or the time a training course may be bought again',
    value   INT UNSIGNED NOT NULL,
    PRIMARY KEY (charid, name),
    CONSTRAINT handheld_pit_services_owner FOREIGN KEY (charid) REFERENCES chars(charid) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
