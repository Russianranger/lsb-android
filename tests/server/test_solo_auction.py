"""Exercise actual MariaDB transactions, stock lookup and the game's payment trigger contract."""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import math
from pathlib import Path
import re
import unittest

from solo_mariadb_fixture import MariaDBFixture

source = Path(__file__).resolve().parents[2] / 'server/solo_world/auction.py'
spec = importlib.util.spec_from_file_location('handheld_auction', source)
auction = importlib.util.module_from_spec(spec)
spec.loader.exec_module(auction)

SCHEMA = """
CREATE TABLE auction_house (
    id INT UNSIGNED PRIMARY KEY AUTO_INCREMENT, itemid SMALLINT UNSIGNED NOT NULL,
    stack TINYINT UNSIGNED NOT NULL DEFAULT 0, seller INT UNSIGNED NOT NULL DEFAULT 0,
    seller_name VARCHAR(15), date INT UNSIGNED NOT NULL DEFAULT 0, price INT UNSIGNED NOT NULL,
    buyer INT UNSIGNED NOT NULL DEFAULT 0, buyer_name VARCHAR(15), sale INT UNSIGNED DEFAULT 0,
    sell_date INT UNSIGNED DEFAULT 0, INDEX (buyer_name, itemid, stack, price), INDEX (seller)
) ENGINE=InnoDB;
CREATE TABLE auction_house_items (itemid SMALLINT UNSIGNED PRIMARY KEY) ENGINE=InnoDB;
CREATE TABLE item_basic (itemid SMALLINT UNSIGNED PRIMARY KEY, stackSize INT UNSIGNED, aH INT, flags INT,
                         BaseSell INT UNSIGNED) ENGINE=Aria;
CREATE TABLE delivery_box (charid INT UNSIGNED, quantity INT UNSIGNED) ENGINE=InnoDB;
CREATE TRIGGER auction_house_list BEFORE INSERT ON auction_house FOR EACH ROW
    INSERT IGNORE INTO auction_house_items VALUES (NEW.itemid);
DELIMITER //
CREATE TRIGGER auction_house_buy BEFORE UPDATE ON auction_house FOR EACH ROW
BEGIN
    IF OLD.seller <> 0 AND NEW.sale <> 0 THEN
        INSERT INTO delivery_box VALUES (NEW.seller, NEW.sale);
    END IF;
END//
DELIMITER ;
"""


class AuctionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = MariaDBFixture()
        cls.db = fixture.__enter__()
        cls.addClassCleanup(fixture.__exit__, None, None, None)

    def setUp(self):
        self.query('DROP TABLE IF EXISTS auction_house, auction_house_items, item_basic, delivery_box, '
                   'lsb_solo_auction_state, lsb_solo_auction_offers, lsb_solo_auction_npc_prices, '
                   'lsb_solo_auction_revision;')
        self.query(SCHEMA)
        rows = [f'({itemid},{1 if itemid == 17389 else 12},35,0,15)' for itemid, ask in auction.SUPPLIES]
        self.query('INSERT INTO item_basic VALUES ' + ','.join(rows))
        self.query('UPDATE item_basic SET BaseSell=3, stackSize=99 WHERE itemid=17395')
        self.query('INSERT INTO item_basic VALUES (4509,12,12,0,3),(512,1,12,0,1000)')
        self.query('INSERT INTO item_basic VALUES (29001,1,12,0,12500),(29002,1,0,0,50),(29003,1,12,64,50);')

    def query(self, sql):
        return self.db.run(sql).strip()

    def due(self):
        self.query('UPDATE lsb_solo_auction_state SET last_tick = 0 WHERE id = 1;')
        return auction.tick(self.db.run)

    def browse(self, item, stack=0):
        # Prepare the exact parameterized INSERT from xi_search on real MariaDB.
        patch = (source.parent / 'patches/0002-auction-demand.patch').read_text()
        fragment = patch.split('const auto result = db::preparedStmt(', 1)[1].split('stack, stack, itemId', 1)[0]
        insert = ''.join(re.findall(r'"([^"\n]+)"', fragment))
        return self.query(f"""PREPARE supply FROM "{insert}";
            SET @item = {item}, @stack = {stack};
            EXECUTE supply USING @stack, @stack, @item, @stack, @stack;
            SELECT ROW_COUNT();""")

    def test_live_bids_restocks_and_disable_preserve_history_and_other_sellers(self):
        self.assertEqual(auction.disable(self.db.run), 0)
        self.assertEqual(self.query("SHOW TABLES LIKE 'lsb_solo_auction_state'"), '')
        self.query("""INSERT INTO auction_house (itemid,price,seller_name) VALUES (4101,60,'OtherSupplier');""")
        first = auction.tick(self.db.run)
        self.assertGreater(first['listed'], 0)
        self.assertLessEqual(first['listed'], 16)
        self.assertEqual(self.query("SELECT COUNT(*) FROM auction_house WHERE itemid=4101 AND stack=0"), '1')
        # Same selection/update predicate used by LSB when the player bids.
        bid = """UPDATE auction_house SET buyer=1001, buyer_name='Hero', sale=300, sell_date=UNIX_TIMESTAMP()
                 WHERE itemid=4096 AND buyer_name IS NULL AND stack=0 AND price<=300 ORDER BY price LIMIT 1;"""
        self.query(bid)
        for _ in range(math.ceil(len(auction.SUPPLIES) / auction.ITEMS_PER_TICK)):
            self.due()
        self.assertEqual(self.query("SELECT COUNT(*) FROM auction_house WHERE itemid=4096 AND sale=0 AND stack=0"), '1')
        self.assertEqual(self.query("SELECT COUNT(*) FROM auction_house WHERE itemid=17389 AND stack=1"), '0')
        self.assertEqual(self.query("SELECT COUNT(*) FROM auction_house WHERE itemid=6468 AND sale=0"), '2')
        self.assertGreater(auction.disable(self.db.run), 0)
        self.assertEqual(self.query("SELECT itemid, sale, seller_name FROM auction_house ORDER BY id"),
                         f"4101\t0\tOtherSupplier\n4096\t300\t{auction.TRADER}")
        self.assertEqual(auction.disable(self.db.run), 0)

    def test_normal_payout_full_stack_high_level_limits_and_no_replay(self):
        self.query("""INSERT INTO auction_house (itemid,stack,price,seller,seller_name,date) VALUES
            (4096,0,300,1001,'Main',1),(4096,1,3600,1001,'Main',1),(4096,0,350,1001,'Main',1),
            (4096,0,100,1001,'Main',UNIX_TIMESTAMP()),(29001,0,37500,1002,'Alt',1),
            (29002,0,1,1002,'Alt',1),(29003,0,1,1002,'Alt',1);""")
        self.assertEqual(auction.tick(self.db.run)['bought'], 3)
        self.assertEqual(self.query("SELECT charid, quantity FROM delivery_box ORDER BY charid, quantity"),
                         '1001\t300\n1001\t3600\n1002\t37500')
        self.assertEqual(auction.tick(self.db.run)['status'], 'idle')
        self.assertEqual(self.due()['bought'], 0)
        self.assertEqual(self.query("SELECT COUNT(*) FROM delivery_box"), '3')
        self.assertEqual(self.query("SELECT COUNT(*) FROM auction_house WHERE seller<>0 AND sale=0"), '4')

    def test_simultaneous_workers_bounded_and_eventual(self):
        # Exceed a scan window and ensure the first full sweep cannot skip earlier listings.
        rows = ["(4096,1001,100,1)" for _ in range(auction.SCAN_WINDOW + 1)]
        self.query("INSERT INTO auction_house (itemid,seller,price,date) VALUES " + ','.join(rows))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: auction.tick(self.db.run), range(2)))
        self.assertEqual(sorted(result['status'] for result in results), ['done', 'idle'])
        self.assertEqual(sum(result['bought'] for result in results), auction.BUYS_PER_TICK)
        for _ in range(9):
            self.assertLessEqual(self.due()['bought'], auction.BUYS_PER_TICK)
        self.assertEqual(self.query("SELECT COUNT(*) FROM delivery_box"), str(len(rows)))

    def test_failed_batch_rolls_back_sale_payment_stock_and_clock(self):
        self.query("INSERT INTO auction_house (itemid,seller,price,date) VALUES (4096,1001,100,1)")
        self.query("""CREATE TRIGGER reject_new_offer BEFORE INSERT ON auction_house FOR EACH ROW
                   SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture failure after buyer phase';""")
        with self.assertRaisesRegex(RuntimeError, 'fixture failure'):
            auction.tick(self.db.run)
        self.assertEqual(self.query('SELECT COUNT(*) FROM delivery_box'), '0')
        self.assertEqual(self.query('SELECT sale FROM auction_house'), '0')
        self.assertEqual(self.query('SELECT last_tick FROM lsb_solo_auction_state'), '0')
        self.query('DROP TRIGGER reject_new_offer')
        self.assertEqual(auction.tick(self.db.run)['bought'], 1)

    def test_no_sales_if_payout_trigger_is_missing(self):
        self.query('DROP TRIGGER auction_house_buy')
        with self.assertRaisesRegex(RuntimeError, 'Unsupported auction'):
            auction.tick(self.db.run)
        self.assertEqual(self.query('SELECT COUNT(*) FROM auction_house'), '0')

    def test_native_price_history_offer_uses_catalogue_and_preserves_competing_orders(self):
        auction.tick(self.db.run)
        # Oxossi Facon is level 99 in stock LSB. FOREIGN or non-tradeable IDs must never be created.
        self.query('UPDATE item_basic SET stackSize = 1 WHERE itemid = 18827')
        self.assertEqual(self.browse(18827, 1), '0')
        self.assertEqual(self.browse(18827), '1')
        self.assertEqual(self.browse(18827), '0')
        self.assertEqual(self.browse(29001), '0')
        self.query('UPDATE item_basic SET flags = 32768 WHERE itemid = 4612')
        self.assertEqual(self.browse(4612), '0')
        self.query('INSERT INTO auction_house (itemid,seller,price) VALUES (16535,1001,1800)')
        self.assertEqual(self.browse(16535), '0')
        self.assertEqual(self.query("SELECT price FROM auction_house WHERE itemid = 18827"), '22000')

    def test_shop_cap_applies_to_scheduled_and_demand_supply_and_to_non_catalogue_payouts(self):
        # Lugworms are managed. Distilled water uses the non-catalogue buyer fallback.
        self.query("""INSERT INTO auction_house (itemid,stack,price,seller,seller_name,date) VALUES
            (17395,0,9,1001,'Hero',1),(17395,0,10,1001,'Hero',1),
            (17395,1,891,1001,'Hero',1),(17395,1,892,1001,'Hero',1),
            (4509,0,9,1002,'Alt',1),(4509,0,10,1002,'Alt',1),
            (4509,1,108,1002,'Alt',1),(4509,1,109,1002,'Alt',1);""")
        self.assertEqual(auction.tick(self.db.run)['bought'], 4)
        self.assertEqual(self.query('SELECT quantity FROM delivery_box ORDER BY quantity'), '9\n9\n108\n891')
        self.assertEqual(self.query("SELECT price FROM auction_house WHERE itemid=17395 AND seller=0 ORDER BY stack"),
                         '9\n891')
        self.assertEqual(self.browse(4509), '0')
        # The native Price History path reads the same capped unit ask.
        self.assertEqual(self.browse(16535), '1')
        self.assertEqual(self.query('SELECT price FROM auction_house WHERE itemid=16535'), '201')
        self.assertEqual(self.due()['bought'], 0)

    def test_venture_materials_use_shop_caps_and_leave_player_asks_intact(self):
        # Pinned item_basic values. These materials are ordinary player listings
        # after collection from a venture or any other source.
        self.query("""INSERT INTO item_basic VALUES (833,12,35,0,5),(736,12,35,0,70);
            INSERT INTO auction_house(itemid,stack,price,seller,date) VALUES
            (833,0,15,1001,1),(833,0,16,1001,1),(833,1,180,1001,1),(833,1,181,1001,1),
            (736,0,210,1001,1),(736,0,211,1001,1),(736,0,315,1001,1),(736,0,316,1001,1);""")
        self.assertEqual(auction.tick(self.db.run)['bought'], 3)
        self.assertEqual(self.query('SELECT itemid,ceiling FROM lsb_solo_auction_npc_prices '
                                    'WHERE itemid IN (736,833) ORDER BY itemid'), '736\t315\n833\t15')
        self.assertEqual(self.query('SELECT quantity FROM delivery_box ORDER BY quantity'), '15\n180\n210')
        self.assertEqual(self.query('SELECT price FROM auction_house WHERE seller=1001 AND sale=0 ORDER BY id'),
                         '16\n181\n211\n315\n316')
        self.assertEqual(self.browse(833), '0')
        self.assertEqual(self.browse(736), '0')

    def test_withhold_stock_when_guild_buyback_exceeds_cap_and_raise_ordinary_buyback_floor(self):
        # A modified item price simulates a conflicting NPC/guild market. A 7-gil
        # base pays 10 at the guild's empty shelf, above this worm's 9-gil NPC ceiling.
        self.query("""UPDATE item_basic SET BaseSell=7 WHERE itemid=17395;
                      UPDATE item_basic SET BaseSell=30000, stackSize=1 WHERE itemid=18827;
                      INSERT INTO auction_house(itemid,seller,price,date) VALUES(17395,1001,10,1);""")
        self.assertEqual(auction.tick(self.db.run)['bought'], 0)
        self.assertEqual(self.query('SELECT COUNT(*) FROM auction_house WHERE itemid=17395 AND seller=0'), '0')
        self.assertEqual(self.query('SELECT COUNT(*) FROM lsb_solo_auction_offers WHERE itemid=17395'), '0')
        self.assertEqual(self.browse(17395, 1), '0')
        self.assertEqual(self.browse(18827), '1')
        # Ordinary NPC maximum buyback is floor(30000 * 1.025).
        self.assertEqual(self.query('SELECT price FROM auction_house WHERE itemid=18827'), '30751')

    def test_v1_upgrade_reprices_only_our_live_rows_even_on_cooldown_without_resetting_budgets(self):
        # Version 1 had no price index or revision table. An existing search binary
        # can immediately use the upgraded offers with its original prepared statement.
        self.query(auction._STATE.split('CREATE TABLE IF NOT EXISTS lsb_solo_auction_npc_prices')[0])
        self.query(f"""INSERT INTO lsb_solo_auction_offers VALUES(0,17395,25,1),(1,817,200,1),(2,29001,50000,1);
            UPDATE lsb_solo_auction_state SET last_tick=UNIX_TIMESTAMP(), next_supply=24,
                last_listing=88, demand_left=3;
            INSERT INTO auction_house(itemid,stack,seller,seller_name,price,buyer_name,sale) VALUES
                (17395,0,0,'{auction.TRADER}',25,NULL,0),(17395,1,0,'{auction.TRADER}',2475,NULL,0),
                (29001,0,0,'{auction.TRADER}',50000,NULL,0),(17395,0,0,'{auction.TRADER}',25,'Buyer',28),
                (17395,0,1001,'Hero',27,NULL,0),(17395,0,0,'OtherSupplier',26,NULL,0),
                (17395,0,1002,'Alt',26,'Buyer',30);""")
        before = self.query('SELECT * FROM lsb_solo_auction_state')
        # Force an interrupted migration after prices/listings were modified.
        self.query(auction._STATE)
        self.query("""CREATE TRIGGER interrupt_upgrade BEFORE INSERT ON lsb_solo_auction_revision FOR EACH ROW
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='interrupted migration';""")
        with self.assertRaisesRegex(RuntimeError, 'interrupted migration'):
            auction.tick(self.db.run)
        self.assertEqual(self.query("SELECT price FROM auction_house ORDER BY id"), '25\n2475\n50000\n25\n27\n26\n26')
        self.assertEqual(self.query('SELECT COUNT(*) FROM lsb_solo_auction_npc_prices'), '0')
        self.query('DROP TRIGGER interrupt_upgrade')
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: auction.tick(self.db.run), range(2)))
        self.assertEqual([result['status'] for result in results], ['idle', 'idle'])
        self.assertEqual(self.query('SELECT * FROM lsb_solo_auction_state'), before)
        self.assertEqual(self.query("SELECT id,price,sale FROM auction_house ORDER BY id"),
                         '1\t9\t0\n2\t891\t0\n4\t25\t28\n5\t27\t0\n6\t26\t0\n7\t26\t30')
        self.assertEqual(self.query('SELECT COUNT(*) FROM delivery_box'), '0')
        self.assertEqual(self.browse(16535), '1')
        self.assertEqual(self.query('SELECT price FROM auction_house WHERE itemid=16535'), '201')
        # A ready world has a single bounded SQL call; it never replays the catalogue import.
        calls = []
        def capture(sql):
            calls.append(sql)
            return self.db.run(sql)
        self.assertEqual(auction.tick(capture)['status'], 'idle')
        self.assertEqual(len(calls), 1)
        self.assertNotIn('INSERT INTO lsb_solo_auction_npc_prices', calls[0])
