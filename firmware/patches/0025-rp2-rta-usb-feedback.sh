#!/usr/bin/env bash
# 0025 — keep RP2 USB transport callbacks out of the RTA producer.
# TinyUSB schedules its Python runtime callbacks on the main (application)
# core even when the CDC writer lives on core 1. Tracing those callbacks
# produces traffic in response to traffic and can saturate the trace ring.
# Suppress the whole callback stack, not user code globally or breakpoint hooks.
set -euo pipefail
MPY_DIR="${MPY_DIR:-$HOME/micropython}"
export MPY_DIR
python3 - <<'PY'
import os
from pathlib import Path

root = Path(os.environ["MPY_DIR"])
h = root / "py/moddbg.h"
c = root / "py/moddbg.c"
u = root / "shared/tinyusb/mp_usbd_runtime.c"
header, source, usb = h.read_text(), c.read_text(), u.read_text()

def once(text, old, new):
    if text.count(old) != 1:
        raise SystemExit("0025: expected unique anchor: " + old)
    return text.replace(old, new, 1)

header = once(header,
    "#define MP_DBG_RTA_ALLOWED() (get_core_num() == 0)",
    """// Only core 0 changes this depth; core 1 is already excluded.
extern volatile uint32_t mp_dbg_rta_usb_depth;
extern volatile uint32_t mp_dbg_rta_usb_callbacks;
#define MP_DBG_RTA_ALLOWED() (get_core_num() == 0 && mp_dbg_rta_usb_depth == 0)""")
source = once(source, "volatile uint8_t mp_dbg_rta_enabled = 0;",
    """volatile uint8_t mp_dbg_rta_enabled = 0;
#if defined(PICO_RP2040) || defined(PICO_RP2350)
volatile uint32_t mp_dbg_rta_usb_depth = 0;
volatile uint32_t mp_dbg_rta_usb_callbacks = 0;
#endif""")

# The suppression boundary is the actual native->Python callback dispatch,
# including all nested Python helpers and both normal and NLR exception exits.
usb = once(usb, "#if MICROPY_HW_ENABLE_USB_RUNTIME_DEVICE",
    """#if MICROPY_HW_ENABLE_USB_RUNTIME_DEVICE

#if defined(PICO_RP2040) || defined(PICO_RP2350)
#include "py/moddbg.h"
#endif""")
usb = once(usb,
    "static mp_obj_t usbd_callback_function_n(mp_obj_t fun, size_t n_args, const mp_obj_t *args) {\n    nlr_buf_t nlr;",
    """static mp_obj_t usbd_callback_function_n(mp_obj_t fun, size_t n_args, const mp_obj_t *args) {
    #if defined(PICO_RP2040) || defined(PICO_RP2350)
    const bool rta_main_core = get_core_num() == 0;
    if (rta_main_core) {
        ++mp_dbg_rta_usb_depth;
        if (mp_dbg_rta_enabled) {
            ++mp_dbg_rta_usb_callbacks;
        }
    }
    #endif
    nlr_buf_t nlr;""")
leave = """        #if defined(PICO_RP2040) || defined(PICO_RP2350)
        if (rta_main_core) {
            --mp_dbg_rta_usb_depth;
        }
        #endif
"""
usb = once(usb, "        nlr_pop();\n        return ret;",
    "        nlr_pop();\n" + leave + "        return ret;")
usb = once(usb, "        usbd_pend_exception(MP_OBJ_FROM_PTR(nlr.ret_val));",
    leave + "        usbd_pend_exception(MP_OBJ_FROM_PTR(nlr.ret_val));")

# Runtime identity and monotonic evidence; do not reset or mask ring losses.
anchor = "static const mp_rom_map_elem_t dbg_module_globals_table[] = {"
source = once(source, anchor,
    """#if defined(PICO_RP2040) || defined(PICO_RP2350)
static mp_obj_t m_rta_transport_revision(void) {
    return MP_OBJ_NEW_SMALL_INT(1);
}
static MP_DEFINE_CONST_FUN_OBJ_0(m_rta_transport_revision_obj, m_rta_transport_revision);

static mp_obj_t m_rta_usb_callbacks(void) {
    return mp_obj_new_int_from_uint(mp_dbg_rta_usb_callbacks);
}
static MP_DEFINE_CONST_FUN_OBJ_0(m_rta_usb_callbacks_obj, m_rta_usb_callbacks);
#endif

""" + anchor + """
    #if defined(PICO_RP2040) || defined(PICO_RP2350)
    { MP_ROM_QSTR(MP_QSTR_rta_transport_revision), MP_ROM_PTR(&m_rta_transport_revision_obj) },
    { MP_ROM_QSTR(MP_QSTR_rta_usb_callbacks), MP_ROM_PTR(&m_rta_usb_callbacks_obj) },
    #endif""")

h.write_text(header)
c.write_text(source)
u.write_text(usb)
print("    0025 RP2 USB RTA feedback guard applied")
PY
