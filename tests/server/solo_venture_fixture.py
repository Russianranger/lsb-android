"""Mature assignments represent a database reopened after the phone was off."""
def seed(db):
    db.run("""INSERT INTO chars(charid,accid,charname,pos_zone) VALUES (1002,1002,'OtherTester',100),(1003,1003,'FullBox',100);
        -- 1001 finished every limit break. 1004 still has the first one ahead and 1005 has no job record yet.
        INSERT INTO chars(charid,accid,charname,pos_zone) VALUES (1004,1004,'Unbroken',100),(1005,1005,'Unsaved',100);
        INSERT INTO char_jobs(charid,genkai) VALUES (1001,75),(1004,50)
          ON DUPLICATE KEY UPDATE genkai=VALUES(genkai);
        DELETE FROM char_jobs WHERE charid=1005;
        INSERT INTO handheld_squad_mates (charid,slot,name,main_job) VALUES (1004,1,'Ready',3),(1005,1,'Fresh',3);
        INSERT INTO handheld_squad_jobs SELECT 1004,1,3,SUM(exp)-100 FROM exp_base WHERE level BETWEEN 2 AND 50;
        INSERT INTO handheld_squad_jobs SELECT 1005,1,3,SUM(exp)-100 FROM exp_base WHERE level BETWEEN 2 AND 50;
        INSERT INTO handheld_squad_ventures VALUES
          (1004,1,3,'caravan',1,1800,600,736,1),(1005,1,3,'caravan',1,60000,600,736,1);
        INSERT INTO handheld_squad_mates (charid,slot,name,main_job) VALUES
          (1001,3,'Mature',1),(1001,4,'Waiting',1),(1002,3,'Retry',1),(1003,3,'Mailbox',1);
        INSERT INTO handheld_squad_jobs VALUES (1001,4,1,0),(1002,3,1,0),(1003,3,1,0);
        INSERT INTO handheld_squad_jobs SELECT 1001,3,1,SUM(exp)-100 FROM exp_base WHERE level BETWEEN 2 AND 75;
        INSERT INTO handheld_squad_ventures VALUES
          (1001,3,1,'caravan',1,1800,600,736,1),(1001,4,1,'caravan',1,1800,600,736,1),
          (1002,3,1,'caravan',1,1800,600,736,1),(1003,3,1,'caravan',1,1800,600,736,1);""")
    db.run("""DELIMITER //
CREATE TRIGGER venture_delivery_failure BEFORE INSERT ON delivery_box FOR EACH ROW
BEGIN
    IF NEW.charid=1002 AND NEW.itemid=736 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='simulated delivery failure';
    END IF;
END//
DELIMITER ;""")
    # Fill the default 128 incoming slots with ordinary mail on the third owner.
    db.run("INSERT INTO delivery_box (charid,box,itemid,quantity,sender) VALUES " +
           ",".join(["(1003,1,833,1,'Post')"] * 128))
    # A successful claim fills the last two venture spaces, then the second claim waits.
    db.run("INSERT INTO delivery_box (charid,box,itemid,quantity,sender) VALUES " +
           ",".join(["(1001,1,833,1,'Squad Office')"] * 30))


def verify(db):
    assert db.run("SELECT total_xp FROM handheld_squad_jobs WHERE charid=1002 AND slot=3;").strip() == '0'
    assert db.run("SELECT COUNT(*) FROM delivery_box WHERE charid=1002;").strip() == '0'
    assert db.run("SELECT COUNT(*) FROM handheld_squad_ventures WHERE charid=1002 AND slot=3;").strip() == '1'
    assert db.run("SELECT itemid,quantity FROM delivery_box WHERE charid=1001 AND itemid<>833 ORDER BY itemid;").splitlines() == ['736\t1', '65535\t600']
    assert db.run("SELECT COUNT(*) FROM handheld_squad_ventures WHERE charid=1001 AND slot=4;").strip() == '1'
