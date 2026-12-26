# Part of smoke.sh, which provides $package, $folder, $data, $work and play(): change versions as the launcher and
# install.sh do. The same files under the next number, with a world that claims to be newer, are the next version.
next=$HOME/next; rm -rf "${next:?}" "${work:?}/repack"; mkdir -p "$next" "$work/repack"; cp "$package"/* "$next/"
repack() {   # repack <kind> <top folder> <new name>: put what is in repack/ back into the release
    rm -f "$next"/"$(awk -v kind="$1" '$1==kind{print $6}' "$package/components.txt")"
    tar -C "$work/repack" --owner=0 --group=0 -cf - "$2" | zstd -q -3 -o "$next/$3.tar.zst"
    awk -v kind="$1" -v id="$3" -v sum="$(sha256sum < "$next/$3.tar.zst" | cut -d' ' -f1)" -v bytes="$(stat -c %s "$next/$3.tar.zst")" \
        '$1==kind{$2=id;$3=sum;$4=bytes;$6=id".tar.zst"} {print}' "$next/components.txt" > "$next/components.new"; mv "$next/components.new" "$next/components.txt"
}
part() { awk -v kind="$1" -v field="$2" '$1==kind{print $field}' "$package/components.txt"; }
version=$(part app 2); newer=${version%.*}.$((${version##*.} + 1))
tar -xf "$package/$(part world 6)" -C "$work/repack"; top=$(ls "$work/repack")
python3 - "$work/repack/$top/android-build.json" <<'PY'
import json, sys, time, uuid
report = json.load(open(sys.argv[1]))
report.update(build_id=str(uuid.uuid4()), finished_at=time.time())
json.dump(report, open(sys.argv[1], 'w'), indent=2)
PY
repack world "$top" "world-test$(date +%s)"; rm -rf "${work:?}/repack/$top"
tar -xf "$package/$(part app 6)" -C "$work/repack"; top=$(ls "$work/repack"); echo "$newer" > "$work/repack/$top/VERSION"
grep -v '^app \|^lsb-deck' "$next/components.txt" > "$work/repack/$top/components.txt"
repack app "$top" "lsb-$newer"; sed -i "s/^app lsb-$newer /app $newer /" "$next/components.txt"; rm -rf "${work:?}/repack"

is() { [ "$("$folder/lsb" version)" = "$1" ] || { echo "expected version $1, found $("$folder/lsb" version)"; exit 1; }; echo "ok: $2"; }
mine() { find "$data" -type f ! -path '*/launcher/run/*' ! -path '*/logs/*' -printf '%P %s %T@\n' | sort | sha256sum; }
rm -rf "${folder:?}/app/${newer:?}" "${folder:?}/app/previous"   # from a run before this one
before=$(mine)
mv "$next/lsb-$newer.tar.zst" "$work/whole"; head -c 100000 "$work/whole" > "$next/lsb-$newer.tar.zst"
if LSB_RELEASE="file://$next" bash "$folder/app/current/deck/install.sh" --folder "$folder" --status "$work/status" < /dev/null; then echo 'A damaged download was accepted'; exit 1; fi
grep '^error ' "$work/status"; is "$version" 'a damaged download changes nothing'

mv "$work/whole" "$next/lsb-$newer.tar.zst"
LSB_RELEASE="file://$next" play upgrade upgrade leave   # the launcher does it, and opens again as the new version
is "$newer" 'the update is in use'
[ "$(cat "$folder/app/previous")" = "$version" ] && [ -d "$folder/app/$version" ] && [ -d "$folder/lib/$(part world 2)" ]; echo 'ok: the version before is kept, with its world'
play newer newer leave

play back back older leave
is "$version" 'the launcher went back'
before=$(mine); LSB_RELEASE="file://$next" bash "$folder/app/current/deck/install.sh" --folder "$folder" < /dev/null; is "$newer" 'the newer version can be put in use again'
bash "$package/install.sh" --folder "$folder" < /dev/null; is "$version" 'an older package can be installed over a newer one'
[ "$before" = "$(mine)" ] || { echo 'Installing touched the data folder'; exit 1; }; echo 'ok: world, game and settings were not touched'
