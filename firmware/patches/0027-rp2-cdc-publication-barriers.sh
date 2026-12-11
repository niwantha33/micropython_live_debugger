#!/usr/bin/env bash
# 0027 — RP2 cross-core publication barriers for native and debug CDC rings.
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
        raise SystemExit("0027: expected unique anchor: " + old)
    s = s.replace(old, new, 1)

once("    dbg_ring[dbg_head] = b;\n    dbg_head = next;", """    #if defined(PICO_RP2040) || defined(PICO_RP2350)
    MP_DBG_BARRIER();
    #endif
    dbg_ring[dbg_head] = b;
    #if defined(PICO_RP2040) || defined(PICO_RP2350)
    MP_DBG_BARRIER();
    #endif
    dbg_head = next;""")
once("        tmp[i++] = dbg_ring[dbg_tail];\n        dbg_tail = (uint16_t)((dbg_tail + 1) % DBG_RING_SIZE);", """        #if defined(PICO_RP2040) || defined(PICO_RP2350)
        MP_DBG_BARRIER();
        #endif
        tmp[i++] = dbg_ring[dbg_tail];
        #if defined(PICO_RP2040) || defined(PICO_RP2350)
        MP_DBG_BARRIER();
        #endif
        dbg_tail = (uint16_t)((dbg_tail + 1) % DBG_RING_SIZE);""")
anchor = "static const mp_rom_map_elem_t dbg_module_globals_table[] = {"
once(anchor, """#if defined(PICO_RP2040) || defined(PICO_RP2350)
static mp_obj_t m_cdc_memory_barrier(void) {
    MP_DBG_BARRIER();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(m_cdc_memory_barrier_obj, m_cdc_memory_barrier);
#endif

""" + anchor + """
    #if defined(PICO_RP2040) || defined(PICO_RP2350)
    { MP_ROM_QSTR(MP_QSTR_cdc_memory_barrier), MP_ROM_PTR(&m_cdc_memory_barrier_obj) },
    #endif""")
p.write_text(s)
print("    0027 RP2 cross-core publication barriers applied")
PY
