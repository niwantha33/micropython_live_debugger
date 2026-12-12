"""Host-only tests for the C3 candidate boot installer."""
from pathlib import Path
import sys
import tempfile
import unittest

INSTALLER_DIR = Path(__file__).resolve().parents[1] / "serial_mux"
sys.path.insert(0, str(INSTALLER_DIR))
try:
    from install_c3_candidate_boot import install
finally:
    sys.path.remove(str(INSTALLER_DIR))


class CandidateBootTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.port = self.root / "ports/esp32"
        (self.port / "boards").mkdir(parents=True)
        self.config = self.port / "boards/sdkconfig.c3"
        self.config.write_text("CONFIG_ESP32C3_REV_MIN_3=y\n")
        self.hal = self.port / "mphalport.c"
        self.hal.write_text(
            "#if MICROPY_HW_ENABLE_UART_REPL || CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG_ENABLED\n"
            "#endif // MICROPY_HW_ENABLE_UART_REPL || CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG_ENABLED\n"
        )
        self.main = self.port / "main.c"
        self.main.write_text('pyexec_file_if_exists("boot.py");\npyexec_file_if_exists("main.py");\n')

    def test_settings_and_startup_preservation(self):
        before = self.main.read_bytes()
        install(self.root)
        self.assertIn("CONFIG_ESPTOOLPY_FLASHFREQ_40M=y", self.config.read_text())
        self.assertIn("CONFIG_ESP_CONSOLE_NONE=y", self.config.read_text())
        self.assertIn("CONFIG_ESP_CONSOLE_SECONDARY_NONE=y", self.config.read_text())
        self.assertIn("#if MICROPY_HW_ENABLE_UART_REPL || MICROPY_HW_ESP_USB_SERIAL_JTAG", self.hal.read_text())
        self.assertNotIn("CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG_ENABLED", self.hal.read_text())
        self.assertEqual(before, self.main.read_bytes())

    def test_removes_competing_console_choices(self):
        self.config.write_text("CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG=y\n"
                               "CONFIG_ESP_CONSOLE_SECONDARY_USB_SERIAL_JTAG=y\n"
                               "# CONFIG_ESP_CONSOLE_NONE is not set\n")
        install(self.root)
        config = self.config.read_text()
        self.assertIn("CONFIG_ESP_CONSOLE_NONE=y", config)
        self.assertIn("CONFIG_ESP_CONSOLE_SECONDARY_NONE=y", config)
        self.assertNotIn("CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG=y", config)
        self.assertNotIn("CONFIG_ESP_CONSOLE_SECONDARY_USB_SERIAL_JTAG=y", config)
        self.assertNotIn("# CONFIG_ESP_CONSOLE_NONE is not set", config)

    def test_rejects_missing_user_startup(self):
        self.main.write_text('pyexec_file_if_exists("boot.py");\n')
        with self.assertRaisesRegex(SystemExit, "Normal user startup missing"):
            install(self.root)

    def test_rejects_diagnostic_markers(self):
        with self.main.open("a") as out:
            out.write("MPS-BOOT: USB_INIT\n")
        with self.assertRaisesRegex(SystemExit, "Diagnostic startup"):
            install(self.root)

    def test_rejects_conflicting_flash_defaults(self):
        self.config.write_text("CONFIG_ESPTOOLPY_FLASHFREQ_80M=y\n")
        with self.assertRaisesRegex(SystemExit, "flash frequency already specified"):
            install(self.root)


if __name__ == "__main__":
    unittest.main()
