# Native serial session engine — C3-USB-02A / ESP32-SERIAL-02A

This portable C99 engine is the task-context routing boundary for both
C3 USB Serial/JTAG and classic ESP32 UART0. It intentionally has no ISR,
FreeRTOS, Python heap or serial dependencies. It is not linked into the
existing firmware yet.

- RAW is default. An explicit idle-REPL transition must call arm with a fresh
  16-byte nonce; never scan ordinary REPL data for a trigger.
- First valid frame must be channel 0, sequence 0, HELLO (1) plus nonce.
  Nonce correlates a session, not authentication. Host must await an ACK from
  the future port adapter before transmitting data.
- Per-channel sequences start at zero, wrap at 65536, and must be exact.
  Control PING (2) renews the lease; CLOSE (3) requests clean shutdown.
  Valid data frames also renew the lease. Host-originated RTA is forbidden.
- ARM expires after 2 seconds; active lease after 3 seconds. Corruption,
  missing/duplicate sequence, invalid direction, oversized frame and queue
  refusal latch FAULT. Neither CLOSE nor FAULT replays remaining bytes to
  raw REPL. Adapter must stop RTA, release any paused VM, flush/discard
  framed input and reset routing only at a safe boundary.
- Delivery callback must be atomic whole-frame admission and may not
  re-enter this state machine. Credit/ACK protocol and physical TX arbiter
  are not provided; queue refusal is fail-closed, not a throughput solution.
- Tests compile native C against the Python codec, compare exact wire bytes,
  check fragmented entry, CRC, replay/gap, timeout wrap, backpressure and
  bounded recovery. Existing C3 UART1 and qualified S3/RP2 are untouched.

Next: actual ESP32 port binding, including raw UART/USB ownership, logical
REPL queue, Ctrl+C translation, stdout framing, reset cleanup and serialized
TX; then matching Studio host manager and physical qualification.
