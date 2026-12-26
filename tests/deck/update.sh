#!/bin/bash
# update.sh <folder with the package> <installation> <work folder>: change versions like the launcher and install.sh do
set -euo pipefail
package=$1 folder=$2 work=$3
next=$work/next; rm -rf "$next"; mkdir -p "$next"; cp -l "$package"/* "$next/" 2>/dev/null || cp "$package"/* "$next/"
read -r _ version _ _ unpacked file < <(grep '^app ' "$package/components.txt")
number=${version##*.}; newer=${version%.*}.$((number + 1))
# The same files under the next number are a new version as far as every tool here is concerned.
mkdir "$work/repack"; tar -xf "$package/$file" -C "$work/repack"; echo "$newer" > "$work"/repack/*/VERSION
tar -C "$work/repack" -cf - app | zstd -q -3 -o "$next/lsb-$newer.tar.zst"; rm -rf "${work:?}/repack" "${next:?}/$file"
{ grep -v '^app ' "$package/components.txt"; echo "app $newer $(sha256sum < "$next/lsb-$newer.tar.zst" | cut -d' ' -f1) $(stat -c %s "$next/lsb-$newer.tar.zst") $unpacked lsb-$newer.tar.zst"; } > "$work/components.txt"
rm -f "$next/components.txt"; mv "$work/components.txt" "$next/components.txt"

is() { [ "$("$folder/lsb" version)" = "$1" ] || { echo "expected version $1, found $("$folder/lsb" version)"; exit 1; }; echo "ok: $2"; }
before=$(find "$folder/data" -type f ! -path '*/launcher/run/*' ! -path '*/logs/*' -printf '%P %s %T@\n' | sort | sha256sum)

cp "$next/lsb-$newer.tar.zst" "$work/whole"; rm "$next/lsb-$newer.tar.zst"; head -c 100000 "$work/whole" > "$next/lsb-$newer.tar.zst"
if LSB_RELEASE="file://$next" bash "$folder/app/current/deck/install.sh" --folder "$folder" --status "$work/status" < /dev/null; then echo 'A damaged download was accepted'; exit 1; fi
grep '^error ' "$work/status"; is "$version" 'a damaged download changes nothing'

mv "$work/whole" "$next/lsb-$newer.tar.zst"
LSB_RELEASE="file://$next" bash "$folder/app/current/deck/install.sh" --folder "$folder" --status "$work/status" < /dev/null
is "$newer" 'the update is in use'
[ "$(cat "$folder/app/previous")" = "$version" ] && [ -d "$folder/app/$version" ] && echo 'ok: the version before is kept'
[ "$(ls "$folder/lib" | wc -l)" = 3 ] && echo 'ok: the shared parts were not unpacked again'
bash "$package/install.sh" --folder "$folder" < /dev/null; is "$version" 'an older package can be put back'
after=$(find "$folder/data" -type f ! -path '*/launcher/run/*' ! -path '*/logs/*' -printf '%P %s %T@\n' | sort | sha256sum)
[ "$before" = "$after" ] || { echo 'The update touched the data folder'; exit 1; }
echo 'ok: world, game and settings were not touched'
