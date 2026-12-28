"""HQ ordering, era filtering, reward exclusion and catalogue upgrades on real MariaDB."""
import unittest

import test_solo_auction as base
from test_solo_auction import auction


class AuctionQualityTests(base.AuctionTests):
    """Reuses the fixture. The inherited cases run once in their own module."""

    def setUp(self):
        super().setUp()
        self.query("""DROP TABLE IF EXISTS synth_recipes; CREATE TABLE synth_recipes (
            ID INT UNSIGNED AUTO_INCREMENT PRIMARY KEY, Desynth TINYINT UNSIGNED NOT NULL DEFAULT 0,
            Result SMALLINT UNSIGNED, ResultHQ1 SMALLINT UNSIGNED, ResultHQ2 SMALLINT UNSIGNED,
            ResultHQ3 SMALLINT UNSIGNED) ENGINE=InnoDB;""")

    def recipe(self, *results, desynth=0):
        self.query(f"INSERT INTO synth_recipes (Desynth,Result,ResultHQ1,ResultHQ2,ResultHQ3) "
                   f"VALUES ({desynth},{','.join(map(str, results))});")

    def ask(self, item):
        value = self.query(f'SELECT ask FROM lsb_solo_auction_offers WHERE itemid={item};')
        return int(value) if value else None

    def test_renamed_hq_is_raised_to_its_nq_through_the_whole_chain(self):
        # 927 asks 3000, 930 asks 2500, 2013 asks 2000. Names never enter into it.
        self.recipe(927, 930, 2013, 2013)
        auction.prepare(self.query)
        self.assertEqual([self.ask(i) for i in (927, 930, 2013)], [3000, 3000, 3000])

    def test_hq_that_a_vendor_undercuts_is_omitted_and_its_stock_withdrawn(self):
        auction.prepare(self.query, auction.LEGACY_CATALOG)
        # Bronze sword: cheapest vendor price 201. Iron sword asks more.
        self.recipe(16536, 16535, 16535, 16535)
        self.query("""INSERT INTO auction_house (itemid,stack,seller,seller_name,price,sale) VALUES
            (16535,0,0,'LSB Provisioner',201,0), (16535,0,17,'Player',199,0);""")
        auction.prepare(self.query)
        self.assertIsNone(self.ask(16535))
        self.assertIsNotNone(self.ask(16536))
        self.assertEqual(self.query("SELECT seller,price FROM auction_house WHERE itemid=16535;"), '17\t199')

    def test_larger_yield_desynthesis_and_unstocked_results_change_nothing(self):
        auction.prepare(self.query, auction.LEGACY_CATALOG)
        before = self.query('SELECT itemid,ask FROM lsb_solo_auction_offers ORDER BY itemid;')
        self.recipe(649, 649, 649, 649)
        self.recipe(16536, 16535, 16535, 16535, desynth=1)
        self.recipe(16536, 29001, 29001, 29001)
        auction.prepare(self.query)
        after = dict(row.split('\t') for row in self.query(
            'SELECT itemid,ask FROM lsb_solo_auction_offers;').splitlines())
        for row in before.splitlines():
            item, ask = row.split('\t')
            self.assertEqual(after[item], ask, item)

    def test_era_filter_only_withdraws_provisioner_stock_and_can_be_undone(self):
        auction.prepare(self.query)
        later = ','.join(map(str, sorted(auction.LATER_ERA)))
        everything = int(self.query('SELECT COUNT(*) FROM lsb_solo_auction_offers;'))
        present = int(self.query(f'SELECT COUNT(*) FROM lsb_solo_auction_offers WHERE itemid IN ({later});'))
        self.assertEqual(present, len(auction.LATER_ERA))
        self.query(f"""INSERT INTO auction_house (itemid,stack,seller,seller_name,price,sale)
            SELECT itemid,0,0,'LSB Provisioner',ask,0 FROM lsb_solo_auction_offers WHERE itemid IN ({later});
            INSERT INTO auction_house (itemid,stack,seller,seller_name,price,sale) VALUES (11830,0,17,'Player',900,0);""")
        auction.tick(self.query, era=75)
        self.assertEqual(int(self.query('SELECT COUNT(*) FROM lsb_solo_auction_offers;')), everything - present)
        self.assertEqual(self.query(f"SELECT seller,price FROM auction_house WHERE itemid IN ({later}) AND sale=0;"), '17\t900')
        auction.prepare(self.query, era=0)
        self.assertEqual(int(self.query('SELECT COUNT(*) FROM lsb_solo_auction_offers;')), everything)

    def test_guild_point_rewards_are_never_bought_or_stocked(self):
        auction.prepare(self.query)
        self.query("""INSERT INTO item_basic VALUES (4238,12,35,0,600);
            INSERT INTO auction_house (itemid,stack,seller,seller_name,price,sale) VALUES (4238,0,17,'Player',1,0);""")
        auction.tick(self.query)
        self.assertEqual(self.query('SELECT sale FROM auction_house WHERE itemid=4238;'), '0')

    def test_unpacking_a_vendor_quiver_cannot_be_resold_for_more(self):
        self.query('UPDATE item_basic SET BaseSell=5 WHERE itemid=18150;')
        auction.prepare(self.query)
        self.query("""INSERT INTO auction_house (itemid,stack,seller,seller_name,price,sale) VALUES
            (18150,0,17,'Player',9,0), (18150,0,17,'Player',8,0);""")
        auction.tick(self.query)
        self.assertEqual(self.query('SELECT price,sale FROM auction_house WHERE itemid=18150 AND seller=17 ORDER BY price;'),
                         '8\t8\n9\t0')
        self.assertEqual(self.ask(18150), 8)

    def test_worlds_from_earlier_releases_keep_their_catalogue(self):
        auction.prepare(self.query, auction.LEGACY_CATALOG)
        stock = self.query('SELECT position,itemid,ask,revision FROM lsb_solo_auction_offers ORDER BY position;')
        auction.tick(self.query, auction.LEGACY_CATALOG)
        self.assertEqual(stock, self.query('SELECT position,itemid,ask,revision FROM lsb_solo_auction_offers ORDER BY position;'))
        self.assertIsNone(self.ask(927))
        self.assertEqual(self.query('SELECT revision FROM lsb_solo_auction_revision;'), '2')

    def test_upgrade_preserves_player_rows_history_and_pending_deliveries(self):
        auction.prepare(self.query, auction.LEGACY_CATALOG)
        auction.tick(self.query, auction.LEGACY_CATALOG)
        self.query("""INSERT INTO auction_house (itemid,stack,seller,seller_name,price,sale,buyer_name,sell_date) VALUES
            (4096,0,17,'Player',999999,0,NULL,0), (4096,0,0,'LSB Provisioner',300,300,'Player',77);
            INSERT INTO delivery_box VALUES (17, 4321);""")
        ledger = "SELECT id,itemid,price,sale,sell_date FROM auction_house WHERE seller<>0 OR sale<>0 ORDER BY id;"
        before, clock = self.query(ledger), self.query('SELECT last_tick,demand_left FROM lsb_solo_auction_state;')
        for _ in range(2):
            auction.prepare(self.query)
        self.assertEqual(before, self.query(ledger))
        self.assertEqual(self.query('SELECT * FROM delivery_box;'), '17\t4321')
        self.assertEqual(clock, self.query('SELECT last_tick,demand_left FROM lsb_solo_auction_state;'))
        self.assertEqual(auction.tick(self.query)['status'], 'idle')


# Keep only the new cases in this module.
for name in [name for name in dir(base.AuctionTests) if name.startswith('test_')]:
    setattr(AuctionQualityTests, name, None)

if __name__ == '__main__':
    unittest.main()
