#!/usr/bin/env bash
# Build AnalG3N's s2_sdr_daemon for the N3 (aarch64, freestanding, static) with the zig toolchain in the
# project venv (pip install ziglang), then apply the N3 0900 /tmp path rewrite (tools/patch_tmp_paths.py).
#
# Matches AnalG3N/sdr/build.sh except:
#  - zig/clang 22 instead of NDK clang 19; "-z noseparate-code" dropped (zig's lld rejects it).
#  - cvbs_line.c is compiled with +fullfp16 for the whole file: newer arm_neon.h needs the feature on the
#    translation unit, not just on the target("fullfp16,neon") functions. Those functions are still only
#    called when the CPU reports ASIMDHP (cpu_has_fp16), so the binary stays safe on a plain A53.
#
# Output: build/s2_sdr_daemon (path-patched, ready to push). Usage: tools/build_daemon.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/AnalG3N/sdr"
OUT="$ROOT/build"
PY="$ROOT/venv/Scripts/python"
[ -x "$PY" ] || PY="$ROOT/venv/bin/python"
ZCC="$PY -m ziglang cc -target aarch64-linux-musl"
COMMON="-mno-outline-atomics -O3 -Wall -Wextra -fno-stack-protector -ffreestanding -fno-builtin -nostdlib"
mkdir -p "$OUT"
cd "$SRC"
$ZCC -mcpu=cortex_a53+fullfp16 $COMMON -c cvbs/cvbs_line.c -o "$OUT/cvbs_line.o"
$ZCC -mcpu=cortex_a53 $COMMON -static -s -Wl,--build-id=none -Wl,-z,max-page-size=4096 \
    -o "$OUT/s2_sdr_daemon" s2_sdr_daemon.c cvbs/cvbs.c cvbs/cvbs_sync.c cvbs/cvbs_field.c "$OUT/cvbs_line.o"
rm -f "$OUT/s2_sdr_daemon.orig"
"$PY" "$ROOT/tools/patch_tmp_paths.py" "$OUT/s2_sdr_daemon"
echo "built $OUT/s2_sdr_daemon ($(wc -c < "$OUT/s2_sdr_daemon") bytes)"
