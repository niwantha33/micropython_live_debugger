# MicroPython Studio — Native Debugger Source

This is the firmware engineering repository for MicroPython Studio. It contains changes to the MicroPython virtual machine and board-side debugger transport. It is not a separate end-user IDE or the official firmware download location.

## Where to go

| Repository | Responsibility |
| --- | --- |
| [MicroPython Studio](https://github.com/niwantha33/micropython-studio) | VS Code extension, REPL, file transfers, debugger UI, runtime analysis and qualification |
| **This repository** | Native VM patches, board-specific debugger integration, firmware candidate builds |
| [MicroPython Studio debugger firmware](https://github.com/niwantha33/micropython_live_dbg_firmware) | Official board-specific firmware downloads, pinned releases and weekly test candidates |

For installation and normal debugging, start with the Studio repository and download firmware for your exact board from the firmware distribution repository. Do not flash historical UF2 files checked into this source tree or use development artifacts as approved releases.

## Firmware architecture

The native debugger adds a bytecode dispatch hook to the upstream MicroPython VM and a built-in `dbg` module for breakpoints, stepping, paused state inspection and trace events. A board-side pump bridges the native debugger to a board-specific transport. Studio's host bridge consumes that protocol. The ESP32-C3 shared-serial candidate multiplexes REPL, files and debugger traffic over native USB Serial/JTAG.

The frozen RP2 candidate keeps CDC0 for REPL and file transfers and CDC1 for debugging. ESP32-S3 uses separate Serial/JTAG and native USB connections. These board integrations are development candidates; compilation and hardware qualification are distinct.

## Source and build status

| Source | Purpose |
| --- | --- |
| `main` | Default native patch history; not automatically the approved distributed firmware |
| [RP2 integrated candidate PR #13](https://github.com/niwantha33/micropython_live_debugger/pull/13) | Frozen RP2 integration, paused globals and stepping corrections; includes the earlier #12 work |
| [ESP32-C3 transport notes](esp32c3/README.md) | Board-specific serial transport documentation; separate from native debugger firmware qualification |
| [ESP32-S3 PR #4](https://github.com/niwantha33/micropython_live_debugger/pull/4) | Separate ESP32-S3 integration |

The RP2 candidate at `fb1a08186b060bf757191ba9f4fad273ff2abd38` passed the [four-board candidate build](https://github.com/niwantha33/micropython_live_debugger/actions/runs/45800043339). Two consecutive Pico 2 W physical qualification runs were reported successful with the corresponding Studio test branch. This is evidence for that tested combination, not approval for other boards or general release.

## ESP32-C3 — physical shared-serial qualification (FW-C3-04)

**Development candidate only; not approved for release.** [FW-C3-03 (PR #31)](https://github.com/niwantha33/micropython_live_debugger/pull/31) configures 40 MHz flash at build time, uses the hardware-selected native USB REPL output path, and preserves normal user startup. The stock and debugger boot probes have demonstrated friendly/raw REPL on the owner's test board, with `dbg` and `mpy_studio_dbgref` imports on the debugger probe. These are diagnostic observations, not production candidate HIL evidence. The original startup failure's root cause is not established.

### Connections

```text
Windows / MicroPython Studio
  COM29 -> native USB Serial/JTAG (303A:1001) -> REPL + files + debugger + RTA
  COM30 -> CH340K (1A86:7522) -> UART0 flashing / boot diagnostics
```

These COM numbers are examples from the qualification board. Discover actual ports with `python -m serial.tools.list_ports -v`; use the native USB interface for shared-serial HIL. Do not open a second debugger connection or use the older dedicated-UART1 image.

### 1. Obtain the exact candidate

Use the successful [FW-C3-03 candidate CI run](https://github.com/niwantha33/micropython_live_debugger/actions/runs/49002494833), or a later successful shared-serial workflow run containing the same fixes. Select `serial-debugger-esp32c3-UNVALIDATED`, not an ESP32-S3, classic ESP32, or diagnostic-only artifact. If the C3 job has not passed and uploaded its artifact, stop here.

Extract the archive to a new folder. Use Windows PowerShell (esptool 4.9 syntax below; adjust paths/ports):

```powershell
$fw = 'C:\Users\niwan\Downloads\serial-debugger-esp32c3-UNVALIDATED'
$bin = Join-Path $fw 'firmware_esp32c3-serial-debugger.bin'
$version = Join-Path $fw 'VERSION.txt'
Get-Content $version
Get-Content (Join-Path $fw 'flasher_args.json')
$expected = (Get-Content $version | Where-Object { $_ -match '^sha256:' }) -replace '^sha256:\s*',''
if ($expected -notmatch '^[0-9a-fA-F]{64}

- `firmware/patches/`: ordered native source modifications; `firmware/MICROPYTHON_REF` pins upstream MicroPython.
- `firmware/BUILD.md`: build and safety instructions.
- `rp2/` on the integrated candidate: frozen startup modules and tests.
- `host/` and `target/`: original prototype tools and test fixtures. Not current Studio installation instructions.
- `protocol/SPEC.md`: historical wire protocol reference; consult the matching Studio bridge and firmware pump for the current implementation.
- `.github/workflows/`: build-only candidate CI with version metadata and matching ELF symbols.

## Building and publishing

See [firmware build instructions](firmware/BUILD.md). Use the exact source revision and the board-specific CI workflow. A CI build does not establish physical hardware compatibility.

The distribution repository maintains independent pinned inputs, checksums, and publication policy. Changes here must not silently replace published firmware or advance those pins. Keep source branches and commits referenced by existing distributions available.

[Historical development notes](ROADMAP.md) describe the original prototype, not current release status.

## License

[MIT](LICENSE). Built on MicroPython by Damien George and contributors.
 -or (Get-FileHash $bin -Algorithm SHA256).Hash -ne $expected) { throw 'Candidate SHA256 mismatch' }
```

Require the manifest to identify `ESP32_GENERIC_C3`, `usb-serial-jtag`, serial credit revision 2, `UNVALIDATED_SHARED_SERIAL_DEBUGGER`, `flash_frequency: 40m`, `flash_mode: dio`, `flash_size: 4MB` and `user_startup: enabled`. Confirm the source commit against the intended CI run and generated flash settings (C3 merged image at 0x0). Do not change the manifest to satisfy the runner.

### 2. Flash and verify on a dedicated backed-up board

Close serial tools and Studio board connections. Identify the target by chip, MAC and flash size. Hold BOOT, press/release RESET, release BOOT. Confirm the UART bridge can communicate before any write. Retain an independent complete flash backup; never overwrite a prior backup.

```powershell
$flashPort = 'COM30'
$replPort = 'COM29'
python -m esptool --chip esp32c3 --port $flashPort --baud 115200 --before no_reset --after no_reset flash_id
# Continue only after confirming the dedicated ESP32-C3 and 4 MB flash.
$backup = Join-Path $fw ("flash-backup-" + [guid]::NewGuid() + ".raw")
python -m esptool --chip esp32c3 --port $flashPort --baud 115200 --before no_reset --after no_reset read_flash 0x0 0x400000 $backup
if ($LASTEXITCODE -ne 0 -or (Get-Item $backup).Length -ne 0x400000) { throw 'Backup incomplete' }
```

On the confirmed dedicated board only, after verifying the manifest and generated settings above, program the merged candidate as built, retaining its header settings. Stop on any failure; no full flash erase.

```powershell
python -m esptool --chip esp32c3 --port $flashPort --baud 115200 --before no_reset --after no_reset write_flash --flash_mode keep --flash_size keep --flash_freq keep 0x0 $bin
if ($LASTEXITCODE -ne 0) { throw 'Flash failed' }
python -m esptool --chip esp32c3 --port $flashPort --baud 115200 --before no_reset --after no_reset verify_flash 0x0 $bin
if ($LASTEXITCODE -ne 0) { throw 'Flash verification failed' }
```

Preserve the programming/verification output separately from the HIL report. A flash write can modify storage within the image range; the backup remains necessary even without erase_flash.

### 3. Confirm normal startup and native REPL

Reset normally (no BOOT); rediscover ports if necessary. Confirm friendly REPL and that normal startup scripts execute using controlled test fixtures on the dedicated board, not by overwriting existing user files without backup. Test the raw REPL and native modules:

```powershell
python -m mpremote connect $replPort exec "import sys, os, dbg, mps_serial_mux, mpy_studio_dbgref; print(sys.implementation); print(os.uname()); print(dbg.scope_step_revision()); print(dbg.rta_ring_capacity()); print(mps_serial_mux.state()); print(hasattr(mps_serial_mux,'credit_snapshot'))"
```

Expect scope revision 1, ring capacity 16383 and a credit snapshot API. If the REPL is silent, capture UART0 boot logs and stop; do not loop through uncontrolled reflashes. Reset normally again and confirm an idle friendly prompt with an empty input line, then close all serial clients.

### 4. Run the Studio HIL gate

From a known clean Studio checkout containing the shared-serial qualification runner, record the host Git revision and run (variables from above):

```powershell
git rev-parse HEAD
git status --short
npm run qualify:shared-serial -- --board esp32c3 --port $replPort --firmware $bin --version-file $version --confirm-dedicated-board --confirm-flashed-candidate --confirm-idle-friendly-repl
```

Only supply the confirmation flags after actually meeting their conditions. The runner uses one production daemon; it does not flash or reset the board. See the [host qualification contract](https://github.com/niwantha33/micropython-studio/blob/main/docs/shared-serial-hil.md) for test details (use the FW-C3-03 artifact above, not the historical C3 artifact linked there).

| Required test | Acceptance |
| --- | --- |
| Mux handshake and ownership | Single native COM; successful protocol handshake |
| Raw REPL | 100 successful cycles |
| File readback | Exact 0/1/112/512/8192 byte fixtures |
| Debugger | Actual breakpoints, locals/globals/stack, stepping, Continue and Ctrl+C recovery |
| RTA | Seven workloads; 25,598 ordered events; zero native/pump loss; exact byte conservation; existing 10-second capture deadline |
| Cleanup | Unique fixture cleanup, acknowledged CLOSE, clean daemon exit |

Keep the unique JSON report under `reports/qualification/shared-serial/` with the firmware manifest, SHA-256, exact host commit, flash verification and startup evidence. After CLOSE or a fault, reset before reconnecting; inspect any remaining uniquely named fixtures. Do not automatically delete user files or retry failed gates.

**FW-C3-04 remains pending until an actual hardware report passes.** A passing backend HIL report does not establish GUI, disconnect recovery, OS COM reopen, long-duration endurance, or general release qualification. Do not publish this candidate or advance distribution pins on the basis of CI or diagnostic probe results alone.

## Repository layout

- `firmware/patches/`: ordered native source modifications; `firmware/MICROPYTHON_REF` pins upstream MicroPython.
- `firmware/BUILD.md`: build and safety instructions.
- `rp2/` on the integrated candidate: frozen startup modules and tests.
- `host/` and `target/`: original prototype tools and test fixtures. Not current Studio installation instructions.
- `protocol/SPEC.md`: historical wire protocol reference; consult the matching Studio bridge and firmware pump for the current implementation.
- `.github/workflows/`: build-only candidate CI with version metadata and matching ELF symbols.

## Building and publishing

See [firmware build instructions](firmware/BUILD.md). Use the exact source revision and the board-specific CI workflow. A CI build does not establish physical hardware compatibility.

The distribution repository maintains independent pinned inputs, checksums, and publication policy. Changes here must not silently replace published firmware or advance those pins. Keep source branches and commits referenced by existing distributions available.

[Historical development notes](ROADMAP.md) describe the original prototype, not current release status.

## License

[MIT](LICENSE). Built on MicroPython by Damien George and contributors.
