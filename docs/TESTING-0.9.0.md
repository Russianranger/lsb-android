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
| 8 | Second screen → **Inventory**. Move half a stack from the bag to the Mog Safe or Satchel. Check both in FFXI's own menus. | The same counts in both places. A piece you are wearing cannot be moved. |
| 9 | Second screen → **Guilds**. Compare one guild with its representative. | The same item, points and rest of the day. |
| 10 | Enter a battlefield with a pet (Beastmaster, Summoner, Dragoon or Puppetmaster) and a mate. Finish or leave, then walk through two zones. | No disconnect. Pet and mate behave normally afterwards. |
| 11 | Go to **Gate: The Pit** in Aht Urhgan Whitegate. With a soul plate: forge a reflector, sign up with a registrar, fight one match, give one order with `!pit order 1`, collect the result. | The result is paid once. The monster keeps its experience. |
| 12 | Stop the server, close the app, start again. Look at the Pit standings, the party list and the rules. | Everything is still there. The server says Ready. |
| 13 | Play ten minutes with **Second screen companion** off. | The same game, and the Squadmates menu on the main screen still works. |

**Please send back** the support ZIP after step 12. `server/startup-timing.json` in it has the startup times that nobody can measure without your device.

## Startup trials

Both are off and can stay off. If you want to try them, change one at a time under **Settings → Solo rules → Startup experiments**:

1. Restart the handheld, start the server, and note the time to Ready. Stop and start it again. Do this three times.
2. Turn on **Reuse map file checks**. Repeat.
3. Turn it off again and choose **Read-ahead · Two workers**. Repeat, then four workers.

Keep one only if its slowest start is also better. Warmth, stutter in the first zone or a longer worst case is a reason to leave it off.

## Without risking your world

For content your character has not unlocked. Step 3 → **Fresh database** makes a separate world. Your own world stays the retained previous deployment until you deploy again, so do this after you are satisfied with the update, and export a full database backup first. Create a test account there, and give its character game master rights with the server's own tools.

| Try | Expect |
|---|---|
| Assault, Leujaoam Cleansing with two mates | Entry with tag and orders. Points once. The squad is back after you leave. |
| Nyzul Isle, three floors with two mates | Lamps that need several people light with yours. Tokens once. |
| Zhayolm or Bhaflau Remnants | The permit is used once. Cells you open also free your mates. |
| Dynamis – San d'Oria | One hourglass. Only the Mega Boss wins the zone. |
| The Black Coffin, lost on purpose, then again | No progress from the loss. The second try works. |
| A Pit match, then force-close the app during the fight | The match does not count and can be fought again. |
| A Pit win, then force-close before collecting | The payment is waiting, once. |
| **Land kings → Timed respawn**, restart | Fafnir's, Adamantoise's and Behemoth's first timed date is kept through every later restart. |

## If something is wrong

1. Stop the client and the server.
2. To keep what you did on the new world, use **Server → Export full database backup** first.
3. **Server → Restore previous server + database** returns to the 0.8.8 world as it was when you updated. Its progress and the newer world's stay separate.
4. Leave the 0.9.0 app installed. It runs 0.8.8 worlds, and Android does not install an older version over a newer one.
