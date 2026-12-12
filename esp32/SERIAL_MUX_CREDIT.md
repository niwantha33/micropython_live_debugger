# C3-USB-04 credit revision 2 (wire framing remains v1)

Marker MPS-MUX-CREDIT2 distinguishes incompatible flow-control mode.
HELLO echo followed by CREDIT(4,channel,delta LE16) for REPL 1024 and debug
512. Host initially grants receive space per channel; no device payload
without credits. Each host data frame is acknowledged by ACK(5,channel,
sequence LE16) after whole-frame admission. Control requests are echoed.
One host frame outstanding globally protects the physical 260-byte ring.
Credits return only when logical payload consumed, batched at 112 bytes or
empty queue. Duplicate/invalid sequence and exceeded credit fault the session.
Device services control before every bounded outbound frame; RTA drains at
most 2 x 112 per pass and only with credit beyond 256 reserved for replies.
No reordering of existing protocol-v5 bytes on debug channel. Credit wait
is bounded; starvation/failure invalidates evidence, not a silent drop.
Payload admission counters are not hardware completion. Exact host receipt
and native loss counters must be tested together. UART0 115200 cannot carry
arbitrary high-rate RTA; no workload reduction is counted as full qualification.
Raw recovery still requires hardware reset. Existing separate transports
unchanged. 
