# ESP32-S3 and ESP32-C3 RTA integrity candidates (2026-12-11)

**Development candidates only.** Pico 2 W QA-04 passed on its separately
archived firmware. That result is not ESP32 qualification.

| Board | Normal REPL/upload | Dedicated debugger |
|---|---|---|
| ESP32-S3 | USB-Serial/JTAG connector | Native USB CDC connector |
| ESP32-C3 | Stock USB Serial/JTAG or board UART0 REPL | UART1 via external 3.3 V USB-TTL adapter |

S3 uses the stable SPSC transmit queue, bounded drain, complete-write handling
and separate transport byte counters. C3 does not have a programmable USB
device peripheral like the S3. Its development candidate uses UART1 at
921600 baud, 8N1, with TX GPIO4 and RX GPIO5. Check the exact board schematic
and ensure those pins are free before use; these are candidate defaults, not
a universal board pinout. Cross TX to RX, RX to TX, connect common GND, and
use **3.3 V logic**, not RS-232 or 5 V. Power the board normally; do not
connect the adapter's VCC. UART has no USB-DTR disconnect notification,
so use a dedicated idle board and turn RTA off before unplugging the adapter.

The candidate isolates RTA to the main Python thread (not a full FreeRTOS
scheduler trace), reserves complete timing transitions and records transport
revision 2 byte-conservation evidence. S3 uses a 32 KiB native trace ring;
C3 uses 16 KiB. These static RAM budgets and sustained throughput must be
measured separately. Neither board is physically qualified by a build.

### ESP32-S3 PSRAM variants

Choose the artifact matching the module's actual PSRAM wiring, not just its
USB VID/PID. The default upstream S3 build uses Quad PSRAM; the
`SPIRAM_OCT` board variant enables Octal PSRAM. Use the Octal candidate for
the reported S3 with embedded 8 MiB PSRAM and Quad initialization failure.
Both images use the same native debugger, RTA and transport code. Build
verification checks the generated sdkconfig; each artifact has its own
filename, sdkconfig, SHA-256 and VERSION.txt with PSRAM mode and variant.
No runtime autodetection or universal binary is claimed.

Flash the S3 combined image at offset 0x0 using only the UART connector
(after backing up files and verifying the chip and firmware SHA-256).
On boot require successful PSRAM initialization, then check `gc.mem_free()`
and `esp32.idf_heap_info(esp32.HEAP_DATA)`. Hardware checks must establish
the actual external RAM capacity and mode; a successful compile or REPL
does not establish this. Reconnect the native debugger USB only after
normal boot. Repeat full QA-08, including the previously failing paused
call-stack and GC tests. Both variants remain UNVALIDATED until tested.

Use the board-specific artifact and its VERSION.txt. Check the chip before
flashing; never flash an S3 image on a C3 or erase an existing filesystem
without a backup. Use the build's partition/flash metadata and board
documentation for flashing offsets. Keep the stock REPL independent.

With the companion Studio qualification changes, use the actual COM ports:

```powershell
npm run qualify:hardware -- --port COM11 --board esp32s3 --confirm-dedicated-board --cycles 100 --files --debug-port COM13 --confirm-separate-debug-adapter --debug-execution --rta-stress
npm run qualify:hardware -- --port <REPL_COM> --board esp32c3 --confirm-dedicated-board --cycles 100 --files --debug-port <UART_ADAPTER_COM> --confirm-separate-debug-adapter --debug-execution --rta-stress
```

The S3 COM numbers are historical examples, not current detection; replace
all placeholders with actual enumerated ports. C3 debug baud defaults to
921600 for this test. The host bridge can also use MPS_DEBUG_BAUD=921600;
normal REPL baud remains unchanged. Full VS Code GUI configuration and
hardware stress, watchdog/reset recovery and at least 30-second RTA endurance
must still be validated on each target. No stable image is replaced.

---

## Historical S3 checkpoint (before transport revision 2)

# ESP32-S3 debugger hardware-test layout

For the current hardware-validation phase use the two ESP32-S3 USB interfaces
for separate jobs:

```text
USB-Serial/JTAG connector  -> MicroPython REPL + file upload
Native USB connector       -> MicroPython Studio debugger + RTA
```

This is intentional for the current test. Do not use the native debugger COM
port for MIP, raw REPL, or project file upload.

## Why

Hardware testing proved that the USB-Serial/JTAG path is reliable for the
MicroPython REPL and file transfer, while the native USB debugger CDC is already
working for breakpoint set/clear/continue and RTA control.

Keeping those paths separate also reduces USB traffic while the ESP32-specific
RTA watchdog issue is validated.

## Boot sequence

The debugger code is frozen into the firmware.

Before TinyUSB starts, `mpy_studio_boot` creates one native CDC interface for
the debugger. The normal REPL remains on USB-Serial/JTAG.

After `mp_usbd_init()`, `mpy_studio_start.py` starts the frozen
`trace_pump` thread.

This two-phase startup avoids starting the debugger thread while USB is still
being initialised.

## What to connect

Connect both board USB connectors during the current test:

1. **Serial/JTAG USB** — use this in MicroPython Studio as the project/device
   port for upload and Shell.
2. **Native USB** — select this only from **Start Debug -> Connect only**.

Windows COM numbers can change. Identify the Serial/JTAG port by the normal
MicroPython `>>>` prompt.

