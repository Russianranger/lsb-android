# Handheld solo world

The optional solo build runs inside the managed LandSandBoat server. One FFXI client connects with the existing xiloader. Market activity, Conquest and companion behavior use the local database and server. The player keeps the world's configured level cap and expansions.

## Update an existing world

1. Install the signed 0.8.3 APK over the standard LSB Android app. Finish the current session and stop the client and managed server. Installing the APK alone leaves the active server selected.
2. Open the **Build** tab. If the selected source already shows LandSandBoat commit `6d5a5137024e21602e37032f6e55a682971329be`, reuse it. Otherwise choose **Fetch supported solo source**. Fetching source and missing build dependencies requires connectivity during preparation.
3. In step 2, check **Build with handheld solo features** and tap **Build fetched source with jemalloc**. If you already play on 0.8.2, this one-time rebuild adds the Squadmates menu connection to your map server. Wait for the completed build to show **Handheld solo features included**.
4. In step 3, choose **Keep current player data · copy and update**, then **Prepare database and stage this build**. Check the character count, database, and expected client in step 4. Check and deploy that staged pair, then start the managed server.
5. Sign in with your existing character. If you return to the previous deployment, its database contains the progress made before this switch. Each deployment keeps its own database.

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
