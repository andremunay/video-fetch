#!/usr/bin/env bash
# Build on Ubuntu 26.04 x86_64 in a fresh Linux directory. Keep it for the
# source handoff, configure results, object dependencies and linker maps.
set -euo pipefail
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=0
if [[ $# != 1 ]]; then echo "Usage: bash $0 NEW_BUILD_DIRECTORY" >&2; exit 2; fi
mkdir -- "$1"
cd -- "$1"
work=$PWD
cache=${STORE_FFMPEG_CACHE:-$work/downloads}
mkdir -p "$cache" host
cache=$(realpath "$cache")
fetch() {
    local url=$1 digest=$2 name=${1##*/} partial
    if [[ ! -f "$cache/$name" ]]; then
        partial=$(mktemp "$cache/.$name.XXXXXXXX")
        if ! curl --fail --location --retry 3 "$url" -o "$partial" ||
           ! printf '%s  %s\n' "$digest" "$partial" | sha256sum --check; then
            rm -f "$partial"
            return 1
        fi
        mv "$partial" "$cache/$name"
    fi
    printf '%s  %s\n' "$digest" "$cache/$name" | sha256sum --check
}
llvm=llvm-mingw-20261202-ucrt-ubuntu-22.04-x86_64
fetch "https://github.com/mstorsjo/llvm-mingw/releases/download/20261202/$llvm.tar.xz" a6e2251b0e80035795726afe6b8f5be7c095826ff28434188ce18c4b82f0802b
fetch https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz 1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433
fetch https://download.videolan.org/pub/videolan/dav1d/1.5.5/dav1d-1.5.5.tar.xz ca96b1d0ba3f01f55de7231d775892b64994ba061aaeeaaa4f662a390b3abf9e
while read -r digest package; do
    fetch "https://snapshot.ubuntu.com/ubuntu/20261205T000000Z/pool/$package" "$digest"
    dpkg-deb -x "$cache/${package##*/}" host
done <<'PACKAGES'
a86f39d57a32b7c919c0ad721fc2f17ab533a42fda348c8d81a4eea1577a014f main/m/make-dfsg/make_4.4.1-3_amd64.deb
854f70286df0fa259e9e6c2c18cdfeb41276dc3afa4356f2a2605439baf31d5f universe/m/meson/meson_1.10.1-1ubuntu2_all.deb
a611d0d8f35d49e8c9f4b76ff6ef77fba2183ef1b46d0699431a848ba8d2cb46 universe/n/nasm/nasm_3.01-1_amd64.deb
533239a464183f041f7c979f899fd8419e31ac82366540e57902a255de78f156 universe/n/ninja-build/ninja-build_1.13.2-1_amd64.deb
9690471f395b6652f2cd8962334b9400e26a10daf4af7bf2f2c1a0325c193f0b main/p/pkgconf/pkgconf-bin_2.5.1-4_amd64.deb
353f622f6432a3d65bedd3c23e0af98c2c438650b497b355772a56a05ebf7dd0 main/p/pkgconf/libpkgconf7_2.5.1-4_amd64.deb
6a254be70caa3515b04e5b1abd048bc158ad6cd58a5c61a907d3deb744104dc1 universe/m/musl/musl-dev_1.2.5-3build1_amd64.deb
PACKAGES
tar xf "$cache/$llvm.tar.xz"
tar xf "$cache/dav1d-1.5.5.tar.xz"
tar xf "$cache/ffmpeg-9.1.tar.xz"
export PATH="$work/$llvm/bin:$work/host/usr/bin:/usr/bin:/bin"
export LD_LIBRARY_PATH="$work/host/usr/lib/x86_64-linux-gnu"
export PYTHONPATH="$work/host/usr/lib/python3/dist-packages"
jobs=${JOBS:-$(nproc)}
meson setup dav1d-build dav1d-1.5.5 \
    --cross-file dav1d-1.5.5/package/crossfiles/x86_64-w64-mingw32.meson \
    --buildtype release --default-library static --prefix /usr --libdir lib \
    --wrap-mode nofallback -Denable_tools=false -Denable_tests=false
ninja -C dav1d-build -j "$jobs"
DESTDIR="$work/stage" meson install -C dav1d-build
export PKG_CONFIG_SYSROOT_DIR="$work/stage"
export PKG_CONFIG_LIBDIR="$work/stage/usr/lib/pkgconfig"
unset PKG_CONFIG_PATH
cd ffmpeg-9.1
./configure --arch=x86_64 --target-os=mingw32 --enable-cross-compile \
    --cross-prefix=x86_64-w64-mingw32- --cc=x86_64-w64-mingw32-clang \
    --host-cc=clang-23 --host-cflags='--target=x86_64-linux-musl -nostdinc -isystem ../host/usr/include/x86_64-linux-musl' \
    --host-ld=ld.lld --host-ldflags='-m elf_x86_64 -static -L../host/usr/lib/x86_64-linux-musl ../host/usr/lib/x86_64-linux-musl/crt1.o' \
    --host-extralibs=-lc \
    --pkg-config=pkgconf --pkg-config-flags=--static --extra-ldflags=-static \
    --extra-ldexeflags=-Wl,--no-insert-timestamp,--Xlink=/lldmap \
    --disable-autodetect --disable-debug --disable-doc --disable-ffplay \
    --disable-avdevice --disable-everything --enable-libdav1d --enable-schannel \
    --enable-decoder=h264,hevc,libdav1d,vp8,vp9,mpeg4,mpeg2video,mpeg1video,mjpeg,theora,flv \
    --enable-decoder=aac,aac_latm,ac3,eac3,alac,flac,opus,vorbis,mp3,mp2,pcm_s16le,pcm_s24le,pcm_f32le \
    --enable-encoder=wrapped_avframe,pcm_s16le,aac --enable-parsers --enable-bsfs \
    --enable-demuxer=mov,hls,mpegts,matroska,aac,ac3,eac3,mp3,ogg,flac,flv,mpegvideo,mpegps,wav,concat \
    --enable-muxer=mp4,mov,ipod,matroska,webm,mpegts,null,adts,ogg,opus,flac,mp3,wav \
    --enable-filter=aformat,aresample,format,scale,trim,atrim,null,anull \
    --enable-protocol=file,pipe,http,https,tcp,tls,crypto,data
make -j "$jobs" ffmpeg.exe ffprobe.exe
mkdir "$work/bin"
cp ffmpeg.exe ffprobe.exe "$work/bin/"
cd "$work/bin"
sha256sum --check <<'OUTPUTS'
b040072ce9cf17735fa348661e2ca8ec7b21cc536e74c581976faf13839b21cd  ffmpeg.exe
8ffec3fd1e67ce3d98e0b70e882a2f7f549293b87fa932ed83c2ca2564ff782f  ffprobe.exe
OUTPUTS
