# C3-USB-01 / ESP32-SERIAL-01: shared serial protocol foundation

Status: wire codec candidate only. No live serial mux is enabled.

Targets:
- ESP32-C3 built-in USB Serial/JTAG.
- Original ESP32 via board USB-to-UART bridge (UART0).
- S3 native debug CDC and RP2 dual CDC are unaffected.
- Keep C3 dedicated UART1 firmware as a fallback.

Wire v1: FLAG 0x7e, escaped body, FLAG. Escape 0x00..0x1f, 0x7d, 0x7e, 0x7f
using 0x7d then byte XOR 0x20. Body: version(1), channel(1), sequence LE16,
payload length LE16, payload (0..112 bytes), CRC16-CCITT-FALSE LE16 over
header+payload. Channels 0 control, 1 REPL/files, 2 debugger, 3 RTA.
Maximum wire length 242 bytes; fits within the nominal upstream 260-byte
stdin ring only when empty. Does not replace flow control. CRC is integrity,
not authentication. Sequence wrap and credit semantics not implemented.

Upstream C3 serial/JTAG and ESP32 UART0 share stdin_ringbuf; interrupt chars
are intercepted before REPL. A Python pump must not compete for stdin with
the interpreter. Next native integration must own routing before REPL,
serialize physical TX, preserve raw REPL by default, negotiate explicit
session entry, prevent raw output injection, and recover on host loss or
reset. Never silently enter framed mode at boot. The host must own one
serial handle and demultiplex to existing REPL/debug paths; no competing
pyserial process. Flow control, per-channel sequence checks and physical
qualification are release gates, not implemented by this codec.

UART0 at 115200 8N1 offers at most 11520 wire bytes/s before framing overhead;
lossless high-rate RTA needs a higher verified baud or explicitly bounded
workload. No arbitrary lossless throughput claim.
