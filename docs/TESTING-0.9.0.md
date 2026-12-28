# LSB Android 0.9.0 on the Thor

Version 0.9.0, Android version code 93, solo format 7. Follow [Update from 0.8.8](handheld-solo-world.md#update-from-088-to-090) first. Use only an APK signed with the original certificate (SHA-256 `f1e6b27114c823eaf938d0b43316572303ae9e88743776112a705356c46a035e`). **Build → Compare a launcher APK** shows the signer before you install. An APK taken straight from GitHub Actions has a throwaway signature, and Android will refuse it over your app.

## The short route

About 40 minutes of play after the build. Stop at the first step that differs and export a support ZIP from **Diagnostics**.

| # | Do this | Expect |
|---|---|---|
| 1 | After installing, open **Build → Preview update** before changing anything. | Deployed: solo format 6. Selected: format 7. All 17 patches fit. Next step: Step 2. |
| 2 | Run Step 2, then open the build receipt. | **Incremental build**. Only the map server is rebuilt. The other programs are listed as unchanged. |
| 3 | Step 3 with **Keep current player data · copy and update**, then Step 4. | The same number of accounts and characters as before, expected client `30260904_1`. |
| 4 | Deploy in Step 5, turn on airplane mode, start the server and use Quick login. | The same character, level, gil, bags, guild contracts and six saved mates. |
| 5 | Call two mates. Open **Squadmates → Parties → Save party**. Dismiss both, then summon the party. | Both return in the saved order with their jobs and outfits. |
| 6 | In a fight, open a mate → **Orders** and pick a weapon skill once it has 1,000 TP. | One weapon skill, and the panel names it. Without enough TP it says so, and nothing happens later on its own. |
| 7 | Give a healer one rule: *party member with least HP · HP below 75% · Best Cure*. Fight until you are hurt. | The cure comes at about that point. The Rules panel names the rule under **Last used**. |
| 8 | Companion → **Inventory**. Move half a stack from the bag to the Mog Safe or Satchel. Check both in FFXI's own menus. | The same counts in both places. A piece you are wearing cannot be moved. |
| 9 | Companion → **Guilds**. Compare one guild with its representative. | The same item, points and rest of the day. |
| 10 | Enter a battlefield with a pet (Beastmaster, Summoner, Dragoon or Puppetmaster) and a mate. Finish or leave, then walk through two zones. | No disconnect. Pet and mate behave normally afterwards. |
| 11 | Go to **Gate: The Pit** in Aht Urhgan Whitegate. With a soul plate: forge a reflector, sign up with a registrar, fight one match, give one order with `!pit order 1`, collect the result. | The result is paid once. The monster keeps its experience. |
| 12 | Stop the server, close the app, start again. Look at the Pit standings, the party list and the rules. | Everything is still there. The server says Ready. |
| 13 | Turn **Second screen companion** off and play ten minutes. Open **Game menu → Companion panels** and move through it with the controller. | The same game. The panels open on the main screen, and B or **Back to the game** closes them. |

**Please send back** the support ZIP after step 12. `server/startup-timing.json` in it has the startup times that nobody can measure without your device.

## Startup trials

Both are off and can stay off. If you want to try them, change one at a time under **Settings → Solo rules → Startup experiments**:

1. Restart the handheld, start the server, and note the time to Ready. Stop and start it again. Do this three times.
2. Turn on **Reuse map file checks**. Repeat.
3. Turn it off again and choose **Read-ahead · Two workers**. Repeat, then four workers.

Keep one only if its slowest start is also better. Warmth, stutter in the first zone or a longer worst case is a reason to leave it off.

## Content your character has not unlocked

`LSB-0.9.0-test-world.sql.gz` is a separate, ready-made world with six prepared characters. Each one is level 75 in every job, has six trained mates, gil and gear, and stands at its entrance with the right orders or key items. It holds no game files and nothing of yours.

Use it after you are happy with your own updated world. The launcher keeps one previous deployment, and the test world takes that place.

1. **Server → Export full database backup**, and save it outside the app.
2. **Build → Step 3 → Import database backup**, and pick the file. Choose **Replace player data · use imported SQL**, then prepare, check and deploy as usual.
3. Start the server. Sign in with the account `tester` and the password `lsbtest1`.
4. When you are done, **Server → Restore previous server + database** brings your own world back, exactly as you left it.

| Character | Do this | Expect |
|---|---|---|
| **Leujaoam**, in Caedarva Mire | Call two mates and touch the Runic Seal. Defeat the 15 worms and open the box. | The squad enters with you. Points once. Outside, the squad is back. |
| **Nyzul**, in Alzadaal Undersea Ruins | Enter with two mates, start at floor 1 and clear three floors. | Where several people must light lamps, your mates light theirs with yours. Tokens once. |
| **Remnant**, in Alzadaal Undersea Ruins | Enter Zhayolm Remnants with two mates and use a cell. | The permit is used once. A cell frees your mates too. |
| **Dynamis**, in West Ronfaure | Call two mates here, walk into Southern San d'Oria and use the Trail Markings. | One hourglass, 60 minutes. Only the Mega Boss wins the zone. |
| **Coffin**, in Arrapago Reef | Board the Cutter with two mates. Lose once on purpose, or leave. | No progress from a loss. `!addkeyitem EPHRAMADIAN_GOLD_COIN` gives a coin for a second try. |
| **Pankration**, in The Colosseum | Trade Abhrem the soul plate and an ice crystal, or sign up with the finished monster. Force-close the app during a match, start again, then win one and close before collecting. | The broken match does not count. The won one still pays, once. |

These characters may use the server's game master commands. `!godmode` makes a long run short.

## If something is wrong

1. Stop the client and the server.
2. To keep what you did on the new world, use **Server → Export full database backup** first.
3. **Server → Restore previous server + database** returns to the 0.8.8 world as it was when you updated. Its progress and the newer world's stay separate.
4. Leave the 0.9.0 app installed. It runs 0.8.8 worlds, and Android does not install an older version over a newer one.
