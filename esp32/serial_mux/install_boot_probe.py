"""Isolated C3 boot probes only. Never apply to a release build."""
import argparse
from pathlib import Path
from install_port import replace

def install(root, variant):
    port = root / "ports/esp32"
    board = port / "boards/ESP32_GENERIC_C3/mpconfigboard.h"
    if variant == "stock":
        replace(board, "#define MICROPY_HW_ENABLE_UART_REPL         (1)",
                "#define MICROPY_HW_ENABLE_UART_REPL         (0)\n#define MICROPY_HW_ESP_USB_SERIAL_JTAG       (1)")
    # The raw REPL owns its hardware selection, independently of IDF's
    # primary/secondary logging console configuration.
    hal = port / "mphalport.c"
    replace(hal, "#if MICROPY_HW_ENABLE_UART_REPL || CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG_ENABLED",
            "#if MICROPY_HW_ENABLE_UART_REPL || MICROPY_HW_ESP_USB_SERIAL_JTAG")
    main = port / "main.c"
    def marker(anchor, label):
        replace(main, anchor, anchor + '\n    usb_serial_jtag_tx_strn("MPS-BOOT: ' + label + '\\r\\n", sizeof("MPS-BOOT: ' + label + '\\r\\n") - 1);')
    marker("    usb_serial_jtag_init();", "USB_INIT")
    marker("    mp_init();", "VM_INIT")
    # Leave the upstream frozen boot / filesystem mount path intact.
    # Do not execute or modify user boot.py or main.py in these diagnostic
    # images. This excludes retained startup scripts from the experiment.
    replace(main, '    int ret = pyexec_file_if_exists("boot.py");',
            '    int ret = 1; /* diagnostic only: skip user boot.py */')
    replace(main, '        int ret = pyexec_file_if_exists("main.py");',
            '        int ret = 1; /* diagnostic only: skip user main.py */')
    marker("    int ret = 1; /* diagnostic only: skip user boot.py */", "FROZEN_BOOT_DONE")
    replace(main, "            if (pyexec_friendly_repl() != 0) {",
            '            usb_serial_jtag_tx_strn("MPS-BOOT: FRIENDLY_REPL\\r\\n", sizeof("MPS-BOOT: FRIENDLY_REPL\\r\\n") - 1);\n'
            "            if (pyexec_friendly_repl() != 0) {")
    print("Installed C3 boot isolation probe:", variant)

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--variant", choices=("stock", "debugger"), required=True)
    a = p.parse_args()
    install(a.root, a.variant)
