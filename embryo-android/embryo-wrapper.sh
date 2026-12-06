#!/system/bin/sh
# Embryo launcher for Android: exec the aarch64 glibc engine through the bundled
# glibc loader (ld-linux-aarch64.so.1). Replaces the old qemu-x86_64 bundle, which
# cannot start on Android's bionic linker and would be far too slow anyway.
#
# EmbryoBridge.smali calls: qemu-x86_64 -L <sysroot> <engine>
# The -L <sysroot> <engine> args are intentionally dropped: the engine takes no
# CLI args, all protocol traffic goes over stdin/stdout (pbrain).
D=${0%/*}
chmod 700 "$D/lib64/ld-linux-x86-64.so.2" 2>/dev/null
exec "$D/lib64/ld-linux-x86-64.so.2" --library-path "$D/lib64:$D/lib/x86_64-linux-gnu:$D/usr/lib/x86_64-linux-gnu" "$D/pbrain-embryo.x86_64"
