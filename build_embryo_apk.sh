#!/usr/bin/env bash
# Rebuild GameVH_AutoCaro with a native aarch64 pbrain engine.
#
# The original patched APK bundled qemu-x86_64 plus a 42MB x86_64 engine and an
# x86_64 glibc sysroot; qemu cannot start under Android's bionic linker and
# would be far too slow anyway. The "aarch64 pbrain-embryo" floating around was
# actually a wrapper execing qemu-x86_64-static with hardcoded host paths, so
# it never worked either. This script bundles a REAL aarch64 engine (Rapfi,
# built separately) with the same asset names EmbryoBridge expects:
#   - pbrain-embryo.x86_64  -> aarch64 engine binary
#   - qemu-x86_64           -> /system/bin/sh wrapper that rewrites
#                              "RECTSTART w,h" to "START 19" (Rapfi is square
#                              only; the game uses the first 15 of 19 rows)
#                              and execs the engine through the bundled
#                              aarch64 glibc loader
#   - sysroot/**            -> aarch64 glibc (ld-linux, libc, libm, libgcc
#                              and optionally libstdc++)
#
# Usage: build_embryo_apk.sh [src.apk] [out.apk]
# Env:
#   ENGINE_BIN  aarch64 pbrain engine binary   (default embryo-engine/pbrain-embryo)
#   EXTRA_LIB   extra shared lib copied into every sysroot dir (e.g. libstdc++.so.6)
# Requires: java, apktool jar at ./apktool.jar, apksigner (ANDROID_HOME build-tools).
set -euo pipefail

SRC="${1:-GameVH_AutoCaro_v2.apk}"
OUT="${2:-GameVH_AutoCaro_v4_rapfi_arm64.apk}"
HERE="$(cd "$(dirname "$0")" && pwd)"
ENGINE_BIN="${ENGINE_BIN:-$HERE/embryo-engine/pbrain-embryo}"
EXTRA_LIB="${EXTRA_LIB:-}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "[1/4] decode $SRC"
java -jar "$HERE/apktool.jar" d -f --no-res -o "$WORK/apk" "$SRC" >/dev/null

E="$WORK/apk/assets/embryo"
echo "[2/4] swap embryo assets to native aarch64 engine"
mkdir -p "$E/sysroot/lib64" "$E/sysroot/lib/x86_64-linux-gnu" "$E/sysroot/usr/lib/x86_64-linux-gnu"
cp "$ENGINE_BIN" "$E/pbrain-embryo.x86_64"
cp "$HERE/embryo-android/embryo-wrapper.sh" "$E/qemu-x86_64"
for d in sysroot/lib64 sysroot/lib/x86_64-linux-gnu sysroot/usr/lib/x86_64-linux-gnu; do
  cp "$HERE/embryo-engine/glibc/ld-linux-aarch64.so.1" "$E/$d/ld-linux-x86-64.so.2"
  cp "$HERE/embryo-engine/glibc/libc.so.6"             "$E/$d/libc.so.6"
  cp "$HERE/embryo-engine/glibc/libm.so.6"             "$E/$d/libm.so.6"
  cp "$HERE/embryo-engine/glibc/libgcc_s.so.1"         "$E/$d/libgcc_s.so.1"
  if [ -n "$EXTRA_LIB" ]; then
    cp "$EXTRA_LIB" "$E/$d/libstdc++.so.6"
  fi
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
