# Short quest waits (0.9.0)

**Settings → Solo rules → Short quest waits** is on by default. It covers the quests in the second table. Items, payments, story order and zone changes stay as they are, and turning it off returns to the stock waits at once.

**Already short since earlier releases, and not changed by the rule**

| Quest | What happens |
|---|---|
| The Road to Aht Urhgan | Faursel finishes the boarding permit after you leave Lower Jeuno and return. The items or the 500,000 gil are still needed. |
| Ghatsad's automaton frames and heads | A paid order is ready at the next talk. |

**New in this release**

| Quest | Stock wait | With the rule |
|---|---|---|
| Crafted Corsair artifact armor | next Vana'diel day after each payment | one minute |
| Crafted Magus (Blue Mage) artifact armor | next Vana'diel day after the payment and after the pause before it | one minute each |
| Crafted Puppetry (Puppetmaster) artifact armor | next Vana'diel day after the payment | one minute |
| Storms of Fate, then Shadows of the Departed | next Vana'diel day | one minute |
| Shadows of the Departed, then Apocalypse Nigh | next Vana'diel day, twice | one minute each |

Whichever clock ends first counts, so no wait can become longer. An order paid before the upgrade needs no second payment, only its minute.

**Tests.** Nine native tests run the NPCs of these quests with the rule on and off, including the payments, the order slip, the area change, an order from before the upgrade and the last scenes of the two story lines.
