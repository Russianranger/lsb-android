-- Registers scripted additional effects (item modifier 1181) for the weapons in
-- weapon_effects.lua and for Raifu, whose script already existed. Custodes and
-- Paralysis Arrow carried an effect type (431) without any chance. An item may
-- not have both, so that inert row is replaced. Safe to run again: the item
-- tables are server data and can be imported anew by every server update.
DELETE FROM item_mods WHERE modId IN (431,1181) AND itemId IN (
    16594,16674,16684,16783,16785,17058,17072,17293,17416,17429,17430,
    17551,17552,17561,17562,17563,17564,17574,17575,17576,17604,17634,
    17648,17694,17718,17737,17769,17774,17937,18026,18040,18047,18088,
    18096,18210,18211,18696,18740,18762,18859,18941,18942,18948,19114);
INSERT INTO item_mods (itemId,modId,value) SELECT itemid,1181,1 FROM item_basic WHERE itemid IN (
    16594,16674,16684,16783,16785,17058,17072,17293,17416,17429,17430,
    17551,17552,17561,17562,17563,17564,17574,17575,17576,17604,17634,
    17648,17694,17718,17737,17769,17774,17937,18026,18040,18047,18088,
    18096,18210,18211,18696,18740,18762,18859,18941,18942,18948,19114);
