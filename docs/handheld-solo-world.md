# Handheld solo world

The optional solo build runs inside the managed LandSandBoat server. One FFXI client connects with the existing xiloader. Market activity, Conquest and companion behavior use the local database and server. The player keeps the world's configured level cap and expansions.

## Update preview and storage in 0.8.8

Open **Build → Preview update**. The launcher compares your deployed server with the source selected in Step 1 and the solo setting under Build defaults. It shows the expected FFXI client version, checks the bundled solo patches in order on a temporary copy, and checks whether Step 2 can reuse the saved compiler workspace. Use the suggested button to go directly to the required step. The actual number of executables rebuilt appears after Step 2.

| Your installation | What to expect |
|---|---|
| Your 0.8.7 solo server is deployed and the same source and solo option are selected | Install the signed 0.8.8 APK over the existing launcher. Open the preview, then choose **Return to Play**. Your existing server already has the same solo rules. |
| Your server still runs the 0.8.6 solo build | With the same supported source and solo option selected, the preview recommends Step 2. Keep the existing incremental workspace for this build. Stage a copy of your current player data in Step 3. |
| You already built the selected update | The preview can send you to Step 3, 4 or 5 depending on the staged build and database. Check the database choice and character count before deployment. |
| The selected source conflicts with a solo patch | The preview identifies the conflict before compilation. Select a compatible source in Step 1 or choose the standard server under Build defaults. |

Choose **Compare a launcher APK** to inspect a file on your device before installation. It shows the installed and offered versions, the signing information available from Android, and whether the bundled solo gameplay files can be matched. The source and workspace preview uses the server tools in the **installed** launcher. Neither check downloads an update.

Choose **View storage breakdown** in the preview, or open **Manage backups and storage**. **Usage** separates the original client import, prepared client, server deployments, selected source and build output, incremental build workspace, compiler cache, and local recovery copies. **Exports** lists backups the app can locate through Android Files. Use **Copies** to review an individual cleanup and its effect.

- **Keep the incremental build workspace** to reuse compiled objects and linked executables in Step 2. Clearing it makes the next Step 2 start a fresh build. It does not remove the deployed server or characters.
- **Compiler cache** can speed up future compilations. Clearing it leaves the incremental build workspace available.
- **Original imported client** is eligible for optional removal once the launcher can verify the prepared, playable client. A fresh client preparation will then require the full client ZIP again.

## Solo quests and guilds in 0.8.7

| In game | What changes |
|---|---|
| **Boarding permit** | Pay Faursel or complete his normal item trade in Lower Jeuno. Leave the zone and return to collect the permit. This also works if your order was pending when you updated. |
| **Automaton upgrades** | Talk to Ghatsad again after handing in everything required for a frame or head. He can finish a fully paid order on your next conversation, including one placed before the update. |
| **Artifact Armor** | Call a personal squadmate with the required main job before approaching the quest giver. You and the mate must each meet the quest's level requirement. A called mate accompanies you through a city where Trusts cannot appear. Guslam offers your own eligible job first, then the first qualifying mate in summon order. Your character still completes the prerequisites and receives the rewards. |
| **Guild Points** | At Novice rank or higher, sign with each craft's Union Representative, including fishing. Keep all your contracts. Each representative accepts their own daily item and spends only that craft's balance. Daily allowances reset at Japanese midnight. Your previous contract, balances and current day's progress carry forward. |
| **Guild shop stock** | Regular supplies replenish up to the shop's listed target on the first visit of a new Vana'diel day (57 minutes 36 seconds of real time). Purchases still deplete the shelf. The shop remembers what you bought or sold through a restart. Items stocked only by player sales still require a sale. The first visit after upgrading starts with the shop's configured opening stock. |

**Testing the incremental build on an existing handheld**

1. For a direct comparison, run Step 2 once on **0.8.6** with the supported source and handheld solo features enabled. A successful Step 2 is sufficient to save the workspace. You can leave your current world deployed.
2. Install 0.8.7 over the existing launcher. Stop the client and server, reuse the same Step 1 source, keep **Build with handheld solo features** enabled and run **Build → Step 2**. The completed build shows **Incremental build**, the number of unchanged executables, and the names rebuilt. If you are starting with a fresh workspace, Step 2 creates it on this run.
3. Choose **Keep current player data · copy and update** in Step 3. Check the build and character count in Step 4, then deploy the checked pair in Step 5. Start the server and sign in normally.

## Incremental server updates in 0.8.6

For a launcher-only update, install the APK and use **Play → Quick login**. Run **Build → Step 2** when you want to update the server itself. For a new LandSandBoat revision, fetch or import it in Step 1 first. For updated handheld solo features bundled with the APK, you can reuse your selected compatible source and keep **Build with handheld solo features** enabled.

