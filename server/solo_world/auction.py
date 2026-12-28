"""A bounded, local supplier and buyer for the ordinary FFXI auction house.

run_sql is manager.sql bound to the active game database, with one MariaDB CLI
session per call. All game mutations and the due marker commit together.
"""
from pathlib import Path


INTERVAL_SECONDS = 300
ITEMS_PER_TICK = 8
BUYS_PER_TICK = 8
SCAN_WINDOW = 64
TRADER = 'LSB Provisioner'  # 15 characters; human character names cannot contain spaces

# ID and single-item asking price in gil. A stack uses the installed stack size.
# Standing stock is basic supplies; the buyer also handles other marketable items.
STANDING_SUPPLIES = (
    (4096, 300), (4099, 100), (4101, 100), (4098, 100),  # fire, earth, water, wind crystals
    (17395, 25), (17389, 500), (817, 200), (648, 700),  # lugworm, bamboo rod, grass thread, copper
    (4097, 200), (4100, 400), (4102, 500), (4103, 200),  # ice, lightning, light, dark crystals
    (649, 300), (650, 500), (651, 1600), (654, 6900),  # bronze, brass, iron, darksteel
    (705, 100), (708, 200), (719, 2900), (818, 500),  # arrowwood, maple, ebony, cotton
    (816, 600), (821, 4700), (850, 1000), (912, 290),  # silk, rainbow thread, leather, beeswax ingredient
    (4151, 650), (4154, 500), (4164, 800), (4165, 1000),  # echo drops, holy water, powder, oil
    (4370, 180), (4378, 100), (4381, 740), (4558, 1300),  # honey, milk, mithkabob, Yagudo drink
    (16998, 35), (17320, 20), (17330, 10), (6468, 2500),  # insect paste, arrows, sublime sushi
    (16535, 300), (16448, 200), (17088, 100), (17024, 100),  # bronze sword, dagger, ash staff, club
    (16385, 100), (16640, 350), (16768, 350), (16896, 900),  # cesti, bronze axe, zaghnal, kunai
    (16704, 700), (16966, 1400), (17160, 500), (17345, 100),  # great axe, tachi, longbow, flute
    (16834, 1600), (17217, 1900), (12576, 300), (12600, 250),  # brass spear, crossbow, harness, robe
    (12568, 400), (12560, 1800), (12582, 1500), (12602, 10500),  # leather, scale, bone, wool armor
    (16536, 5300), (16451, 5800), (16584, 21000), (16412, 12000),  # iron sword, mythril dagger/claymore/claws
    (12552, 10600), (12306, 6200), (12603, 17100), (13712, 7000),  # chainmail, kite shield, velvet, carapace
    (17557, 29000), (16591, 31500), (16789, 51000), (17628, 20000),  # light staff, zweihander, scythe, knife
    (12547, 44000), (12612, 26000), (18901, 34500), (19733, 15000),  # darksteel, silk, falcata, beursault bow
    (18621, 29000), (19284, 5500), (18827, 22000), (18630, 29000),  # warmage's pole, hiwa, oxossi facon, nathushne
    (11830, 32000), (11852, 53000), (10456, 35000), (10274, 53000),  # body armor at levels 77, 90, 96 and 99
    (4609, 100), (4610, 550), (4611, 2500), (4612, 10500),  # Cure I-IV
    (4651, 250), (4623, 400), (4620, 4400), (4665, 10000),  # Protect, Paralyna, Raise, Haste
    (4767, 100), (4757, 1450), (4752, 750), (4753, 6600),  # Stone, Blizzard, Fire I-II
)
# 0.9.0 additions. Every ID was checked against the pinned item and recipe tables:
# tradable, not Rare or Exclusive, and without a vendor unless a ceiling applies.
# Notorious monster spoils (such as behemoth hide), crystal clusters that would
# unpack into dearer crystals, and guild or Pit rewards are left out on purpose.
EXTRA_SUPPLIES = (
    (927, 3000), (902, 4500), (846, 200), (887, 9000),  # coeurl whisker, demon horn, insect wing, coral
    (930, 2500), (953, 300), (1618, 6000), (1623, 1500),  # beastman blood, treant bulb, uragnite shell, eft skin
    (2014, 1200), (2013, 2000), (2015, 1500), (891, 100),  # bird, lizard and beast blood, bat fang
    (876, 6500), (1465, 9000), (2166, 1800), (2361, 3500),  # manta skin, granite, marid hair, ameretat vine
    (866, 5000), (868, 150), (926, 200), (1163, 1500),  # wyvern and pugil scales, lizard tail, manticore hair
    (1520, 1500), (2146, 1500), (2506, 600), (2522, 500),  # goblin grease, merrow scale, ladybug and gnat wing
    (4357, 250), (4374, 150), (4373, 900), (4447, 800),  # crawler egg, sleepshroom, woozyshroom, scream fungus
    (2503, 300), (4400, 1200), (869, 100), (17397, 100),  # almonds, land crab meat, lizard molt, shell bug
    (659, 600), (1887, 3500), (2310, 300), (879, 600),  # tin ingot, glass sheet, plasma oil, karakul leather
    (1641, 4000), (1642, 4000), (1643, 4000), (1644, 4000),  # fire, ice, wind and earth anima
    (1645, 4000), (1646, 4000), (1647, 4000), (1648, 4000),  # lightning, water, light and dark anima
    (18150, 8), (18148, 12), (18149, 15), (18152, 21),  # blind, acid, sleep and venom bolts at quiver prices
    (18151, 21), (18153, 24), (17321, 13), (17341, 48),  # bloody and holy bolts, silver arrow, silver bullet
    (1161, 26), (1164, 26), (1179, 50), (1185, 50),  # uchitake, tsurara, shihei, kaginawa
    (4112, 300), (4116, 600), (4128, 1250), (4155, 3000),  # potion, hi-potion, ether, remedy
    (4733, 900), (4743, 8000), (4666, 400), (4667, 2500),  # Protectra, Reraise, Paralyze, Silence
    (4824, 2500), (4866, 600), (4871, 9000), (5070, 3000),  # Gravity, Bind, Escape, Magic Finale
)
# Level 77 to 99 equipment in the standing stock. The optional era filter removes
# only the provisioner's own offers for these.
LATER_ERA = frozenset((18901, 19733, 18621, 19284, 18827, 18630, 11830, 11852, 10456, 10274))
# Increment when the catalogue, pricing rules, or pinned shop data change.
CATALOG_VERSION = 3
LEGACY_CATALOG = 2
SUPPLIES = STANDING_SUPPLIES + EXTRA_SUPPLIES
CATALOGUES = {LEGACY_CATALOG: STANDING_SUPPLIES, CATALOG_VERSION: SUPPLIES}