## Do not install usb-device-cdc

The required `usb-device` and `usb-device-cdc` packages are frozen into the
test firmware.

Do not run MIP installation for `usb-device-cdc` on either port.

## First debugger test

Use a small program and test in this order:

1. upload through Serial/JTAG,
2. run the program,
3. Connect only to the native debugger COM,
4. set one breakpoint,
5. hit the breakpoint,
6. inspect locals,
7. continue,
8. remove the breakpoint.

Only then test RTA.

## RTA test

The ESP32 test firmware uses bounded native-CDC buffering and shorter pump
bursts to avoid long IRQ-off buffer compaction under RTA traffic.

Start with a 30-second test:

1. RTA On,
2. let the program run,
3. do not press Refresh Names repeatedly,
4. RTA Off,
5. confirm there is no watchdog reset.

## Task Map

The RP2 Task Map implementation uses RP2040/RP2350-specific memory offsets.
It remains disabled on ESP32-S3 until a separate implementation is validated.


## Hardware-validation checkpoint — 2026-10-08 (FROZEN FOR TESTING)

**Historical hardware checkpoint. The current candidate remains in PR #4; the shared native scope/step corrections require fresh S3 qualification before merge or publication.**
Last verified CI candidate: `e36296ad62ebaac1e94a368711ea5ea7abcb596e`;
workflow [37687220777](https://github.com/niwantha33/micropython_live_debugger/actions/runs/37687220777)
completed successfully and uploaded artifact `debug-firmware-esp32s3-test`.
An earlier run [37682501856](https://github.com/niwantha33/micropython_live_debugger/actions/runs/37682501856) was cancelled; compilation alone never proves device stability.

Observed on the ESP32-S3 test board (not a full acceptance or 30-second stress test):

- USB-Serial/JTAG port (shown as COM11): normal project execution and MicroPython `os.uname()` response;
  firmware reports ESP32-S3, MicroPython `1.30.0-preview`, upstream `a129b2fba1`.
- Native debug USB port (shown as COM13): Studio debugger connected.
- `set_bp main:hello:10 rel=5` returned `bp 0 @ main.hello:5 ip=19 fun=1070307040`.
  A `BP_HIT` was received and Continue/Locals/Globals/Call Stack were invoked.
  The stack reply was `[(1070307040, 19), (1070289424, 4017)]`.
- RTA captured 1,056 events across 12 function identifiers in a 3.17-second trace,
  and `RTA Off` received the `RTA trace disabled` reply.

**Still outstanding:** verify a full 30-second RTA On/Off run without CPU1 Interrupt WDT,
USB disconnect or COM-port reset; verify breakpoint removal/step variants and local values
on this exact candidate; verify firmware build identity on-device independently.
Keep the physical Serial port reliable. Never install `usb-device-cdc` with MIP
for this firmware: it is frozen. Do not upload the Pico debugger's `boot.py` or
`trace_pump.py` to the ESP32.

### How to interpret RTA time

`Observed VM % = function exclusive interval time / sum of all measured exclusive interval time × 100`.
Function *Total* in the existing viewer is **inclusive** time, while the percentage is
calculated from **exclusive** time; neither is FreeRTOS CPU utilization.
The current RTA firmware timestamps MicroPython execution-context transitions,
so blocked/sleeping/native time is not separately classified. For example,
the observed `0x3fcb4310` ~98.7% is an unresolved function identifier, **not** proof
of 98.7% ESP32 CPU usage. Function-name resolution and a distinct true scheduler
CPU/idle metric are future improvements; avoid claiming to measure them already.

### Pico coexistence policy

Keep the stable Pico/RP2 debugger and its published UF2s unchanged while a separate
`feature/pico-frozen-debugger-v1` candidate implements frozen, self-starting
Pico debugger helpers. The Studio host's candidate "Connect only" experience
is developed separately on `feature/frozen-debugger-connect-only`.
No firmware from these test branches is automatically released.

## Scope/step candidate qualification

The shared native core now includes paused-user globals, next-opcode stepping and `dbg.scope_step_revision()` (revision 1). The ESP32-specific frozen pump rejects internal or oversized global scope replies without truncation. Preserve the 256-byte CDC buffers and bounded drain bursts. Validate both physical interfaces, breakpoint, locals, globals, actual variable change during stepping, Continue, RTA and reattachment. The 30-second RTA watchdog test remains mandatory. No Pico qualification substitutes for this test.


### S3 high-rate RTA candidate (ESP-RTA-02)

The observed 32 KiB ring reached a 32,752-byte reservation watermark and lost
7,744 bytes. Six CDC callback errors also occurred. The candidate increases
the S3 static native ring to 64 KiB (65,535 usable), and its Python TX queue
to 8 KiB. Both Quad and Octal configurations are built and the linked ring
size is checked. C3 and RP2 native capacities are unchanged. The S3 pump
drains up to sixteen 512-byte chunks per pass, reserves command capacity,
and yields without an additional fixed delay after a full productive pass.
The existing 512-byte native read cap and application sleep semantics are
unchanged. Only the pump submits TX after completion; callback exceptions
remain counted, with details available via `dbgref.cdc.tx_error_snapshot()`.
No test thresholds are relaxed. Check actual byte conservation, zero loss
and zero errors at 1 ms and sustained 5 ms workload rates before promotion.
A larger finite buffer does not prove sustainable throughput or WCET.
