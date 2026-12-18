#!/usr/bin/env python3
"""Generate the handheld auction's stock LSB gil-vendor limits.

Run python scripts/generate-auction-prices.py /path/to/pinned/LSB > server/solo_world/npc_prices.sql
No game server, network or Lua runtime is used.
"""
import argparse
import math
from pathlib import Path
import re
import subprocess

PIN = '6d5a5137024e21602e37032f6e55a682971329be'
ENTRY = re.compile(r'\{\s*xi\.item\.(\w+)\s*,\s*(\d+)\s*(?=[,}])')


def lua(path):
    return re.sub(r'--\[\[.*?\]\]|--[^\n]*', '', path.read_text(), flags=re.S)


def stock_table(script, name):
    """Read only the named Lua literal, excluding quest trades in the same script."""
    declaration = re.search(r'\b' + re.escape(name) + r'\s*=\s*(\{)', script)
    if not declaration:
        raise ValueError(f'Missing stock table {name}')
    start = declaration.start(1)
    depth = 0
    for match in re.finditer(r'[{}]', script[start:]):
        depth += 1 if match[0] == '{' else -1
        if depth == 0:
            return script[start:start + match.end()]
    raise ValueError(f'Unclosed stock table {name}')


def guild_price(row):
    # guild_shops.lua locks the daily price after trimming the shelf to targetStock.
    # Including player-replenished guild stock also covers repurchases on later days.
    maximum = row['maxStock']
    stock = row['targetStock']
    floor = row.get('priceFloor', 3 * maximum / 4)
    top = row['buyMax']
    if floor <= 0:
        return top
    knee = (2 / 3) * floor
    if stock <= knee:
        return top * (125 - math.floor(150 * stock / floor)) // 125
    return top * (200 - math.floor(100 * (stock - knee) / (maximum - knee))) // 1000


def generate(root):
    scripts = root / 'scripts'
    ids = dict(re.findall(r'^\s*(\w+)\s*=\s*(\d+)\s*,', lua(scripts / 'enum/item.lua'), re.M))
    prices, fixed_buyback, guild_curve = {}, {}, set()

    def cap(item, price):
        item_id = int(ids[item])
        prices[item_id] = min(price, prices.get(item_id, price))

    def shop(stock, fame=False):
        for item, base in ENTRY.findall(stock):
            # shop.general with national, Selbina or Norg fame and default SHOP_PRICE=1.
            price = max(1, int(base) * 90 // 100) if fame else int(base)
            cap(item, price)

    # The pinned stock build enables no era vendor overrides. Rank, conquest and
    # progression gates affect availability, so include their prices when unlocked.
    # Enumerate tracked paths to catch missing files in sparse checkouts.
    tracked = subprocess.check_output(
        ['git', '-C', str(root), 'ls-files', '--', 'scripts/zones/*/npcs/*.lua'], text=True)
    for relative in tracked.splitlines():
        script = lua(root / relative)
        for kind, name, region in re.findall(r'xi\.(shop\.general|shop\.nation|besieged\.shop)\(player, (\w+)([^)]*)\)', script):
            # Jeuno stays at price rank 11 (100%) even when passed as a fame area.
            fame = kind == 'shop.nation' or bool(region and 'JEUNO' not in region)
            shop(stock_table(script, name), fame)
            for extra in re.findall(r'table\.insert\(' + name + r',\s*(\{[^}]+\})\)', script):
                shop(extra, fame)

    shared = lua(scripts / 'globals/shop.lua')
    for function in ('outpost', 'celebratory', 'handleValerianoShop'):
        body = shared.split(f'xi.shop.{function} = function', 1)[1]
        shop(stock_table(body, 'stock'), fame=function == 'handleValerianoShop')
    for table in ('xi.shop.generalGuildStock', 'xi.shop.curioVendorMoogleStock', 'regionalStockTable'):
        shop(stock_table(shared, table), fame=table == 'regionalStockTable')

    guilds = lua(scripts / 'data/guild_shops.lua')
    for item, fields in re.findall(r'\{\s*id\s*=\s*xi\.item\.(\w+)\s*,([^}]+)\}', guilds):
        row = {name: float(value) if '.' in value else int(value)
               for name, value in re.findall(r'(\w+)\s*=\s*(\d+(?:\.\d+)?)\b', fields)}
        no_sell = re.search(r'\bnoSell\s*=\s*true', fields)
        if row['targetStock'] and (row['initial'] or row['restockRate'] or not no_sell):
            cap(item, guild_price(row))
        if not no_sell:
            item_id = int(ids[item])
            if 'sellPrice' in row:
                fixed_buyback[item_id] = max(row['sellPrice'], fixed_buyback.get(item_id, 0))
            else:
                guild_curve.add(item_id)

    # A quiver, pouch or tool bag opens into loose items. A vendor who sells the
    # container also caps its contents, otherwise unpacking it would pay a profit.
    boxes = {}
    for script in sorted((scripts / 'items').glob('*.lua')):
        text = script.read_text()
        if 'itemBoxOnItemCheck' not in text:
            continue
        box = re.search(r'^-- ID:\s*(\d+)', text, re.M)
        contents = re.findall(r'giveItem\(\s*target\s*,\s*\{\s*\{\s*xi\.item\.(\w+)\s*,\s*(\d+)\s*\}\s*\}\s*\)', text)
        if box and len(contents) == 1 and contents[0][0] in ids:
            boxes[int(box[1])] = (contents[0][0], int(contents[0][1]))
    for box, (item, count) in sorted(boxes.items()):
        if box in prices and prices[box] >= count:
            cap(item, prices[box] // count)

    # Guild Point rewards are earned, so the provisioner neither sells nor buys
    # them. A zero ceiling keeps points from turning into repeatable gil.
    points = lua(scripts / 'globals/hobbies/crafting/guild_points.lua')
    for table in ('xi.crafting.hqCrystals', 'xi.crafting.guildItemTable'):
        for item in re.findall(r'id\s*=\s*xi\.item\.(\w+)', stock_table(points, table)):
            prices[int(ids[item])] = 0

    rows = []
    for item_id in sorted(prices.keys() | fixed_buyback.keys() | guild_curve):
        rows.append(f"({item_id},{prices.get(item_id, 'NULL')},{fixed_buyback.get(item_id, 0)},{int(item_id in guild_curve)})")
    return (f'-- Generated by scripts/generate-auction-prices.py from LandSandBoat {PIN}.\n'
            'INSERT INTO lsb_solo_auction_npc_prices (itemid,ceiling,fixed_buyback,guild_curve) VALUES\n' +
            ',\n'.join(rows) + ';\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('server', type=Path)
    args = parser.parse_args()
    revision = subprocess.check_output(['git', '-C', str(args.server), 'rev-parse', 'HEAD'], text=True).strip()
    if revision != PIN:
        parser.error(f'Expected LandSandBoat {PIN}, got {revision}')
    print(generate(args.server), end='')