_STATE = """
CREATE TABLE IF NOT EXISTS lsb_solo_auction_state (
    id TINYINT UNSIGNED PRIMARY KEY,
    last_tick BIGINT UNSIGNED NOT NULL DEFAULT 0,
    next_supply INT UNSIGNED NOT NULL DEFAULT 0,
    last_listing INT UNSIGNED NOT NULL DEFAULT 0,
    demand_left TINYINT UNSIGNED NOT NULL DEFAULT 0
) ENGINE=InnoDB;
INSERT IGNORE INTO lsb_solo_auction_state (id) VALUES (1);
CREATE TABLE IF NOT EXISTS lsb_solo_auction_offers (
    position INT UNSIGNED NOT NULL, itemid SMALLINT UNSIGNED PRIMARY KEY,
    ask INT UNSIGNED NOT NULL, revision INT UNSIGNED NOT NULL
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS lsb_solo_auction_npc_prices (
    itemid SMALLINT UNSIGNED PRIMARY KEY, ceiling INT UNSIGNED,
    fixed_buyback INT UNSIGNED NOT NULL, guild_curve BOOLEAN NOT NULL
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS lsb_solo_auction_revision (
    id TINYINT UNSIGNED PRIMARY KEY, revision INT UNSIGNED NOT NULL
) ENGINE=InnoDB;
"""


def revision(catalogue, era=0):
    """One number for the offers table: a different catalogue or era re-prices it."""
    return catalogue + 1000 * era


def _current(wanted):
    return f"EXISTS (SELECT 1 FROM lsb_solo_auction_revision WHERE id = 1 AND revision = {wanted})"


# A player who buys provisioner stock cannot profit by selling it to an ordinary
# vendor (max fame) or a guild at its best attainable buyback price.
_MIN_ASK = """(1 + GREATEST(COALESCE(p.fixed_buyback, 0),
                   b.BaseSell * IF(p.guild_curve, 600, 410) DIV 400))"""


