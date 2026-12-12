# ESP32-C3 late startup, after stock boot.py and before main.py.
# GPIO4/5 are explicit development-candidate defaults; board-specific
# pinout must be checked. Never use UART0/REPL or USB Serial/JTAG as debug port.
import sys
try:
    from machine import UART
    from mpy_studio_c3_uart import DebugUART
    import mpy_studio_dbgref as dbgref
    import mpy_studio_trace_pump as pump
    dbgref.cdc = DebugUART(UART(1, baudrate=921600, tx=4, rx=5,
                               timeout=0, timeout_char=0, txbuf=2048, rxbuf=512))
    sys.modules["dbgref"] = dbgref
    sys.modules["trace_pump"] = pump
    pump.get_taskmap = lambda: "unsupported: ESP32-C3 Task Map"
    pump.get_tasks = lambda: "unsupported: ESP32-C3 scheduler introspection"
    pump.start()
except Exception as exc:
    sys.print_exception(exc)
