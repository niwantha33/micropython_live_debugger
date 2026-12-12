# C3 native USB boot isolation

Diagnostic-only, not release firmware. Existing verified credit-2 candidate
returns zero friendly REPL bytes. The ROM bootloader and flash verification
work. Do not run shared qualification until an ordinary REPL works.

Both probes use the same pinned MicroPython and IDF 5.5.5, native USB REPL,
no UART REPL, an explicit HAL stdout guard based on the hardware selection,
and skip user boot.py/main.py without editing those files. The standard
frozen boot path is retained. The stock probe has no mux/debugger changes.
The debugger probe includes the existing full mux and debugger patches.
Startup breadcrumbs are best-effort (USB may not be open during boot).

On a backed-up dedicated board, flash and verify the stock probe at 0x0,
reset normally, then test the raw friendly prompt over native USB. Capture
the observed boot breadcrumbs and exact output. Repeat with the debugger
probe only after the stock probe passes. No erase_flash required. Do not
use these images as release firmware, and do not supply them to the full
HIL candidate-receipt gate.

- Both fail: examine common board/USB/IDF/boot path; cannot blame mux.
- Stock passes, debugger fails: debugger/HAL delta is implicated.
- Both pass: retained startup scripts and/or stdout guard are suspects;
  separate those variables on a subsequent test before declaring a fix.

The diagnostic bypass of user startup is intentional and must not be
promoted into production. Existing filesystem data should be backed up;
frozen boot still mounts/initializes storage as upstream normally does.
