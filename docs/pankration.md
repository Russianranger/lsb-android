# Pankration in the solo world

Everything happens in The Colosseum, behind **Gate: The Pit** in Aht Urhgan Whitegate. You fight local trainers. No other player, bot service or network is involved, and nothing runs while nobody is there. **Settings → Solo rules → Pankration** closes the Pit. Monsters, jettons and standings are kept while it is closed.

## From a monster to your first match

1. **Jettons and a camera.** Trade imperial coins to Zandjarl (bronze 2, silver 10, mythril 30, gold 200 jettons). Choose **Plates and helms** for a Soultrapper (2) and Blank Soul Plates (2 for 12).
2. **Capture.** Equip both and use the Soultrapper on a monster. Keep one free inventory slot, and take off Sneak, Invisible and Deodorize first. A capture can fail and use up its plate. The plate also carries one random feral skill.
3. **Forge.** Trade the soul plate and one ice crystal to a manager (Abhrem, Idjham, Biwhal or Whashai). The captured monster's level divided by ten is where its image starts. Beastmen, demons, avatars, wyrms and the other kinds that retail barred are refused, and you keep the plate and the crystal.
4. **Seal.** Trade the soul reflector to a screener (Kadjayhal, Ghalizham, Wharoub or Zhashdi). You may hold one official reflector. The screener can take the seal off again, so other monsters can wait in plain reflectors.
5. **Sign up.** Carry the official reflector and talk to a registrar.

| Cage | Registrar | Official | Ladder | Monster levels |
|---|---|---|---|---|
| Annihilation (north-west) | Kaheema | Kanawawa | Novice, 10 trainers | 1 to 15 |
| Bloodlust (south-west) | Rayeewa | Kumumu | Veteran, 15 trainers | 15 to 30 |
| Carnage (north-east) | Tadeewa | Nalpupu | Master, 20 trainers | 30 to 45 |
| Diablo (south-east) | Salyadh | Niwawa | Champion, 10 trainers | 45 to 50 |

A stronger monster may still enter an easier ladder. It fights at that ladder's highest level.

## The match

You stand on the platform. After ten seconds the monsters fight for up to three minutes. If neither falls, the one with more health left wins.

- Talk to a **speaking tube**, or type `!pit`, for orders. `!pit order 1` to `!pit order 9` gives one at once and fits into a macro. `!pit orders` lists them.
- Orders make a monster wilder or tamer, bolder or safer. Wild monsters spend TP at once. Tame ones save it and answer the other monster's moves. Bold ones hit harder and take more.
- It obeys more often with discipline, which grows with every match in which you give an order.
- **Give up** ends a match without pay. So does leaving the area. A lost connection or a crash counts as nothing: no win, no loss, and you can sign up again.

Afterwards you stand in front of the registrar. Talk to them to collect. The monster gains experience and you get as many jettons: 100 for an even win, up to 200 against a much stronger monster, half for a draw, and a little for a loss. A result waits until you collect it, also after a restart.

## Ladders and the weekly competition

- Each trainer you pass pays a purse once (20, 40, 60 or 150 jettons). The last one of a ladder adds 500, 1,500, 3,000 or 10,000 and a title: Animal Trainer, Master Tamer, Master Brawler, Champion of Aht Urhgan.
- The first ten matches of a week count in the weekly competition against nine local rivals. A win is worth 10 points, up to 5 more against a stronger monster, a draw 4 and a loss 1. First place pays 1,000 jettons.
- A week ends on **Monday at 00:00 UTC**. This is the clock of XI: Forever Offline. Conquest keeps its own Japanese clock. A finished week is settled on your next visit. Weeks without a match pay nothing.

## Feral skills

Trade a soul plate together with the official reflector to a screener. The lesson costs 1 jetton. Five slots, plus the innate skill and one extra slot from Zandjarl, share feral points that grow with the level. Skills for jobs, scrolls and dice do nothing in a cage, so screeners refuse them instead of taking the plate.

## Zandjarl's prizes

| Prize | Jettons | Wins needed | Effect |
|---|---|---|---|
| Chariot Band | 1,000 (recharge 500) | 3 | +75% experience, up to 10,000 per charge, 7 charges |
| Pelican Ring | 1,500 (recharge 500) | 5 | an extra chance of fishing skill with each catch, 20 minutes per charge, 180 charges |
| Skill course | 300 | 5 | combat and magic skills rise twice as fast for an hour, once every 20 hours |
| Empress Band | 1,500 (recharge 750) | 10 | +50% experience, up to 15,000 per charge, 7 charges |
| Shaper's Shawl | 3,000 | 15 | +25% chance of crafting skill while worn |
| Emperor Band | 2,000 (recharge 1,000) | 25 | +50% experience, up to 30,000 per charge, 3 charges |

Nothing from the Pit can be sold to a vendor or at the auction house, so jettons never turn into gil. Experience bands share one effect, so a second one cannot be used while the first still works. Zandjarl also resets a monster's temper (500) or discipline (500) and sells the extra skill slot (5,000).

## Where this differs from retail and from XI: Forever Offline

- **Prize rings.** XI: Forever Offline adds rings with item numbers 23876 to 23890 and, for crafting and fishing, modifiers 1223 to 1231. Both need changed client files. This release uses existing items, and the skill course in place of the combat and magic rings. No item row was added or overwritten.
- **Menus.** Retail's own Pankration scenes are not known for this server. The officials speak in chat and use the ordinary question window.
- **Numbers.** Retail never published most of them. Match pay, order effects, feral point limits and skill effects follow XI: Forever Offline. The trainers, ladders, purses, weekly rules and prices are this project's.
- **Longer, livelier fights.** Young monsters have more health and every monster gains some TP over time. Without both, a match ended before its first special move.
- **Monsters on the real cage floor.** They stand at height 1.8, the cage floor of this server's map, and their reach is the listed one (the source values are tenths of a yalm).
- **Isolation.** Neither you nor your squad can hit, heal or distract the two monsters, and they cannot turn on you.

## Sources

Rules, orders, feral skill effects and the pay table are ported from `modules/pankration` of [Hurami89/xi-forever-offline-server](https://github.com/Hurami89/xi-forever-offline-server) at `0effd8979909d7b238b8329deca100fd9c01c6b1` (GPL-3.0), which cites BG Wiki, Shoya's Feral Skills Guide and Allakhazam. Two of its later fixes are included: every cage has its own way out, and menus stay within one chat packet. `species.txt` is generated from LandSandBoat `6d5a513` by `scripts/generate-pit-species.py`.

## Tests

`tests/server/solo_pankration_integration.lua` plays through the real NPCs, trades and menu packets: a capture, forging and refusals with nothing taken, sealing, teaching, a match with orders, a second match right after it, win, loss, draw and timeout, giving up, walking out, a lost connection, a crash in the fight and one before the payment, another monster in the place of the signed-up one, a whole ladder with its title, two missed weeks, a full bag, every prize and service, and the closed Pit.
