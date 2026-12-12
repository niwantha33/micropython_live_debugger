"""Bind native debugger only in isolated C3/classic ESP32 mux builds."""
import argparse
from pathlib import Path
import shutil
from install_port import replace

def install(root, target):
    port = root / "ports/esp32"
    c = root / "py/moddbg.c"
    h = root / "py/moddbg.h"
    if target == "esp32":
        for p in (c, h):
            s = p.read_text()
            old = "CONFIG_IDF_TARGET_ESP32S3 || CONFIG_IDF_TARGET_ESP32C3"
            if old not in s:
                raise SystemExit(f"missing ESP32 RTA guard in {p}")
            s = s.replace(old, old + " || CONFIG_IDF_TARGET_ESP32")
            if p == c:
                old_ring = "#elif defined(ESP_PLATFORM) && CONFIG_IDF_TARGET_ESP32C3"
                if s.count(old_ring) != 1:
                    raise SystemExit("missing C3 ring selector")
                s = s.replace(old_ring, "#elif defined(ESP_PLATFORM) && (CONFIG_IDF_TARGET_ESP32C3 || CONFIG_IDF_TARGET_ESP32)")
            p.write_text(s)
    replace(c, '#include "py/moddbg.h"\n',
            '#include "py/moddbg.h"\n#include "mps_mux_port.h"\n#include "py/mpthread.h"\n')
    replace(c, "void mp_dbg_hook(const byte *ip, const mp_code_state_t *code_state) {",
            "void mp_dbg_hook(const byte *ip, const mp_code_state_t *code_state) {\n"
            "    if (!mps_mux_port_debug_active || !mp_thread_is_main_thread()) return;")
    anchor = "static const mp_rom_map_elem_t dbg_module_globals_table[] = {"
    replace(c, anchor, """/* Terminal cleanup, GIL-held; no allocation or I/O. */
void mps_mux_dbg_abort(void);
void mps_mux_dbg_abort(void) {
    mp_dbg_trace_enabled = 0;
    mp_dbg_rta_enabled = 0;
    mp_dbg_target_fun_bc = NULL;
    rta_last_code_state = NULL;
    rta_last_fun_bc = NULL;
    rta_names_enabled = 0;
    mp_dbg_stepping = 0;
    mp_dbg_stepping_in = 0;
    mp_dbg_stepping_in_pending = 0;
    mp_dbg_stepping_out = 0;
    step_out_from = NULL;
    for (int i = 0; i < MAX_BPS; ++i) bp_table[i].active = 0;
    mp_dbg_bp_count = 0;
    paused_code_state = NULL;
    paused_fun_bc = NULL;
    paused_shadow_top = 0;
    shadow_top = 0;
    dbg_tail = dbg_head;
    MP_DBG_BARRIER();
    mp_dbg_paused = 0;
    MP_DBG_BARRIER();
}
""" + anchor)
    replace(port / "mps_mux_port.c", '#include "mps_mux_port.h"\n',
            '#define MPS_MUX_WITH_DEBUGGER 1\n#include "mps_mux_port.h"\n')
    vm = root / "py/vm.c"
    # The host mpy-cross compiler also builds py/vm.c. Never require ESP32
    # headers or symbols in that compiler.
    replace(vm, '#include "py/runtime.h"\n',
            '#include "py/runtime.h"\n#if defined(ESP_PLATFORM)\n#include "mps_mux_port.h"\n#endif\n')
    replace(vm, "                    MP_THREAD_GIL_EXIT();\n                    MP_THREAD_GIL_ENTER();",
            "                    #if defined(ESP_PLATFORM)\n"
            "                    mps_mux_port_service();\n"
            "                    #endif\n"
            "                    MP_THREAD_GIL_EXIT();\n                    MP_THREAD_GIL_ENTER();")
    board = port / "boards" / ("ESP32_GENERIC_C3" if target == "esp32c3" else "ESP32_GENERIC")
    frozen = board / "debugger_frozen"
    frozen.mkdir()
    source = Path(__file__).resolve().parents[1] / "frozen"
    for name in ("mpy_studio_dbgref.py", "mpy_studio_trace_pump.py",
                 "mpy_studio_mux_debug.py", "mpy_studio_mux_start.py"):
        shutil.copyfile(source / name, frozen / name)
    (board / "manifest_debugger.py").write_text(
        'include("$(PORT_DIR)/boards/manifest.py")\nfreeze("debugger_frozen")\n')
    pump = frozen / "mpy_studio_trace_pump.py"
    replace(pump, "    while _running:\n        # CDCInterface",
            "    while _running:\n        if cdc.terminal():\n"
            "            break\n        # CDCInterface")
    replace(pump, "        while len(cmd_buf) >= 3 and cmd_buf[0] == 0xAA:",
            "        while cdc.is_open() and len(cmd_buf) >= 3 and cmd_buf[0] == 0xAA:")
    # Limit each RTA burst to two wire frames. Control is serviced before
    # every native frame and debugger commands run between drain bursts.
    replace(pump, "    drain_limit = 16 if trace_room is not None else 8",
            "    drain_limit = 2")
    replace(pump, "    chunk_size = 512 if trace_room is not None else 256",
            "    chunk_size = 112")
    # A frame already being processed might have yielded the GIL during an
    # import or evaluation. Re-clear native debugger state after pump exit.
    replace(pump, "\n\ndef start():", "\n    _running = False\n\n\ndef start():")
    # Host imports the frozen start module only after HELLO. No boot hook.

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--target", choices=("esp32c3", "esp32"), required=True)
    args = p.parse_args()
    install(args.root, args.target)
