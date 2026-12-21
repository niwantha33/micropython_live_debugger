#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
MPY_DIR="$(realpath "${1:?Pass an isolated clean MicroPython checkout}")"
python3 "$HERE/apply.py" "$MPY_DIR"
make -C "$MPY_DIR/mpy-cross" -j2
make -C "$MPY_DIR/ports/qemu" BOARD=MPS2_AN385 BUILD=build-mps-source-debug \
    FROZEN_MANIFEST="$MPY_DIR/ports/qemu/mps_source_debug/manifest.py" \
    MICROPY_HEAP_SIZE=524288 MICROPY_STACK_SIZE=32768 -j2
ELF="$MPY_DIR/ports/qemu/build-mps-source-debug/firmware.elf"
test -s "$ELF"
arm-none-eabi-nm "$ELF" | grep -w 'mp_prof_instr_tick' >/dev/null
strings "$ELF" | grep -F 'mps_qemu_debug' >/dev/null
echo "QFW-01 candidate build and native line trace symbol: PASS"
sha256sum "$ELF"
