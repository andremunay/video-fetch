#!/usr/bin/env bash
# Write Video-Fetch-<version>-arm64-media-tools-sources.zip, the corresponding source of the Mac
# app's ffmpeg and ffprobe, from a finished scripts/build-macos-ffmpeg.sh directory.
#
#   bash scripts/stage-macos-sources.sh FFMPEG_BUILD_DIRECTORY OUTPUT_DIRECTORY
#
# The source archives come from FFMPEG_BUILD_DIRECTORY/downloads, or from MAC_FFMPEG_CACHE when the
# build used a shared cache. Each must match packaging/macos/sources/<release>/media-tools.tsv.
set -euo pipefail
export LC_ALL=C
[[ $# -eq 2 ]] || { echo "Usage: bash $0 FFMPEG_BUILD_DIRECTORY OUTPUT_DIRECTORY" >&2; exit 2; }
repo=$(cd "$(dirname "$0")/.." && pwd -P)
build=$(cd "$1" && pwd -P)
mkdir -p "$2"
output=$(cd "$2" && pwd -P)
cache=${MAC_FFMPEG_CACHE:-$build/downloads}
release=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleVersion' "$repo/packaging/macos/Info.plist")-arm64
list="packaging/macos/sources/$release/media-tools.tsv"
archive="$output/Video-Fetch-$release-media-tools-sources.zip"
[[ ! -e $archive ]] || { echo "$archive already exists" >&2; exit 1; }

# Build records from a different build are refused: the programs must be the release's.
check() { printf '%s  %s\n' "$1" "$2" | shasum -a 256 --check --status || { echo "$2 does not match the release" >&2; exit 1; }; }
check c7f01bf05ed515feca3cbb73b6fb14ce2ca251b8d2598aec7f589b8a6af293e4 "$build/bin/ffmpeg"
check 07ab2d0139b3ddf11a7f9c72cfdfae867860b2461665c0a76b1fa3405a290a57 "$build/bin/ffprobe"

stage=$(mktemp -d "$output/.sources.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/sources"
while IFS=$'\t' read -r digest name url; do
    [[ $digest == sha256 ]] && continue
    check "$digest" "$cache/$name"
    cp "$cache/$name" "$stage/sources/$name"
done < "$repo/$list"
# The inventory and every file it links to, as in the app's Notices (NOTICE_FILES in packaging/macos/stage.py).
for path in docs/macos-dependencies.md docs/macos-build.md docs/ffmpeg-macos-configuration.txt \
        scripts/build-macos-ffmpeg.sh packaging/macos/inputs.tsv packaging/macos/notices/LICENSE.zstd.txt \
        "$list" "packaging/macos/sources/$release/SOURCE.txt" LICENSE; do
    mkdir -p "$stage/$(dirname "$path")"
    cp "$repo/$path" "$stage/$path"
done
# What the build configured and compiled: FFmpeg's and dav1d's configuration headers and the
# compiler's dependency file for each FFmpeg object, with the build directory shown as $BUILD.
records="$stage/build-records"
mkdir -p "$records/ffmpeg-9.1" "$records/dav1d-build"
cp "$build/ffmpeg-9.1/config.h" "$build/ffmpeg-9.1/config_components.h" "$records/ffmpeg-9.1/"
cp "$build/dav1d-build/config.h" "$records/dav1d-build/"
(cd "$build/ffmpeg-9.1" && find . -name '*.d' -type f | sort) | while read -r path; do
    mkdir -p "$records/ffmpeg-9.1/$(dirname "$path")"
    sed "s|$build|\$BUILD|g" "$build/ffmpeg-9.1/$path" > "$records/ffmpeg-9.1/$path"
done
(cd "$stage" && find . -type f | sed 's|^\./||' | sort | zip -X -q "$archive" -@)
echo "$(basename "$archive") $(stat -f %z "$archive") bytes"
(cd "$output" && shasum -a 256 "$(basename "$archive")")
