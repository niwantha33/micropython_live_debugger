#!/usr/bin/env bash
# 0026 — RP2 burst capacity candidate; retain protocol and loss accounting.
# RP2350: 32 KiB (+28 KiB); RP2040: 16 KiB (+12 KiB). Other targets retain 4 KiB.
# This absorbs finite producer bursts; it cannot guarantee arbitrary sustained
# throughput. No blocking or sleep in the VM hook.
set -euo pipefail
MPY_DIR="${MPY_DIR:-$HOME/micropython}"
export MPY_DIR
python3 - <<'PY'
import os
from pathlib import Path

p = Path(os.environ["MPY_DIR"]) / "py/moddbg.c"
s = p.read_text()

def once(old, new):
    global s
    if s.count(old) != 1:
        raise SystemExit("0026: expected unique anchor: " + old)
    s = s.replace(old, new, 1)

once("#define DBG_RING_SIZE 4096\n", """#if defined(PICO_RP2350) && PICO_RP2350
#define DBG_RING_SIZE 32768
#elif defined(PICO_RP2040) && PICO_RP2040
#define DBG_RING_SIZE 16384
#else
#define DBG_RING_SIZE 4096
#endif
// One byte is reserved to distinguish empty from full. Existing uint16_t
// indices and modulo arithmetic are valid for all ring sizes.
#if DBG_RING_SIZE > 65536
#error "Debugger ring exceeds uint16_t index range"
#endif
""")
once("static const void *rta_last_code_state = NULL;",
     """static const void *rta_last_code_state = NULL;
#if (defined(PICO_RP2350) && PICO_RP2350) || (defined(PICO_RP2040) && PICO_RP2040)
// Producer-side occupancy sampled at transition reservation, including
// reserved timing bytes if they fit. Concurrent draining can reduce actual
// occupancy; this is a reservation watermark, not an exact hardware peak.
static volatile uint32_t rta_ring_reservation_peak = 0;
#endif""")
once("            if (rta_ring_free() < timing_bytes) {",
     """            const size_t free_bytes = rta_ring_free();
            #if (defined(PICO_RP2350) && PICO_RP2350) || (defined(PICO_RP2040) && PICO_RP2040)
            const size_t occupied = DBG_RING_SIZE - 1 - free_bytes;
            const size_t reserved = occupied + (free_bytes >= timing_bytes ? timing_bytes : 0);
            if (reserved > rta_ring_reservation_peak) {
                rta_ring_reservation_peak = reserved;
            }
            #endif
            if (free_bytes < timing_bytes) {""")
once("    rta_name_used = 0;\n    rta_name_next = 0;\n    rta_last_code_state = NULL;",
     """    rta_name_used = 0;
    rta_name_next = 0;
    #if (defined(PICO_RP2350) && PICO_RP2350) || (defined(PICO_RP2040) && PICO_RP2040)
    rta_ring_reservation_peak = 0;
    #endif
    rta_last_code_state = NULL;""")
anchor = "static const mp_rom_map_elem_t dbg_module_globals_table[] = {"
once(anchor, """#if (defined(PICO_RP2350) && PICO_RP2350) || (defined(PICO_RP2040) && PICO_RP2040)
static mp_obj_t m_rta_ring_revision(void) {
    return MP_OBJ_NEW_SMALL_INT(1);
}
static MP_DEFINE_CONST_FUN_OBJ_0(m_rta_ring_revision_obj, m_rta_ring_revision);

static mp_obj_t m_rta_ring_capacity(void) {
    return mp_obj_new_int_from_uint(DBG_RING_SIZE - 1);
}
static MP_DEFINE_CONST_FUN_OBJ_0(m_rta_ring_capacity_obj, m_rta_ring_capacity);

static mp_obj_t m_rta_ring_reservation_peak(void) {
    return mp_obj_new_int_from_uint(rta_ring_reservation_peak);
}
static MP_DEFINE_CONST_FUN_OBJ_0(m_rta_ring_reservation_peak_obj, m_rta_ring_reservation_peak);
#endif

""" + anchor + """
    #if (defined(PICO_RP2350) && PICO_RP2350) || (defined(PICO_RP2040) && PICO_RP2040)
    { MP_ROM_QSTR(MP_QSTR_rta_ring_revision), MP_ROM_PTR(&m_rta_ring_revision_obj) },
    { MP_ROM_QSTR(MP_QSTR_rta_ring_capacity), MP_ROM_PTR(&m_rta_ring_capacity_obj) },
    { MP_ROM_QSTR(MP_QSTR_rta_ring_reservation_peak), MP_ROM_PTR(&m_rta_ring_reservation_peak_obj) },
    #endif""")

p.write_text(s)
print("    0026 RP2 burst capacity candidate applied")
PY
