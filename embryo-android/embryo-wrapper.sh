#!/system/bin/sh
# Embryo launcher for Android: exec the aarch64 glibc engine through the bundled
# glibc loader (ld-linux-aarch64.so.2).
#
# EmbryoBridge.smali calls: qemu-x86_64 -L <sysroot> <engine> and drives the
# Gomocup pbrain protocol over stdin/stdout. It sends "RECTSTART 15,19" because
# the GameVH caro board is 15 columns x 19 rows, but Rapfi only supports square
# boards, so this wrapper rewrites the start line to "START 19": the engine
# plays on a 19x19 board and the game only ever uses the first 15 columns.
D=${0%/*}
chmod 700 "$D/lib64/ld-linux-x86-64.so.2" 2>/dev/null
sed 's/^RECTSTART [0-9][0-9]*,[0-9][0-9]*$/START 19/' | \
  exec "$D/lib64/ld-linux-x86-64.so.2" --library-path "$D/lib64:$D/lib/x86_64-linux-gnu:$D/usr/lib/x86_64-linux-gnu" "$D/pbrain-embryo.x86_64"
