"""No automatic activation; start only after explicit validated HELLO."""
import sys
import mps_serial_mux
from mpy_studio_mux_debug import DebugMux
import mpy_studio_dbgref as dbgref
import mpy_studio_trace_pump as pump

dbgref.cdc = DebugMux(mps_serial_mux)
sys.modules["dbgref"] = dbgref
sys.modules["trace_pump"] = pump
pump.get_taskmap = lambda: "unsupported: ESP32 shared serial Task Map"
pump.get_tasks = lambda: "unsupported: ESP32 shared serial scheduler introspection"

_original_pump = pump._pump

def _guarded_pump():
    try:
        _original_pump()
    finally:
        mps_serial_mux.abort()
        pump._running = False

pump._pump = _guarded_pump

def start():
    if not dbgref.cdc.is_open():
        raise RuntimeError("shared serial session is not active")
    pump.start()
