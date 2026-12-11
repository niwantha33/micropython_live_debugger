# RP2 RTA isolation — experimental candidate

Pico 2 W HIL-015 captured three of five target segments, with matching
function identity and 44,012 unrelated trace events. This does not prove
which specific frames were suppressed or lost. Source inspection shows a
global mute gate shared by both cores, one global segment state, and a
byte-wise 4096-byte ring that drops bytes when full.

Patch 0024 limits RP2 RTA to core 0 (the frozen pump owns core 1), leaves
legacy breakpoint and stepping gates unchanged, compares both code-state
and function identities, and reserves the timing transition before writing
its frames. A skipped transition increments the existing lost-byte counter.
This is a candidate, not proof of lossless tracing: legacy simultaneous
producers, CDC loss, cross-core start/stop synchronization, and scheduler
CPU attribution need independent qualification. RP2 secondary application
thread tracing is not supported by this candidate. Non-RP2 builds retain
their prior core/mute and ring admission behavior, except the function
identity comparison. Do not certify ESP32 using this patch.

Build through the existing frozen integration candidate CI. Inspect actual
ELF/build definitions to confirm the RP2 branch compiled; the host patch
transformation test is not C compile evidence. Use the generated Pico 2 W
UF2 artifact only with owner approval, backup, matching board and digest.
Run HIL-015 with the Studio loss-counter qualification, then the full
100-cycle physical regression and sustained tracing under normal load.
Require all target segments and zero loss; keep known limitations visible.
No publication or update of distribution pins is authorized by this PR.

## Integrated revision

Based on main 8b173170, preserving paused globals, step continuation and scope-step revision 1. Supersedes PR #15's older branch candidate. HIL evidence from the original firmware: 1/5 target calls, zero reported ring loss, fixture finished. The missing scope/step APIs on the previous candidate demonstrate why the integrated image must be built and tested together.