# Products of one synthesis that have their own item. Equal IDs are larger yields.
_HQ_PAIRS = """
        CREATE TEMPORARY TABLE hq_pairs (nq SMALLINT UNSIGNED, hq SMALLINT UNSIGNED, PRIMARY KEY (nq, hq)) ENGINE=MEMORY;
        INSERT IGNORE INTO hq_pairs SELECT r.Result, r.ResultHQ1 FROM synth_recipes r
            JOIN lsb_solo_auction_offers o ON o.itemid = r.Result WHERE r.Desynth = 0 AND r.Result <> r.ResultHQ1;
        INSERT IGNORE INTO hq_pairs SELECT r.ResultHQ1, r.ResultHQ2 FROM synth_recipes r
            JOIN lsb_solo_auction_offers o ON o.itemid = r.ResultHQ1 WHERE r.Desynth = 0 AND r.ResultHQ1 <> r.ResultHQ2;
        INSERT IGNORE INTO hq_pairs SELECT r.ResultHQ2, r.ResultHQ3 FROM synth_recipes r
            JOIN lsb_solo_auction_offers o ON o.itemid = r.ResultHQ2 WHERE r.Desynth = 0 AND r.ResultHQ2 <> r.ResultHQ3;
        INSERT IGNORE INTO hq_pairs SELECT r.Result, r.ResultHQ2 FROM synth_recipes r
            JOIN lsb_solo_auction_offers o ON o.itemid = r.Result WHERE r.Desynth = 0 AND r.Result <> r.ResultHQ2;
        INSERT IGNORE INTO hq_pairs SELECT r.Result, r.ResultHQ3 FROM synth_recipes r
            JOIN lsb_solo_auction_offers o ON o.itemid = r.Result WHERE r.Desynth = 0 AND r.Result <> r.ResultHQ3;
        CREATE TEMPORARY TABLE hq_floor (itemid SMALLINT UNSIGNED PRIMARY KEY, ask INT UNSIGNED NOT NULL) ENGINE=MEMORY;
"""
_HQ_PASS = """
        DELETE FROM hq_floor;
        INSERT INTO hq_floor SELECT p.hq, MAX(o.ask) FROM hq_pairs p
            JOIN lsb_solo_auction_offers o ON o.itemid = p.nq GROUP BY p.hq;
        UPDATE lsb_solo_auction_offers o JOIN hq_floor f ON f.itemid = o.itemid
            LEFT JOIN lsb_solo_auction_npc_prices p ON p.itemid = o.itemid
            SET o.ask = LEAST(COALESCE(p.ceiling, 4294967295), GREATEST(o.ask, f.ask));
        -- A vendor sells this HQ for less than our NQ. Raising it would overcharge
        -- and keeping it would undercut the NQ, so the provisioner omits it.
        DELETE o FROM lsb_solo_auction_offers o JOIN hq_floor f ON f.itemid = o.itemid WHERE o.ask < f.ask;
"""


def prepare(run_sql, catalogue=CATALOG_VERSION, era=0):
    """Install capped unit prices before search starts, including on copy/import."""
    wanted = revision(catalogue, era)
    if run_sql(f"{_STATE} SELECT {_current(wanted)};").strip() == '1':
        return
    supplies = CATALOGUES[catalogue]
    # Positions stay fixed so the rotation keeps its place when the era changes.
    values = ','.join(f'({i},{item},{price},{wanted})' for i, (item, price) in enumerate(supplies)
                      if not era or item not in LATER_ERA)
    prices = Path(__file__).with_name('npc_prices.sql').read_text()
    recipes = catalogue >= 3 and run_sql(
        "SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() "
        "AND TABLE_NAME = 'synth_recipes';").strip() == '1'
    quality = _HQ_PAIRS + _HQ_PASS * 3 if recipes else ''
    run_sql(f"""
SET SESSION innodb_lock_wait_timeout = 3;
SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
START TRANSACTION;
DELIMITER //
BEGIN NOT ATOMIC
    DECLARE locked_id INT;
    SELECT id INTO locked_id FROM lsb_solo_auction_state WHERE id = 1 FOR UPDATE;
    IF NOT {_current(wanted)} THEN
        DELETE FROM lsb_solo_auction_npc_prices;
        {prices}
        -- Remember the old supply IDs so removed/ineligible stock can be withdrawn
        -- without scanning unrelated listings or sales history in imported worlds.
        CREATE TEMPORARY TABLE managed_items (itemid SMALLINT UNSIGNED PRIMARY KEY) ENGINE=MEMORY;
        INSERT INTO managed_items SELECT itemid FROM lsb_solo_auction_offers;
        DELETE FROM lsb_solo_auction_offers;
        INSERT INTO lsb_solo_auction_offers (position,itemid,ask,revision) VALUES {values};
        INSERT IGNORE INTO managed_items SELECT itemid FROM lsb_solo_auction_offers;
        UPDATE lsb_solo_auction_offers o JOIN item_basic b ON b.itemid = o.itemid
            LEFT JOIN lsb_solo_auction_npc_prices p ON p.itemid = o.itemid
            SET o.ask = LEAST(COALESCE(p.ceiling, 4294967295), GREATEST(o.ask, {_MIN_ASK}));
        DELETE o FROM lsb_solo_auction_offers o LEFT JOIN item_basic b ON b.itemid = o.itemid
            LEFT JOIN lsb_solo_auction_npc_prices p ON p.itemid = o.itemid
            WHERE b.itemid IS NULL OR b.aH = 0 OR (b.flags & 49216) <> 0 OR o.ask < {_MIN_ASK};
        {quality}
        -- xi_search and scheduled stock both read this same, locked catalogue.
        UPDATE managed_items m STRAIGHT_JOIN auction_house a ON a.itemid = m.itemid
            JOIN lsb_solo_auction_offers o ON o.itemid = m.itemid
            JOIN item_basic b ON b.itemid = m.itemid
            SET a.price = o.ask * IF(a.stack = 1, b.stackSize, 1)
            WHERE a.buyer_name IS NULL AND a.sale = 0 AND a.seller = 0 AND a.seller_name = '{TRADER}';
        DELETE a FROM managed_items m STRAIGHT_JOIN auction_house a ON a.itemid = m.itemid
            LEFT JOIN lsb_solo_auction_offers o ON o.itemid = m.itemid
            WHERE a.buyer_name IS NULL AND a.sale = 0 AND a.seller = 0 AND a.seller_name = '{TRADER}'
                AND o.itemid IS NULL;
        INSERT INTO lsb_solo_auction_revision (id,revision) VALUES (1,{wanted})
            ON DUPLICATE KEY UPDATE revision = VALUES(revision);
    END IF;
END//
DELIMITER ;
COMMIT;
""")