| Server change | What Step 2 does |
|---|---|
| First build with 0.8.6 | Creates a persistent CMake workspace. Allow time for a full build. An existing compiler cache can reduce the work. |
| Only Lua, SQL or ordinary runtime data changed | Prepares a new checked server payload. Up-to-date native objects and executables are reused. |
| C++ or a header changed | Compiles the affected source files and relinks the programs that depend on them. A widely used header can affect most of the server. |
| Build settings or dependencies changed | Reconfigures the build. An incompatible toolchain or a cleared workspace needs a fresh build. |

After a server update, choose **Keep current player data · copy and update** in Step 3, check the staged build and database in Step 4, and deploy in Step 5. You can continue using the current deployment until you install the checked pair. The solo patches still need to match the selected LandSandBoat source.

The saved build files use device storage. To reclaim it, remove **Incremental server build files** under **Manage backups and storage**. The next Step 2 build recreates them. Complete-session backups keep the verified build and your world. After restoring one, the next source build creates a new workspace.

## Second screen in 0.8.5

The companion starts off. On a Thor, turn on the lower panel in extended display mode. In the launcher, enable **Settings → Display & performance → Second screen companion**. You can also use **Game menu → Turn on second screen** or **Turn off second screen** while playing. Android must expose the other screen as a presentation display. The companion remembers the last tab, closes with the game view, and keeps controller focus on the game. Check **Game menu → Client status** if the lower panel stays blank.

Install the signed 0.8.5 APK over your existing app. With a 0.8.3 or 0.8.4 solo server, you can use the basic roster, create, summon and dismiss controls, FFXI menu shortcuts and Actions immediately. For live terrain, location, bag contents, profile changes and ventures, update the managed solo server once.

1. Stop the client and server. If you already fetched the supported source at `6d5a513`, reuse it. Otherwise select **Build → Step 1 → Fetch supported solo source**.
2. In **Build → Step 2**, open **Change build defaults** and enable **Build with handheld solo features**. Return to Step 2 and run **Build fetched source with jemalloc**. Use the new build even if an older one already passed.
3. Choose **Keep current player data · copy and update** in Step 3 and prepare the staged database. Check the character count and staged build in Step 4, then deploy the checked pair in Step 5. Start the server and sign into your character.

**Squadmates** shows six saved slots. Choose **Create**, use the lower-screen keyboard and pick a job and level. Tap a name for training, jobs, role, gear and ventures. Dismiss an active mate before editing their profile. **Dismiss** keeps the saved slot. Confirming **Release** permanently removes that mate. Claim completed venture rewards from the roster, then collect the delivery in game.

**Map** shows your position, facing direction and recent trail on walkable terrain from the installed server. It overlays all floors and falls back to a coordinate trail if the zone has no usable navigation data. Drag or pinch to explore. **Fit** shows the zone and **Center** resumes following you. **Game map** opens FFXI's own map on the main display.

**Inventory** shows the main bag, gil, quantities and equipped flags. Use **Equipped** or **Stacks** to filter the bag, and **Refresh** after a change. Use **FFXI items** on the main screen to manage items.

**Actions** sends FFXI's standard keyboard shortcuts to the game. Finish typing in chat first. Map, Fish and Sit press Escape before entering a command, which can close an unfinished chat draft.

## Update an existing world

### From a working 0.8.3 solo world

