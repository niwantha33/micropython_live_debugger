"""Install only into a fresh pinned ESP32 transport-smoke checkout."""
import argparse
from pathlib import Path
import shutil

def replace(path, old, new):
    s = path.read_text()
    if s.count(old) != 1:
        raise SystemExit(f"{path}: expected one anchor: {old}")
    path.write_text(s.replace(old, new, 1))

def install(root, target):
    port = root / "ports/esp32"
    source = Path(__file__).resolve().parent
    for name in ("mps_mux.c", "mps_mux.h", "mps_mux_port.c", "mps_mux_port.h"):
        shutil.copyfile(source / name, port / name)
    replace(port / "esp32_common.cmake", "    mphalport.c\n",
            "    mphalport.c\n    mps_mux.c\n    mps_mux_port.c\n")
    if target == "esp32c3":
        board = port / "boards/ESP32_GENERIC_C3/mpconfigboard.h"
        replace(board, "#define MICROPY_HW_ENABLE_UART_REPL         (1)",
                "#define MICROPY_HW_ENABLE_UART_REPL         (0)\n#define MICROPY_HW_ESP_USB_SERIAL_JTAG       (1)")
        # C3 qualification baseline: configure the frequency at build time,
        # not by modifying the merged image header after compilation.
        config = port / "boards/sdkconfig.c3"
        if "CONFIG_ESPTOOLPY_FLASHFREQ_" in config.read_text():
            raise SystemExit("C3 flash frequency already specified; review upstream defaults")
        with config.open("a") as out:
            out.write("\n# C3 shared-serial candidate baseline\nCONFIG_ESPTOOLPY_FLASHFREQ_40M=y\n")
        # REPL stdout follows the hardware transport, not the IDF logging
        # console. Do not bypass boot.py/main.py in a qualification image.
        hal = port / "mphalport.c"
        replace(hal,
                "#if MICROPY_HW_ENABLE_UART_REPL || CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG_ENABLED",
                "#if MICROPY_HW_ENABLE_UART_REPL || MICROPY_HW_ESP_USB_SERIAL_JTAG")
        replace(hal,
                "#endif // MICROPY_HW_ENABLE_UART_REPL || CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG_ENABLED",
                "#endif // MICROPY_HW_ENABLE_UART_REPL || MICROPY_HW_ESP_USB_SERIAL_JTAG")
    else:
        board = port / "boards/ESP32_GENERIC/mpconfigboard.h"
        with board.open("a") as out:
            out.write("\n#define MICROPY_HW_ENABLE_UART_REPL (1)\n#define MICROPY_HW_ESP_USB_SERIAL_JTAG (0)\n")
    hal = port / "mphalport.c"
    replace(hal, '#include "uart.h"\n', '#include "uart.h"\n#include "mps_mux_port.h"\n')
    replace(hal, "uintptr_t mp_hal_stdio_poll(uintptr_t poll_flags) {\n",
            "uintptr_t mp_hal_stdio_poll(uintptr_t poll_flags) {\n"
            "    if (mps_mux_port_owned) {\n"
            "        uintptr_t result = 0;\n"
            "        bool ready = mps_mux_port_repl_ready();\n"
            "        if (ready && (poll_flags & MP_STREAM_POLL_RD)) result |= MP_STREAM_POLL_RD;\n"
            "        return result;\n"
            "    }\n")
    replace(hal, "int mp_hal_stdin_rx_chr(void) {\n    for (;;) {\n",
            "int mp_hal_stdin_rx_chr(void) {\n    for (;;) {\n"
            "        if (mps_mux_port_owned) {\n"
            "            int c = mps_mux_port_repl_get();\n"
            "            if (c >= 0) return c;\n"
            "            MICROPY_EVENT_POLL_HOOK\n"
            "            continue;\n"
            "        }\n")
    replace(hal, "mp_uint_t mp_hal_stdout_tx_strn(const char *str, size_t len) {\n",
            "mp_uint_t mp_hal_stdout_tx_strn(const char *str, size_t len) {\n"
            "    if (mps_mux_port_owned) return mps_mux_port_repl_write(str, len);\n")
    replace(hal, "void mp_hal_delay_ms(mp_uint_t ms) {\n",
            "void mp_hal_delay_ms(mp_uint_t ms) {\n    mps_mux_port_service();\n")
    # Service at the existing pending-event point, not on every spin.
    replace(hal, "        if (dt + pend_overhead < us) {\n",
            "        if (dt + pend_overhead < us) {\n            mps_mux_port_service();\n")
    main = port / "main.c"
    replace(main, '#include "py/mphal.h"\n', '#include "py/mphal.h"\n#include "mps_mux_port.h"\n')
    replace(main, "soft_reset_exit:\n", "soft_reset_exit:\n    mps_mux_port_soft_reset();\n")
    # ISR keeps existing physical byte ring and raw Ctrl+C behavior when
    # unowned. During mux ownership all physical bytes go to the parser.
    uart = port / "uart.c"
    replace(uart, '#include "uart.h"\n', '#include "uart.h"\n#include "mps_mux_port.h"\n')
    replace(uart, "if (rbuf[i] == mp_interrupt_char) {", "if (!mps_mux_port_owned && rbuf[i] == mp_interrupt_char) {")
    replace(uart, "            ringbuf_put(&stdin_ringbuf, rbuf[i]);",
            "            if (ringbuf_put(&stdin_ringbuf, rbuf[i]) < 0 && mps_mux_port_owned) {\n"
            "                mps_mux_rx_overflow = true;\n            }")
    usb = port / "usb_serial_jtag.c"
    replace(usb, '#include "usb_serial_jtag.h"\n', '#include "usb_serial_jtag.h"\n#include "mps_mux_port.h"\n')
    replace(usb, "if (rx_buf[i] == mp_interrupt_char) {", "if (!mps_mux_port_owned && rx_buf[i] == mp_interrupt_char) {")
    replace(usb, "void usb_serial_jtag_tx_strn(const char *str, size_t len) {\n",
            "size_t usb_serial_jtag_tx_strn(const char *str, size_t len) {\n    size_t requested = len;\n")
    replace(usb, "                terminal_connected = false;\n                return;",
            "                terminal_connected = false;\n                return requested - len;")
    replace(usb, "\n}\n\n#endif // MICROPY_HW_ESP_USB_SERIAL_JTAG",
            "\n    return requested;\n}\n\n#endif // MICROPY_HW_ESP_USB_SERIAL_JTAG")
    replace(port / "usb_serial_jtag.h", "void usb_serial_jtag_tx_strn(const char *str, size_t len);",
            "size_t usb_serial_jtag_tx_strn(const char *str, size_t len);")
    print(f"Installed opt-in {target} serial mux HAL")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--target", choices=("esp32c3", "esp32"), required=True)
    args = p.parse_args()
    install(args.root, args.target)