def tick(run_sql, catalogue=CATALOG_VERSION, era=0):
    """Supply at most 16 listings and buy at most 8 eligible auctions, once per interval."""
    output = _tick(run_sql, catalogue, era)
    if output.startswith('upgrade'):
        prepare(run_sql, catalogue, era)
        output = _tick(run_sql, catalogue, era)
    status, listed, bought = output.strip().split('\t')
    return {'status': status, 'listed': int(listed), 'bought': int(bought)}


def _tick(run_sql, catalogue, era):
    size = len(CATALOGUES[catalogue])
    # Temporary tables last only for this CLI invocation. The rotating primary-key
    # scan handles old listings fairly, even when another supplier imports a large history.
    return run_sql(f"""
SET SESSION innodb_lock_wait_timeout = 3;
{_STATE}
SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
START TRANSACTION;
DELIMITER //
BEGIN NOT ATOMIC
    DECLARE previous_tick BIGINT UNSIGNED;
    DECLARE first_supply, previous_listing, new_listing INT UNSIGNED;
    DECLARE epoch BIGINT UNSIGNED DEFAULT UNIX_TIMESTAMP();
    DECLARE added, bought INT DEFAULT 0;
    SELECT last_tick, next_supply, last_listing INTO previous_tick, first_supply, previous_listing
        FROM lsb_solo_auction_state WHERE id = 1 FOR UPDATE;
    IF NOT {_current(revision(catalogue, era))} THEN
        SELECT 'upgrade', 0, 0;
    ELSEIF previous_tick <= epoch AND epoch < previous_tick + {INTERVAL_SECONDS} THEN
        SELECT 'idle', 0, 0;
    ELSE
        -- LSB creates a delivery-box payment via its auction_house_buy trigger.
        -- Refuse an incompatible deployment before making sales or marking the tick complete.
        IF (SELECT COUNT(*) FROM information_schema.TRIGGERS
            WHERE TRIGGER_SCHEMA = DATABASE() AND EVENT_OBJECT_TABLE = 'auction_house'
            AND ((TRIGGER_NAME = 'auction_house_buy' AND EVENT_MANIPULATION = 'UPDATE')
                 OR (TRIGGER_NAME = 'auction_house_list' AND EVENT_MANIPULATION = 'INSERT'))) <> 2
            OR (SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()
                AND TABLE_NAME IN ('auction_house','auction_house_items','delivery_box') AND ENGINE = 'InnoDB') <> 3 THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unsupported auction or delivery tables/triggers';
        END IF;
        CREATE TEMPORARY TABLE candidates (id INT UNSIGNED PRIMARY KEY) ENGINE=MEMORY;
        INSERT INTO candidates SELECT id FROM auction_house WHERE id > previous_listing
            ORDER BY id LIMIT {SCAN_WINDOW};
        SELECT IF(COUNT(*) = {SCAN_WINDOW}, MAX(id), 0) INTO new_listing FROM candidates;
        INSERT IGNORE INTO candidates SELECT id FROM auction_house ORDER BY id DESC LIMIT {SCAN_WINDOW // 2};
        CREATE TEMPORARY TABLE purchases (id INT UNSIGNED PRIMARY KEY) ENGINE=MEMORY;
        INSERT INTO purchases
            SELECT a.id FROM candidates c
            STRAIGHT_JOIN auction_house a ON a.id = c.id
            JOIN item_basic b ON b.itemid = a.itemid
            LEFT JOIN lsb_solo_auction_offers o ON o.itemid = b.itemid
            LEFT JOIN lsb_solo_auction_npc_prices p ON p.itemid = b.itemid
            WHERE a.seller <> 0 AND a.sale = 0 AND a.buyer_name IS NULL AND a.price > 0
                AND a.date + {INTERVAL_SECONDS} <= epoch
                AND b.aH > 0 AND (b.flags & 16448) = 0
                AND a.price <= LEAST(COALESCE(p.ceiling, 4294967295),
                    COALESCE(o.ask, GREATEST(50, 3 * b.BaseSell)))
                    * IF(a.stack = 1, b.stackSize, 1)
            ORDER BY a.id LIMIT {BUYS_PER_TICK};
        -- If the bounded purchase batch filled before finishing the older window,
        -- continue after its last considered sale on the next pass.
        IF new_listing > 0 AND (SELECT COUNT(*) FROM purchases) = {BUYS_PER_TICK} THEN
            SET new_listing = LEAST(new_listing, (SELECT MAX(id) FROM purchases));
        END IF;
        -- A real bidder or the player's withdrawal can win the race. Recheck the row
        -- on update; LSB's existing trigger delivers the payment exactly once.
        UPDATE purchases p STRAIGHT_JOIN auction_house a ON a.id = p.id
            SET a.buyer_name = '{TRADER}', a.sale = a.price, a.sell_date = epoch
            WHERE a.sale = 0 AND a.buyer_name IS NULL AND a.seller <> 0;
        SET bought = ROW_COUNT();

        -- Seller zero has no delivery box. A standing supply has no expiration date;
        -- the search server compares this UINT32 field to its expiration cutoff.
        INSERT INTO auction_house (itemid, stack, seller, seller_name, date, price)
            SELECT b.itemid, s.is_stack, 0, '{TRADER}', 4294967295,
                GREATEST(b.BaseSell + 1, o.ask) * IF(s.is_stack = 1, b.stackSize, 1)
            FROM lsb_solo_auction_offers o JOIN item_basic b ON b.itemid = o.itemid
            CROSS JOIN (SELECT 0 AS is_stack UNION ALL SELECT 1) s
            WHERE MOD(o.position + {size} - first_supply, {size}) < {ITEMS_PER_TICK}
                AND b.aH > 0 AND (b.flags & 49216) = 0 AND (s.is_stack = 0 OR b.stackSize > 1)
                AND NOT EXISTS (SELECT 1 FROM auction_house a
                    WHERE a.buyer_name IS NULL AND a.itemid = b.itemid AND a.stack = s.is_stack AND a.sale = 0
                    AND ((a.seller = 0 AND a.seller_name = '{TRADER}') OR
                        a.price <= GREATEST(b.BaseSell + 1, o.ask) * IF(s.is_stack = 1, b.stackSize, 1)));
        SET added = ROW_COUNT();
        UPDATE lsb_solo_auction_state SET last_tick = epoch, demand_left = {ITEMS_PER_TICK},
            next_supply = MOD(first_supply + {ITEMS_PER_TICK}, {size}), last_listing = new_listing WHERE id = 1;
        SELECT 'done', added, bought;
    END IF;
END//
DELIMITER ;
COMMIT;
""")


def disable(run_sql):
    """Withdraw only this supplier's live offers. Actual purchases stay in market history."""
    installed = run_sql("""SELECT COUNT(*) FROM information_schema.TABLES WHERE
        TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'lsb_solo_auction_state';""")
    if installed.strip() != '1':
        return 0
    data = run_sql(f"""
SET SESSION innodb_lock_wait_timeout = 3;
START TRANSACTION;
SELECT id INTO @state_row FROM lsb_solo_auction_state WHERE id = 1 FOR UPDATE;
DELETE FROM auction_house WHERE seller = 0 AND seller_name = '{TRADER}' AND sale = 0 AND buyer_name IS NULL;
SET @withdrawn = ROW_COUNT();
UPDATE lsb_solo_auction_state SET last_tick = 0, next_supply = 0, demand_left = 0 WHERE id = 1;
COMMIT;
SELECT @withdrawn;
""")
    return int(data.strip())
