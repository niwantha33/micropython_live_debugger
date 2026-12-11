#!/usr/bin/env bash
# 0024 — RP2 RTA isolation candidate. The frozen debugger owns core 1.
# Restrict RTA to core 0; legacy opcode tracing and debugger controls retain
# their existing mute semantics. ESP32 and other ports retain their old RTA gate.
set -euo pipefail
MPY_DIR="${MPY_DIR:-$HOME/micropython}"
export MPY_DIR
python3 - <<'PY'
import os
from pathlib import Path

root = Path(os.environ["MPY_DIR"]) / "py"
h = root / "moddbg.h"
c = root / "moddbg.c"
header, source = h.read_text(), c.read_text()

def once(text, old, new):
    if text.count(old) != 1:
        raise SystemExit("0024: expected unique anchor: " + old)
    return text.replace(old, new, 1)

header = once(header, "extern volatile uint8_t mp_dbg_rta_enabled;",
              """extern volatile uint8_t mp_dbg_rta_enabled;

// RP2 uses core 1 for the frozen debugger pump. A global mute flag
// cannot distinguish its I/O from application execution on core 0.
#if defined(PICO_RP2040) || defined(PICO_RP2350)
#include "pico/multicore.h"
#define MP_DBG_RTA_ALLOWED() (get_core_num() == 0)
#else
#define MP_DBG_RTA_ALLOWED() (!mp_dbg_muted)
#endif""")
header = once(header, "(mp_dbg_rta_enabled && !mp_dbg_muted)",
              "(mp_dbg_rta_enabled && MP_DBG_RTA_ALLOWED())")
source = once(source, "if (mp_dbg_rta_enabled && !mp_dbg_muted\n",
              "if (mp_dbg_rta_enabled && MP_DBG_RTA_ALLOWED()\n")
# A recycled code-state address can represent a different function.
source = once(source, "if (cur_code_state != rta_last_code_state) {",
              "if (cur_code_state != rta_last_code_state || cur_fun_bc != rta_last_fun_bc) {")
# Reserve complete timing transitions before writing bytes. In the RP2
# candidate the application core is the sole RTA producer. Other legacy
# producers are unchanged; simultaneous legacy opcode trace is out of scope.
# A missed transition still invalidates timing evidence; count it, do not
# silently convert the remaining trace into a lossless measurement.
source = once(source,
              "            uint32_t now_us = (uint32_t)mp_hal_ticks_us();",
              """            #if defined(PICO_RP2040) || defined(PICO_RP2350)
            const size_t timing_bytes = (rta_last_code_state != NULL && rta_last_fun_bc != NULL) ? 22 : 11;
            if (rta_ring_free() < timing_bytes) {
                dbg_lost += timing_bytes;
                // Preserve the last emitted state, not a partially emitted transition.
                // Keep breakpoint/step processing active below this RTA block.
            } else {
            #endif
            uint32_t now_us = (uint32_t)mp_hal_ticks_us();""")
source = once(source, "            rta_last_fun_bc = cur_fun_bc;\n",
              """            rta_last_fun_bc = cur_fun_bc;
            #if defined(PICO_RP2040) || defined(PICO_RP2350)
            }
            #endif
""")
h.write_text(header)
c.write_text(source)
print("    0024 RP2 RTA core isolation candidate applied")
PY
