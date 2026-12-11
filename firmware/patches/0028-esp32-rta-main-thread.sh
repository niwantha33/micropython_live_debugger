#!/usr/bin/env bash
# ESP32-S3/C3 candidate: main Python thread only; USB callback suppression;
# preserve the qualified RP2 source paths exactly.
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
        raise SystemExit("0028: expected unique anchor " + old)
    return text.replace(old, new, 1)

header = once(header, "#else\n#define MP_DBG_RTA_ALLOWED() (!mp_dbg_muted)",
    """#elif defined(ESP_PLATFORM) && (CONFIG_IDF_TARGET_ESP32S3 || CONFIG_IDF_TARGET_ESP32C3)
#include "py/mpstate.h"
#include "py/mpthread.h"
extern volatile uint32_t mp_dbg_rta_esp_usb_depth;
#define MP_DBG_RTA_ALLOWED() (mp_thread_is_main_thread() && mp_dbg_rta_esp_usb_depth == 0)
#else
#define MP_DBG_RTA_ALLOWED() (!mp_dbg_muted)""")
source = once(source, "volatile uint8_t mp_dbg_rta_enabled = 0;",
    """volatile uint8_t mp_dbg_rta_enabled = 0;
#if defined(ESP_PLATFORM) && (CONFIG_IDF_TARGET_ESP32S3 || CONFIG_IDF_TARGET_ESP32C3)
volatile uint32_t mp_dbg_rta_esp_usb_depth = 0;
#endif""")
# Keep RP2350 unchanged; ESP32-specific static memory budgets.
source = once(source, "#define DBG_RING_SIZE 32768\n#else",
    """#define DBG_RING_SIZE 32768
#elif defined(ESP_PLATFORM) && CONFIG_IDF_TARGET_ESP32S3
#define DBG_RING_SIZE 32768
#elif defined(ESP_PLATFORM) && CONFIG_IDF_TARGET_ESP32C3
#define DBG_RING_SIZE 16384
#else""")
# Extend complete transition reservation and native ring telemetry to ESP targets.
source = source.replace("#if defined(PICO_RP2350) && PICO_RP2350",
    "#if (defined(PICO_RP2350) && PICO_RP2350) || (defined(ESP_PLATFORM) && (CONFIG_IDF_TARGET_ESP32S3 || CONFIG_IDF_TARGET_ESP32C3))")
# The reservation guards and publication barriers in 0024/0027 apply on ESP too.
source = source.replace("#if defined(PICO_RP2040) || defined(PICO_RP2350)",
    "#if defined(PICO_RP2040) || defined(PICO_RP2350) || (defined(ESP_PLATFORM) && (CONFIG_IDF_TARGET_ESP32S3 || CONFIG_IDF_TARGET_ESP32C3))")
# The existing RP2 transport revision API will now be compiled on ESP;
# depth counters there are zero; the ESP callback suppression is independent.
usb = once(usb, "    nlr_buf_t nlr;\n    if (nlr_push(&nlr) == 0) {",
    """    #if defined(ESP_PLATFORM) && CONFIG_IDF_TARGET_ESP32S3
    const bool rta_esp_main = mp_thread_is_main_thread();
    if (rta_esp_main) {
        ++mp_dbg_rta_esp_usb_depth;
    }
    #endif
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {""") if usb.count("    nlr_buf_t nlr;\n    if (nlr_push(&nlr) == 0) {") == 1 else usb
# Restrict edits to the callback dispatch (other NLR blocks must not change).
start = usb.index("static mp_obj_t usbd_callback_function_n(")
end = usb.index("\n}", start) + 2
part = usb[start:end]
if "rta_esp_main" not in part:
    part = once(part, "    nlr_buf_t nlr;", """    #if defined(ESP_PLATFORM) && CONFIG_IDF_TARGET_ESP32S3
    const bool rta_esp_main = mp_thread_is_main_thread();
    if (rta_esp_main) {
        ++mp_dbg_rta_esp_usb_depth;
    }
    #endif
    nlr_buf_t nlr;""")
leave = """        #if defined(ESP_PLATFORM) && CONFIG_IDF_TARGET_ESP32S3
        if (rta_esp_main) {
            --mp_dbg_rta_esp_usb_depth;
        }
        #endif
"""
part = once(part, "        return ret;", leave + "        return ret;")
part = once(part, "        usbd_pend_exception(MP_OBJ_FROM_PTR(nlr.ret_val));",
            leave + "        usbd_pend_exception(MP_OBJ_FROM_PTR(nlr.ret_val));")
usb = usb[:start] + part + usb[end:]
usb = once(usb, '#if defined(PICO_RP2040) || defined(PICO_RP2350)\n#include "py/moddbg.h"',
    '#if defined(PICO_RP2040) || defined(PICO_RP2350) || (defined(ESP_PLATFORM) && CONFIG_IDF_TARGET_ESP32S3)\n#include "py/moddbg.h"')
h.write_text(header)
c.write_text(source)
u.write_text(usb)
print("0028 ESP32 main-thread RTA candidate applied")
PY
