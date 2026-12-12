# C3-USB-02B / ESP32-SERIAL-02B — native HAL transport smoke candidate

Separate builds: ESP32_GENERIC_C3 native USB Serial/JTAG only (UART0 REPL
disabled in this candidate), and ESP32_GENERIC UART0 only. Existing debugger
builds, including the C3 UART1 fallback, are not altered. This workflow builds
stock MicroPython plus the mux HAL, not the live debugger engine/pump.

At hardware boot ordinary REPL works unchanged. There is no automatic
activation, scanning for magic bytes, or Python pump reading physical stdin.
Explicitly arm from an idle main-thread REPL on a dedicated test board:
send a normal Python command which prints an agreed raw entry marker then
calls mps_serial_mux.arm(nonce), with a fresh 16-byte nonce. Wait for marker
and send the encoded HELLO promptly (within 2 seconds). The device echoes
HELLO on control channel sequence 0; all subsequent REPL output is framed.
Do not send ordinary raw text after activation. Host sends PING within
the 3-second lease. Control responses echo the request. Logical REPL input
is a bounded 1024-byte queue; debugger input is 512 bytes and available via
read_debug(n <= 112), write_debug(data) for a future pump. Control-C is
translated only on validated logical REPL input if the interpreter enables
its interrupt character. C3 and UART0 ISR keep the stock physical RX ring.

Native task-context service under the VM GIL is invoked by REPL read/poll,
delay paths and explicit module state/read/write calls. No ISR parses
frames or runs Python. TX under GIL is serialized while mux-owned;
USB Serial/JTAG partial acceptance is reported rather than silently claiming
success. Acceptance into the UART/USB FIFO is not host receipt.

**Recovery limitation:** CLOSE, corrupt frame, overflow, lease timeout or
soft reset latch the session closed/faulted. Physical bytes are discarded,
not interpreted as Python. Hardware reset restores ordinary REPL; no
automatic reset or raw fallback in this smoke candidate. Use no other
threads, dupterm, ESP-IDF log output or active user program while arming.
Unframed ROM/IDF output and raw writes by unrelated code are not yet
arbitrated; full production isolation, VM/pump servicing, debugger pause
cleanup, credit/ACK data flow and host transport are next gates. No claim
of live RTA, sustained throughput, or physical validation yet.
