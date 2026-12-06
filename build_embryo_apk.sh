#!/usr/bin/env bash
# Rebuild GameVH_AutoCaro with the native aarch64 embryo engine.
#
# Replaces the broken assets/embryo bundle (qemu-x86_64 + 42MB x86_64 engine +
# x86_64 glibc sysroot) with:
#   - pbrain-embryo.x86_64  -> aarch64 glibc build (embryo-engine/pbrain-embryo)
#   - qemu-x86_64           -> /system/bin/sh wrapper that execs the engine
#                              through the bundled aarch64 glibc loader
#   - sysroot/**            -> aarch64 glibc (ld-linux, libc, libm, libgcc)
#
# File names are kept identical to the old bundle so the existing
# com.autobot.EmbryoBridge smali (extraction list, existence checks, launch
# command) needs zero changes.
#
# Usage: build_embryo_apk.sh [src.apk] [out.apk]
# Requires: java, apktool jar at ./apktool.jar, ANDROID_HOME build-tools (apksigner).
set -euo pipefail

SRC="${1:-GameVH_AutoCaro_v2.apk}"
OUT="${2:-GameVH_AutoCaro_v3_embryo_arm64.apk}"
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "[1/4] decode $SRC"
java -jar "$HERE/apktool.jar" d -f --no-res -o "$WORK/apk" "$SRC" >/dev/null

E="$WORK/apk/assets/embryo"
echo "[2/4] swap embryo assets to aarch64"
cp "$HERE/embryo-engine/pbrain-embryo" "$E/pbrain-embryo.x86_64"
cp "$HERE/embryo-android/embryo-wrapper.sh" "$E/qemu-x86_64"
for d in sysroot/lib64 sysroot/lib/x86_64-linux-gnu sysroot/usr/lib/x86_64-linux-gnu; do
  cp "$HERE/embryo-engine/glibc/ld-linux-aarch64.so.1" "$E/$d/ld-linux-x86-64.so.2"
  cp "$HERE/embryo-engine/glibc/libc.so.6"             "$E/$d/libc.so.6"
  cp "$HERE/embryo-engine/glibc/libm.so.6"             "$E/$d/libm.so.6"
  cp "$HERE/embryo-engine/glibc/libgcc_s.so.1"         "$E/$d/libgcc_s.so.1"
done

echo "[3/4] rebuild"
java -jar "$HERE/apktool.jar" b -f -o "$WORK/unsigned.apk" "$WORK/apk" >/dev/null

echo "[4/4] sign"
KS="$WORK/debug.keystore"
keytool -genkeypair -keystore "$KS" -alias androiddebugkey -storepass android \
  -key-pass pass:android -dname "CN=Android Debug,O=Android,C=US" \
  -keyalg RSA -keysize 2048 -validity 10000 >/dev/null 2>&1
BT="$(ls -d "${ANDROID_HOME:-/usr/lib/android-sdk}/build-tools/"* | sort -V | tail -1)"
"$BT/apksigner" sign --ks "$KS" --ks-pass pass:android --key-pass pass:android \
  --out "$OUT" "$WORK/unsigned.apk"

echo "APK: $OUT"
