# Repaired weapon effects (0.9.0)

44 weapons up to level 75 promise an added effect that the supported server never applied. They now have one. The map still decides when an effect may happen: the wielder must meet the weapon's level, an Enspell goes first, and weapon skills never trigger one. Personal mates get the same effects from the weapons they carry.

**Where the numbers come from.** None of them is captured from retail. "Reported" is what players wrote down. Everything else follows a working weapon of the same kind, named in the last column. The list follows Hurami89/xi-forever-offline-server commit `59616809` (GPL-3.0). Every item ID was checked against LandSandBoat `6d5a513`.

**What was missing on the server**

| State on `6d5a513` | Weapons |
|---|---|
| Registered for a script that did not exist | Inferno Sword, Earth Staff, Terras Staff, Shiranui, Galkan Dagger |
| An effect type without any chance | Paralysis Arrow, Custodes |
| A script, but not registered | Raifu (18210). Its own script is used unchanged. |
| Neither | the other 36 |

| Weapon | ID | Effect | Chance | Works on | Basis |
|---|---|---|---|---|---|
| Arcana Breaker | 17416 | defense down 12 for 60 s | 10% | Arcana only | modelled on Acid Baselard |
| Archalauss Pole | 17574 | drains 6–10 MP | 10% | any enemy | modelled on Pestle |
| Caduceus | 17058 | bind for 20 s | 10% | Arcana only | modelled on Kageboshi |
| Cocytus Pole | 17564 | ice spikes 10 for 60 s | 10% | any enemy | reported: lasts a little over a minute; modelled on Frost Armor (power); chance: a guess |
| Combat Casters Arrow | 18740 | paralysis 10 for 30 s | 95% | any enemy | modelled on Demon Arrow (chance) |
| Corsairs Scimitar | 17737 | paralysis 10 for 30 s | 10% | any enemy | modelled on Shiva's Claws |
| Custodes | 18762 | paralysis 10 for 30 s | 10%, 50% on Iceday | any enemy | reported: about 10 %, almost every other hit on Iceday; modelled on Shiva's Claws |
| Dominion Mace | 17429 | restores 16 HP | 10%, 50% on Lightsday | any enemy | reported: much more often on Lightsday; modelled on Mjollnir (MP), Custodes (its day) |
| Dragvandil | 17648 | paralysis 10 for 30 s | 10%, 50% on Iceday | any enemy | reported: much more often on Iceday; modelled on Shiva's Claws, Custodes (its day) |
| Dreizack | 18088 | attack down 10 for 60 s | 10% | any enemy | modelled on Amanomurakumo |
| Earth Staff | 17551 | 12–16 earth damage | 15% | any enemy | modelled on Ice Staff |
| Emeth Pick | 16674 | defense down 12 for 60 s | 10% | Doll only | reported: 12.5 % defense; modelled on Acid Knife |
| Enforcer | 18948 | drains 6–10 MP | 10% | any enemy | modelled on Pestle |
| Fey Wand | 17430 | drains 6–10 MP | 10% | any enemy | modelled on Pestle |
| Galkan Dagger | 19114 | 14–16 earth damage | 40% | any enemy | reported: 30-50 %, 14-16 damage |
| Gawains Axe | 18211 | paralysis 10 for 30 s | 10% | any enemy | modelled on Shiva's Claws |
| Grim Staff | 17576 | drains 10–50 HP | 15% | any enemy | reported: 10-15 %, up to 50 HP |
| Guespiere | 17694 | defense down 12 for 60 s | 10% | any enemy | reported: slightly over 10 % defense; modelled on Acid Baselard |
| Harvester | 16785 | weight 25 for 30 s | 10% | Plantoid only | modelled on monster skills (power), Shiva's Claws (chance) |
| Havoc Scythe | 18047 | drains 6–10 MP | 10% | any enemy | modelled on Pestle |
| Heavy Lance | 18096 | weight 25 for 30 s | 10% | any enemy | modelled on monster skills (power), Shiva's Claws (chance) |
| Inferno Sword | 16594 | 3–5 fire damage | 5% | any enemy | modelled on Hellfire Sword |
| Kabrakans Axe | 16684 | slow 10% for 30 s | 4%, 50% on Earthsday, 12% for 150 s after it has worked | any enemy | reported: 3-5 %, 10-15 % for 2-3 minutes after it has worked, about 50 % on Earthsday; modelled on Slow (10 %) |
| Kerykeion | 18859 | drains 1–30 HP | 30% | any enemy | reported: about 30 %, 1-30 HP |
| Kororito +1 | 17769 | poison 10 for 30 s | 10% | any enemy | modelled on Kororito |
| Leech Scimitar | 17718 | drains 6–10 MP | 10% | any enemy | modelled on Pestle |
| Leopard Axe | 17937 | poison 4 for 30 s | 10% | any enemy | reported: 4 HP a tick; modelled on Mandau (chance) |
| Liliths Rod | 17072 | drains 5–25 MP | 25% | any enemy | reported: 20-30 %, up to 25 MP |
| Magnet Knife | 18026 | weight 25 for 30 s | 10%, −2% per level the enemy is above you, at least 2% | any enemy | reported: 10 % on weaker enemies, about 2 % on Very Tough and up; modelled on monster skills (power) |
| Naigama | 18941 | drains 6–10 MP | 10% | any enemy | modelled on Pestle |
| Naigama +1 | 18942 | drains 6–10 MP | 10% | any enemy | modelled on Pestle |
| Paralysis Arrow | 18696 | paralysis 10 for 30 s | 95% | any enemy | reported: almost always; modelled on Kabura Arrow (chance) |
| Plantreaper | 16783 | bind for 20 s | 10% | Plantoid only | modelled on Kageboshi |
| Power Staff | 17563 | str boost 4–7 for 60 s | 10% | any enemy | reported: STR +4 to +7, no line in the chat log; modelled on chance and time: a guess |
| Revenging Staff | 17561 | drains 10–60 HP | 25% | any enemy | reported: 20-30 %, 10-60 HP |
| Revenging Staff +1 | 17562 | drains 10–60 HP | 25% | any enemy | reported: 20-30 %, 10-60 HP (Revenging Staff) |
| Shiranui | 17774 | 9–12 light damage | 30%, 18:00–06:00 only | any enemy | reported: only at night, about 30 %, 9-12 damage |
| Somnus Signa | 17575 | sleep for 25 s | 5% | any enemy | reported: very low chance; modelled on Hypno Staff (time) |
| Terras Staff | 17552 | 25–34 earth damage | 25% | any enemy | modelled on Aquilo's Staff |
| Venom Kukri +1 | 17604 | poison 12 for 30 s | 10% | any enemy | modelled on Venom Kukri |
| Wasp Fleuret | 17634 | poison 17 for 30 s | 10% | any enemy | modelled on Hornet Fleuret |
| Webcutter | 18040 | stun for 5 s | 5% | Vermin only | reported: about 1 % with low INT (one player); modelled on Stun Knife |
| Yagudo Freezer | 17293 | 9–12 ice damage | 25% | Yagudo only | reported: 25 of 100 throws, 253 damage in all |

**Crafting torques.** The brief asked for their source. On this server they are Rare/Ex and come from caskets, so nothing was changed.

**Tests.** `tests/server/` runs every effect on the native map engine: the source item, owner and mate, the level limit, the ecosystem or family limit, day and night, and that no item keeps both an old and a new effect row.
