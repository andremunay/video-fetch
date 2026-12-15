#!/usr/bin/env bash
# Build Video Fetch.app and its .dmg for Apple silicon from the pinned inputs in
# packaging/macos. Run from a clean checkout on an Apple silicon Mac with Xcode.
#
#   bash scripts/build-macos-app.sh --media-directory DIR --output NEW_DIR \
#       [--input-cache DIR] [--identity "Developer ID Application: ..." [--notary-profile NAME]]
#
# --media-directory holds ffmpeg and ffprobe from scripts/build-macos-ffmpeg.sh.
# Without --identity the app is signed ad hoc for local testing only. With
# --notary-profile the app and the .dmg are notarized and stapled.
set -euo pipefail
export LC_ALL=C
usage() { echo "Usage: bash $0 --media-directory DIR --output NEW_DIR [--input-cache DIR] [--identity NAME [--notary-profile PROFILE]]" >&2; exit 2; }
media= output= cache= identity=- profile=
while [[ $# -gt 0 ]]; do
    case $1 in
        --media-directory) media=$2; shift 2 ;;
        --output) output=$2; shift 2 ;;
        --input-cache) cache=$2; shift 2 ;;
        --identity) identity=$2; shift 2 ;;
        --notary-profile) profile=$2; shift 2 ;;
        *) usage ;;
    esac
done
[[ -n $media && -n $output ]] || usage
[[ -z $profile || $identity != - ]] || { echo "Notarization needs a Developer ID --identity." >&2; exit 2; }
if [[ $(uname -s) != Darwin || $(uname -m) != arm64 ]]; then echo "Run this on an Apple silicon Mac." >&2; exit 2; fi
repo=$(cd "$(dirname "$0")/.." && pwd -P)
media=$(cd "$media" && pwd -P)
mkdir -- "$output"
output=$(cd "$output" && pwd -P)
cache=${cache:-$output/inputs}
mkdir -p "$cache"
cache=$(cd "$cache" && pwd -P)
echo "Checkout $(git -C "$repo" rev-parse HEAD)$(git -C "$repo" diff --quiet HEAD -- || echo ' (modified)')"

fetch() {
    local url=$1 digest=$2 name=$3 partial
    if [[ ! -f "$cache/$name" ]]; then
        partial=$(mktemp "$cache/.download.XXXXXXXX")
        if ! curl --fail --location --retry 3 --silent --show-error "$url" -o "$partial" ||
           ! printf '%s  %s\n' "$digest" "$partial" | shasum -a 256 --check --status; then
            rm -f "$partial"
            echo "Could not download a verified $name" >&2
            return 1
        fi
        mv "$partial" "$cache/$name"
    fi
    printf '%s  %s\n' "$digest" "$cache/$name" | shasum -a 256 --check
}
while IFS=$'\t' read -r name role digest url; do
    [[ $name == name ]] || fetch "$url" "$digest" "$name"
done < "$repo/packaging/macos/inputs.tsv"

# Stage with the pinned Python itself, so the bundle never depends on a system Python.
mkdir "$output/build-python"
tar xzf "$cache/cpython-3.14.11+20261211-aarch64-apple-darwin-install_only.tar.gz" -C "$output/build-python"
py="$output/build-python/python/bin/python3"
"$py" -I -B "$repo/packaging/macos/stage.py" "$cache" "$media" "$output" "$identity"

app="$output/Video Fetch.app"
version=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleVersion' "$app/Contents/Info.plist")
zip="$output/Video-Fetch-$version-macOS-arm64.zip"
dmg="$output/Video-Fetch-$version-macOS-arm64.dmg"

notarize() {
    local file=$1 log=$2 result id status
    result=$(xcrun notarytool submit "$file" --keychain-profile "$profile" --wait --output-format json)
    echo "$result"
    id=$("$py" -I -c 'import json, sys; print(json.loads(sys.argv[1])["id"])' "$result")
    status=$("$py" -I -c 'import json, sys; print(json.loads(sys.argv[1])["status"])' "$result")
    xcrun notarytool log "$id" --keychain-profile "$profile" "$log"
    cat "$log"
    [[ $status == Accepted ]] || { echo "Notarization of $(basename "$file") ended with status $status" >&2; return 1; }
    "$py" -I -c 'import json, sys
log = json.load(open(sys.argv[1]))
if log.get("issues"): sys.exit("The notarization log lists issues")' "$log"
}

ditto -c -k --sequesterRsrc --keepParent "$app" "$zip"
if [[ -n $profile ]]; then
    notarize "$zip" "$output/notarization-app.json"
    xcrun stapler staple "$app"
    xcrun stapler validate "$app"
    rm "$zip"
    ditto -c -k --sequesterRsrc --keepParent "$app" "$zip"
fi

image="$output/dmg"
mkdir "$image"
ditto "$app" "$image/Video Fetch.app"
ln -s /Applications "$image/Applications"
hdiutil create -volname "Video Fetch" -srcfolder "$image" -fs HFS+ -format UDZO -ov "$dmg"
rm -rf "$image"
if [[ $identity != - ]]; then
    codesign --force --sign "$identity" --timestamp "$dmg"
fi
if [[ -n $profile ]]; then
    notarize "$dmg" "$output/notarization-dmg.json"
    xcrun stapler staple "$dmg"
    xcrun stapler validate "$dmg"
fi

echo "== Verification"
codesign --verify --deep --strict --verbose=2 "$app"
codesign --display --verbose=2 "$app" 2>&1 | grep -E '^(Identifier|Format|Authority|TeamIdentifier|Timestamp|Runtime Version|CodeDirectory)'
if [[ -n $profile ]]; then
    # A notarized release must pass Gatekeeper's assessment.
    spctl --assess --type execute -vv "$app"
    spctl -a -t open --context context:primary-signature -vv "$dmg"
elif [[ $identity != - ]]; then
    # Signed but not notarized: Gatekeeper rejects it, so its report is advisory.
    spctl --assess --type execute -vv "$app" || echo "Gatekeeper assessment failed (advisory without --notary-profile)"
    spctl -a -t open --context context:primary-signature -vv "$dmg" || echo "Gatekeeper assessment failed (advisory without --notary-profile)"
fi
echo "Bundle identifier $(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$app/Contents/Info.plist")"
echo "Version $(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$app/Contents/Info.plist") ($version)"
echo "Minimum macOS $(/usr/libexec/PlistBuddy -c 'Print :LSMinimumSystemVersion' "$app/Contents/Info.plist")"
echo "App size $(du -sk "$app" | cut -f1) KiB"
for file in "$zip" "$dmg"; do
    echo "$(basename "$file") $(stat -f %z "$file") bytes"
done
(cd "$output" && shasum -a 256 "$(basename "$zip")" "$(basename "$dmg")") | tee "$output/SHA256SUMS.txt"
rm -rf "$output/build-python"
