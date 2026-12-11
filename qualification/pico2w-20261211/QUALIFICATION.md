# Pico 2 W / RP2350 — QA-04 hardware checkpoint (2026-12-11)

**Scope:** one Raspberry Pi Pico 2 W, RP2350; Windows REPL COM7 and debug COM5.
The supplied physical test report has 32/32 checks passing, including 100
COM suspend/resume cycles and all seven RTA stress windows. No other board
or production release is approved by this record.

## Candidate provenance

- Firmware source candidate: `38552fcc38bef790249eea64eca23f354c9cc783` (PR #19).
- Upstream MicroPython: `a129b2fba1a3348088c94d0462eef16d20874dea`.
- Candidate build: https://github.com/niwantha33/micropython_live_debugger/actions/runs/48766558093
- Pico 2 W artifact ID: `16513818531`; artifact ZIP SHA-256:
  `97496c58533bd5b51f06065de2b60ac6c1ad0a6cec46ac8712d8733c51ce0059`.
- Studio report commit: `5bce6608e19617f1c43a6abeaec8436e6207fb4f` (dirty working tree).
- Supplied report SHA-256: `14d432209c709680c51132cb74b0e9ab6eea236abcdbb181be9fe87522c84df2`.
- Runtime observed scope/step revision 1, native RTA transport revision 1,
  ring revision 1 and CDC/pump transport revision 2. Ring usable capacity 32767 bytes.

| Window | Iterations | Target frames | CDC/host bytes | Peak ring reservation bytes |
|---|---:|---:|---:|---:|
| Nested | 100 | 602 | 8986 | 264 |
| Exceptions | 100 | 602 | 8986 | 264 |
| Burst | 64 | 386 | 5818 | 3628 |
| High rate | 1000 | 6002 | 88186 | 440 |
| Sustained 1 | 1000 | 6002 | 88186 | 88 |
| Sustained 2 | 1000 | 6002 | 88186 | 88 |
| Sustained 3 | 1000 | 6002 | 88186 | 176 |
| Total | 4264 | 25598 | 376534 | — |

All seven windows reported zero native loss, pump trace/reply drops, CDC
submission/callback/transfer errors and host decoder discards. All 376534
CDC accepted bytes equalled USB completions, host received and decoded bytes.
There were also 8549 non-target timing events. This is exclusive VM segment
measurement, not CPU utilization or WCET.

**Provenance limitation:** the hardware report does not contain the SHA-256
of the actually flashed UF2; the archived candidate matches the observed
revision fields and the candidate build specified for the test, not a
cryptographically proven flash identity. Confirm the original downloaded
UF2 SHA-256 against the archived VERSION.txt for exact binary qualification.
The supplied report is retained by the owner, not published here. The
sustained windows are separate and do not establish indefinite endurance.
No changes to the published firmware catalog are authorized by this record.

The archived binary, original VERSION.txt, ELF and receipt are to be copied
from the original artifact by the archive workflow; no rebuild is equivalent.
