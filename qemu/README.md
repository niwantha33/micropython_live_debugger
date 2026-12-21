# QEMU Python source-debug firmware (3.0 candidate)

This is a separate, reproducible MPS2-AN385 Cortex-M3 MicroPython candidate.
It does not alter Pico or ESP firmware or their CDC protocol. The upstream
revision is pinned in MICROPYTHON_REF; apply.py verifies the clean checkout
and fails on unexpected source anchors. The frozen debugger uses native
VM line events and compiler-provided local variable slots, not rewritten
Python or a simulated PC-to-line mapping.

UART0 remains the normal REPL. Explicitly start the debug controller through
raw REPL, then connect UART1 over loopback. Protocol 1 provides verified
breakpoints, entry stop, continue, pause, step in/over/out, bounded stack
and read-only variable snapshots, cancellation and a heartbeat lease.
Only the launched single bytecode source file is supported; native/ASM,
imported modules, arbitrary evaluation and variable writes are not supported.
A guest that never reaches a Python line event needs an external QEMU process
stop. No claim of cycle-accurate peripheral timing is made.

The first virtual component is the actual QEMU FPGAIO register at 0x40028000.
The test changes its bit through guest Python and reads it using QMP. It
does not infer LED state from stdout or from source text.

Qualification:
* Host controller suite: python -m unittest discover -s qemu/tests -v
* Build: bash qemu/build.sh /path/to/clean/pinned/micropython
* Actual runtime: python qemu/tests/qualify_qemu.py /path/to/firmware.elf

The PR workflow must pass all steps before a test-only ELF artifact is
uploaded. No published or approved simulator binary is produced by this
workflow; Windows host and Studio end-to-end qualification remain separate.
