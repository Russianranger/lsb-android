# Squadmates in restricted battles (0.9.0)

A personal mate joins only beside an owner who is already inside. The owner alone registers, pays, earns progress and opens chests. Mates fight at the owner's capped level, under the owner's locks, and leave with the owner. Ordinary Trusts keep every stock rule. **Settings → Solo rules → Squadmates in party battles** turns the additions off.

"Tested" means a complete run on the native map engine, through the area's own NPCs and scripts: entry, play, reward, exit, and what happens on failure. It does not mean that every encounter of that family was played.

| Family | Tested from start to finish | What blocked a solo player on the server | What was added |
|---|---|---|---|
| Assault | Leujaoam Cleansing: tag, orders, armband, 15 worms, 1,650 points once. A run at the level 50 cap that fails by time, once. Entry without orders or armband is refused. | Nothing. Trusts are allowed and one player may enter. | Level cap for mates, return of the squad after the run |
| Nyzul Isle | Investigation: three floors with three objectives, Runic Disc, tokens once | The investigation was switched off. One lamp objective wants three people at once. | Switched on. Each living mate lights one more lamp when you light yours. |
| Salvage | Zhayolm Remnants by every route to the last chariot. Bhaflau Remnants by four routes. Permit used, cells, clean exit. | The entrances were closed, also in the original project | Entrances of these two areas, shared locks and cells |
| Dynamis | Dynamis–San d'Oria: hourglass, one extension, Mega Boss victory once, expiry, lockout, support job lock | Nothing. Only the Mega Boss can win. Lesser notorious monsters and Dynamis Lord's copies cannot. | Shared support job lock |
| Aht Urhgan missions | The Black Coffin: scenes, entry, success, a failure by time, a second try, walking out | Nothing in the battle itself | Return of the squad after scenes |
| Battlefields | Shooting Fish at Horlais Peak: level cap 20, two of five mates fit, crate pays once, a loss keeps the orb. Monarch Linn: Fire in the Sky, and the 37 tests of the original project. | Orb, ENM and quest battles refuse Trusts. Monarch Linn could be entered without the right item and paid through the crate. | Mates in battles for three or more, and LandSandBoat's own Monarch Linn fix (`ca124fbb`) |

**All battlefields at once.** 141 battles on this server refuse Trusts. 116 of them are for three or more players and now admit personal mates. The other 25 are meant for one player and still admit only you. This sweep checks entry and level cap, not the fights.

**Not covered**

- **Arrapago Remnants and Silver Sea Remnants** stay closed. On this server the first still has an old script that neither takes the permit nor guards its floors, and the second is only a skeleton.
- **Einherjar and Limbus** stay closed to mates. The server allows no Trusts there and these contents were not part of this release.
- **Assaults that the server does not have** are not added.
- **The lamp help is a simplification.** Mates do not walk to their lamps.
- **The Black Coffin's pier scene** was started directly in the test. The battle itself ran through its own entrance.
