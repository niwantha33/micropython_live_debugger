"""Configure the C3 shared-serial HIL candidate, not diagnostic probes."""
import argparse
from pathlib import Path
from install_port import replace


def install(root):
    port = root / "ports/esp32"
    config = port / "boards/sdkconfig.c3"
    if "CONFIG_ESPTOOLPY_FLASHFREQ_" in config.read_text():
        raise SystemExit("C3 flash frequency already specified; review upstream defaults")
    with config.open("a") as out:
        out.write("\n# C3 shared-serial HIL baseline\nCONFIG_ESPTOOLPY_FLASHFREQ_40M=y\n")

    # Hardware REPL ownership is independent of IDF's logging console.
    hal = port / "mphalport.c"
    replace(hal,
            "#if MICROPY_HW_ENABLE_UART_REPL || CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG_ENABLED",
            "#if MICROPY_HW_ENABLE_UART_REPL || MICROPY_HW_ESP_USB_SERIAL_JTAG")
    replace(hal,
            "#endif // MICROPY_HW_ENABLE_UART_REPL || CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG_ENABLED",
            "#endif // MICROPY_HW_ENABLE_UART_REPL || MICROPY_HW_ESP_USB_SERIAL_JTAG")
    # Fail closed if a diagnostic startup bypass has leaked into this build.
    main = (port / "main.c").read_text()
    for name in ("boot.py", "main.py"):
        if f'pyexec_file_if_exists("{name}")' not in main:
            raise SystemExit(f"Normal user startup missing: {name}")
    if "MPS-BOOT:" in main or "diagnostic only:" in main:
        raise SystemExit("Diagnostic startup instrumentation in candidate")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    install(parser.parse_args().root)
