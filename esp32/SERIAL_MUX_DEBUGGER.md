# C3-USB-02C — shared serial live debugger candidate

Isolated native C3 USB Serial/JTAG and classic ESP32 UART0 firmware.
No changes to the existing S3, Pico or dedicated C3 UART1 debugger images.
Builds use the pinned MicroPython and native debugger patches; classic ESP32
gets the same 16 KiB native RTA ring, transition reservation and main-thread
RTA restrictions as C3. All VM debugger hooks are gated to the main thread
and an active session. Poll at VM GIL yield as well as HAL delay/read points.

Normal boot is raw. Arm at an idle REPL with
`import mps_serial_mux; mps_serial_mux.arm(nonce)`, where nonce is a
fresh 16-byte bytes object. Firmware emits MPS-MUX-ARMED only after taking
RX ownership; send HELLO then await the echoed nonce. Start heartbeat and
use framed logical REPL channel 1 to execute
`import mpy_studio_mux_start; mpy_studio_mux_start.start()`.
All v5 debugger protocol bytes, including RTA events, replies and breakpoint
hits, are in channel 2, in FIFO order; channel 3 remains reserved. This avoids
inventing a cross-channel ordering guarantee. No auto start or helper upload.

CLOSE, lease timeout, corrupted frames, native queue overflow, write failure
or pump exit clear native trace/step flags, breakpoints and paused state.
No stale physical bytes are replayed as Python. Hardware reset is still
required to restore raw REPL after activation. Native FIFO admission counters
are not physical completion; do not use the existing separate-port revision-2
HIL test against this candidate. No credit protocol, complete TX receipt,
log isolation, multi-thread app qualification or safe raw fallback yet.
The standard ESP32 115200 UART0 rate limits lossless tracing.
Host single-port manager, backpressure, exact conservation tests and physical
qualification remain mandatory before release. 
