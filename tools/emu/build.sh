#!/bin/sh
# usage: build.sh m0plus|m33 out-dir song-files...
# environment: STRESS=1 for the worst case; RATE=HZ for the output rate (default 22050, give run.py the same --rate); CHANNELS=2 for stereo rendering; EXTRA=flags for the compiler
set -e
cpu=$1; out=$2; shift 2
here=$(cd "$(dirname "$0")" && pwd)
root=$here/../..
mkdir -p "$out"
songs=$(printf '%s;' "$@")
cmake -DOUT="$out/songs.c" "-DSONGS=${songs%;}" -P "$root/firmware/pico/embed.cmake"
case $cpu in
m0plus) arch="-mcpu=cortex-m0plus" ;;
m33)    arch="-mcpu=cortex-m33" ;;
*) echo "cpu must be m0plus or m33" >&2; exit 2 ;;
esac
def=; [ -n "$STRESS" ] && def=-DSTRESS
[ -n "$RATE" ] && def="$def -DRATE=$RATE"
[ -n "$CHANNELS" ] && def="$def -DCHANNELS=$CHANNELS"
arm-none-eabi-gcc $arch -mthumb -O2 -ffreestanding -fno-builtin-memcpy -fno-builtin-memset \
    -ffunction-sections -fdata-sections $def $EXTRA -Wall -Wextra -std=gnu11 \
    -I"$root/include" -I"$root/firmware/pico" \
    "$root"/src/mss.c "$root"/src/engine.c "$root"/src/smf.c "$root"/src/smaf.c \
    "$root"/src/tables.c "$root"/src/drum.c "$root"/src/profile_default.c "$root"/src/gm_bank.c "$root"/src/embedded.c "$root"/src/voice.c "$root"/src/pcm.c "$root"/src/tone.c "$root"/src/profile.c "$here"/harness.c "$out/songs.c" \
    -nostdlib -T "$here/link.ld" -Wl,--gc-sections -Wl,-Map="$out/map.txt" -o "$out/harness.elf" -lgcc
arm-none-eabi-objcopy -O binary -j .text "$out/harness.elf" "$out/flash.bin"
arm-none-eabi-nm -n "$out/harness.elf" > "$out/symbols.txt"
arm-none-eabi-size "$out/harness.elf"