Finish your session and stop the client and managed server. Install the signed **LSB-Android-0.8.4.apk** over your existing app, then open **Play → Quick login** as usual. The launcher uses your existing deployment, characters and squadmates. You can skip all five Build steps. [Download the signed APK](https://github.com/Russianranger/lsb-android/releases/download/v0.8.4/LSB-Android-0.8.4.apk)

### Add the Squadmates menu to an older deployment

1. Finish your session, stop the client and managed server, and install the signed 0.8.4 APK over the standard LSB Android app.
2. Open **Build**. In step 1, reuse LandSandBoat commit `6d5a5137024e21602e37032f6e55a682971329be` if it is already selected. Otherwise choose **Fetch supported solo source**. Fetching source and missing build dependencies requires connectivity during preparation.
3. In step 2, tap **Change build defaults** and enable **Build with handheld solo features**. Return to step 2 and tap **Build fetched source with jemalloc**. This one-time rebuild adds the Squadmates menu connection to an older map server, including the 0.8.2 solo server. Wait for **Handheld solo features included**.
4. In step 3, choose **Keep current player data · copy and update**, then **Prepare database and stage this build**. Review the character count, database and expected client in step 4, then tap **Check staged build and database**.
5. In step 5, tap **Deploy checked build and database**, confirm the staged pair, then start the managed server and sign in with your existing character. Each deployment keeps its own database. Returning to the previous deployment restores the progress recorded there.

## Use the Squadmates menu

Sign into your managed solo world, then open the top-right **☰ Game menu → Squadmates**. Choose **Create squadmate**, type a name (3–15 letters), pick an available job and confirm. The server assigns the first free slot. For example, creating Mira as a White Mage produces a **Summon Mira WHM** button in that slot. The starting level defaults to 1. You can choose a higher starting level up to your own main-job level or 12, whichever is lower.

Select a saved mate to summon them. Once they join your party, the same slot offers **Dismiss**. Mates on Ventures show their away status. Up to five mates can accompany a solo character, and all six saved slots are available for selection. The current character's roster, including mates originally created in chat, is loaded from the local map server when the panel opens.

## Playing

| Feature | What to try |
|---|---|
| Crafting | Train all eight synthesis crafts on one character. Normal guild rank tests still apply. The build retains the world's common craft threshold and gives enough specialization points to reach 110 in each craft. |
| Gathering and fishing | Use regular tools at a mining, logging, harvesting or excavation point. The solo defaults raise low obtain chances to 80% and halve the underlying tool-break rate. Fishing is enabled through the native rod, bait and fishing minigame. |
| Treasure caskets | Fight normal monsters in Ghelsba Outpost, Giddeus, Palborough Mines or another supported area. Extra chests use the configured casket drop rate, are claimable by the winning party, and last three minutes. Fourteen additional zones are covered. Stock-zone brown chests retain their lock puzzles. |
| Long-spawn NMs | Real time passes while the server is off for the growth chains ending in Voluptuous Vilma, Father Frost, Taisaijin and Defoliate Leshy. The next eligible roam advances an overdue chain. Argus and Leech King retain the shared spawn choice. Twenty-four individual NMs retain their timers, including Tiamat, Vrtra, Jormungand, Cerberus, Khimaira, Hydra, Ash Dragon, Cactrot Rapido and Waraxe Beak. A fresh world starts with the normal server rolls. |
| Conquest | Close the world and return later. New solo deployments adopt the current standings. Six-hour increments of offline time advance regional influence, and missed Monday 00:00 JST tallies change ownership. A start processes up to four weeks. |
| Auction house | At a normal AH counter, **LSB Provisioner** rotates through 92 supplies, weapons, armor, instruments and scrolls. Open **Price History** for an empty catalogue item to request stock. Each five-minute interval allows eight requests and up to eight purchases from players, paid through the delivery box. The provisioner caps its asking prices and its bids on player listings at the cheapest indexed NPC gil price under the supported server’s default shop settings. A Bronze Sword asks 201 gil and a lugworm asks 9 gil (891 for 99). An item is omitted from provisioner stock when NPC buyback would make resale profitable. Player bids still follow normal AH rules. For venture loot the provisioner bids up to 15 gil per Moko Grass and 210 per Silver Ore (NPC ceiling 315). Higher player asks stay listed for other bidders. |
| Personal squad | In an outdoor area where Trusts are allowed, enter `!squad new Mira WHM`, `!squad role 1 healer` and `!squad call 1`. Recruit another mate and use `!squad call 2` to bring both. After an EXP-bearing fight, `!squad levels SLOT` shows that mate's progress. |

Save up to six companions per character. A solo character can call five at once, including mates of the same job. Every player and ordinary Trust takes one of the six party seats. Ordinary Trust spells keep their Rhapsodies key-item limits. Personal companions can fill the open seats without those key items and still follow area, battlefield and alliance restrictions. Each living, nearby mate earns its own job XP from your monster kills. Use `!squad dismiss 2` or the normal Trust Release action for one mate, and `!squad dismiss` for all. Your selected mates return in order after zoning into an eligible area. After a fresh login, call the slots you want again.

New mates start at level 1 by default. An explicit starting level can be as high as 12 within your main-job level. Each mate keeps its own job XP through level 75 and supports 20 jobs from the level-75 era, including Dancer and Scholar. New levels take effect on the next call. Use `!squad equip 1` while the mate is dismissed to save eligible base items from the player's equipped gear. Gear is saved per job. `!squad help` lists the other commands. Dancer uses sambas, steps and main-job waltzes. Scholar uses level-appropriate healing and elemental magic. Addendum-exclusive spells and separately summoned pets are outside this version. Pet jobs use the companion’s own combat behavior.

On Thor or Odin 3, start with two mates and complete a battlefield victory cutscene. For a frame-rate or temperature comparison, repeat the same outdoor fight with one mate and then with your preferred party size, using the same client settings.

## Send a benched mate on a venture

Use `!venture start 2 forage` to send the mate in slot 2. Each saved mate can hold one assignment. Dismiss a called mate first. The timer uses real hours and continues while the app is closed.

| Task | Time | Mate XP | Delivery Box reward |
| --- | ---: | ---: | --- |
| `forage` | 1 hour | 300 | 2 Moko Grass |
| `survey` | 4 hours | 1,000 | 200 gil |
| `caravan` | 8 hours | 1,800 | 600 gil and 1 Silver Ore |

Use `!venture status` to see return times and `!venture claim 2` to bring slot 2 home. An assignment waits until you claim it. The mate earns XP for the main job it left with, up to level 75. Gil and supplies arrive from **Squad Office** at the Delivery Box, even when your bags are full. When the world’s incoming mail queue is full, or a claim would exceed 32 outstanding Squad Office parcels, collect earlier deliveries and repeat the claim.
