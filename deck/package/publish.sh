#!/bin/bash
# Put a finished package into the rolling pre-release "steam-deck": publish.sh <folder with the package>
# Needs gh with write access. Only the workflow's publish job runs this, and only when somebody starts it by hand.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); package=$(cd "$1" && pwd); tag=steam-deck
version=$(sed -n 's/^app \([^ ]*\) .*/\1/p' "$package/components.txt")
[ -n "$version" ] || { echo 'No version in components.txt' >&2; exit 1; }
if ! gh release view $tag > /dev/null 2>&1; then
    gh release create $tag --prerelease --target "${GITHUB_SHA:-Steam-deck}" --title "LSB for Steam Deck (preview)" --notes-file "$here/RELEASE.md"
fi
old=$(gh release download $tag --pattern components.txt --output - 2>/dev/null || true)
there=$(gh release view $tag --json assets --jq '.assets[].name')
# The parts have their checksum or version in the name, so a part that is there is the right one. The list goes last:
# until it changes, every installer still sees the version before, complete.
while read -r kind _ _ _ _ file; do
    case $kind in app|runtime|wine|world) grep -qxF "$file" <<< "$there" || gh release upload $tag "$package/$file";; esac
done < "$package/components.txt"
gh release upload $tag "$package/install.sh" "$here/Install-LSB.desktop" "$package/components.txt" --clobber
gh release edit $tag --prerelease --title "LSB for Steam Deck $version (preview)" --notes-file "$here/RELEASE.md"
# Keep what this version and the one before it consist of.
keep=$(printf '%s\n' "$old" "$(cat "$package/components.txt")" | awk 'NF==6{print $6}')
while read -r name; do
    case $name in
    *.tar.zst|*.tar.xz) grep -qxF "$name" <<< "$keep" || gh release delete-asset $tag "$name" --yes;;
    esac
done <<< "$there"
echo "Published $version"
