#!/usr/bin/env bash
# Build ffmpeg and ffprobe for macOS arm64 from the FFmpeg 9.1 and dav1d 1.5.5
# sources and configuration used for the Windows package. Run on an Apple
# silicon Mac with Xcode in a new directory outside any checkout. Keep the
# directory for the source handoff and configure results.
set -euo pipefail
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=0 ZERO_AR_DATE=1
export MACOSX_DEPLOYMENT_TARGET=13.5
if [[ $# != 1 ]]; then echo "Usage: bash $0 NEW_BUILD_DIRECTORY" >&2; exit 2; fi
if [[ $(uname -s) != Darwin || $(uname -m) != arm64 ]]; then echo "Run this on an Apple silicon Mac." >&2; exit 2; fi
mkdir -- "$1"
cd -- "$1"
work=$PWD
cache=${MAC_FFMPEG_CACHE:-$work/downloads}
mkdir -p "$cache"
cache=$(cd "$cache" && pwd -P)
fetch() {
    local url=$1 digest=$2 name=${3:-${1##*/}} partial
    if [[ ! -f "$cache/$name" ]]; then
        partial=$(mktemp "$cache/.$name.XXXXXXXX")
        if ! curl --fail --location --retry 3 "$url" -o "$partial" ||
           ! printf '%s  %s\n' "$digest" "$partial" | shasum -a 256 --check; then
            rm -f "$partial"
            return 1
        fi
        mv "$partial" "$cache/$name"
    fi
    printf '%s  %s\n' "$digest" "$cache/$name" | shasum -a 256 --check
}
fetch https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz 1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433
fetch https://download.videolan.org/pub/videolan/dav1d/1.5.5/dav1d-1.5.5.tar.xz ca96b1d0ba3f01f55de7231d775892b64994ba061aaeeaaa4f662a390b3abf9e
# Host build tools. They run only during the build and are not part of the programs.
# Meson needs Python 3.10 or later, so they run in the app's pinned Python.
python=cpython-3.14.6+20260804-aarch64-apple-darwin-install_only.tar.gz
fetch "https://github.com/astral-sh/python-build-standalone/releases/download/20260804/${python/+/%2B}" a39d12dc9b2ce468e368f8a868e4eec0f8723e37935c1fadad7c4b8e07d3f74a "$python"
mkdir host-python
tar xzf "$cache/$python" -C host-python
wheels=()
while read -r digest url; do
    fetch "$url" "$digest"
    wheels+=("$cache/${url##*/}")
done <<'TOOLS'
930bc7542cbd9f57009e182fd014eba48cf1a0180a7b9006d2d32d8f168d8b02 https://files.pythonhosted.org/packages/57/99/36cd25f9598eef70db97577440a70a360af505f6f01c2338a18d1556079c/meson-1.12.1-py3-none-any.whl
fd82e26c0706ad4ab88e5fdd26f3fab0a987a90f810160f6c322e752c6af298b https://files.pythonhosted.org/packages/b5/b8/90a9518f2264637084d6199bc20c2f3fb97fefc4c474d277720150c3bd6d/ninja-1.13.2-py3-none-macosx_10_9_universal2.whl
47cbf6889d84297b9a4e1741ae016daa4e198f3ec8bab7ce74554cc50b77cce4 https://files.pythonhosted.org/packages/bf/67/fcd20a9e78fd6bba952e982a86e98e0240a95a216143eab389cbef045d43/pkgconf-3.0.7.post0-py3-none-macosx_11_0_arm64.whl
TOOLS
host-python/python/bin/python3 -m venv host
host/bin/python -m pip install --quiet --no-index --no-deps --disable-pip-version-check "${wheels[@]}"
tar xf "$cache/dav1d-1.5.5.tar.xz"
tar xf "$cache/ffmpeg-9.1.tar.xz"
export PATH="$work/host/bin:/usr/bin:/bin"
export CC=clang
jobs=${JOBS:-$(/usr/sbin/sysctl -n hw.ncpu)}
meson setup dav1d-build dav1d-1.5.5 \
    --buildtype release --default-library static --prefix /usr --libdir lib \
    --wrap-mode nofallback -Denable_tools=false -Denable_tests=false
ninja -C dav1d-build -j "$jobs"
DESTDIR="$work/stage" meson install -C dav1d-build
export PKG_CONFIG_SYSROOT_DIR="$work/stage"
export PKG_CONFIG_LIBDIR="$work/stage/usr/lib/pkgconfig"
unset PKG_CONFIG_PATH
cd ffmpeg-9.1
# The same component selection as scripts/build-store-ffmpeg.sh. macOS Secure
# Transport replaces Windows SChannel, so HTTPS uses the system trust settings.
./configure --arch=aarch64 --target-os=darwin --cc=clang \
    --extra-cflags=-mmacosx-version-min=$MACOSX_DEPLOYMENT_TARGET \
    --extra-ldflags=-mmacosx-version-min=$MACOSX_DEPLOYMENT_TARGET \
    --pkg-config=pkgconf --pkg-config-flags=--static \
    --disable-autodetect --disable-debug --disable-doc --disable-ffplay \
    --disable-avdevice --disable-everything --enable-libdav1d --enable-securetransport \
    --enable-decoder=h264,hevc,libdav1d,vp8,vp9,mpeg4,mpeg2video,mpeg1video,mjpeg,theora,flv \
    --enable-decoder=aac,aac_latm,ac3,eac3,alac,flac,opus,vorbis,mp3,mp2,pcm_s16le,pcm_s24le,pcm_f32le \
    --enable-encoder=wrapped_avframe,pcm_s16le,aac --enable-parsers --enable-bsfs \
    --enable-demuxer=mov,hls,mpegts,matroska,aac,ac3,eac3,mp3,ogg,flac,flv,mpegvideo,mpegps,wav,concat \
    --enable-muxer=mp4,mov,ipod,matroska,webm,mpegts,null,adts,ogg,opus,flac,mp3,wav \
    --enable-filter=aformat,aresample,format,scale,trim,atrim,null,anull \
    --enable-protocol=file,pipe,http,https,tcp,tls,crypto,data
make -j "$jobs" ffmpeg ffprobe
mkdir "$work/bin"
cp ffmpeg ffprobe "$work/bin/"
cd "$work/bin"
for program in ffmpeg ffprobe; do
    [[ $(lipo -archs "$program") == arm64 ]] || { echo "$program is not arm64-only" >&2; exit 1; }
    otool -L "$program"
done
shasum -a 256 ffmpeg ffprobe
shasum -a 256 --check <<'OUTPUTS'
c7f01bf05ed515feca3cbb73b6fb14ce2ca251b8d2598aec7f589b8a6af293e4  ffmpeg
07ab2d0139b3ddf11a7f9c72cfdfae867860b2461665c0a76b1fa3405a290a57  ffprobe
OUTPUTS
