"""Host regression for C3 UART debug transport accounting."""
import pathlib
import runpy
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1] / "frozen"


class DebugUARTTests(unittest.TestCase):
    def test_partial_write_and_hardware_completion(self):
        cls = runpy.run_path(str(ROOT / "mpy_studio_c3_uart.py"))["DebugUART"]
        class UART:
            done = False
            def write(self, data):
                return min(len(data), 3)
            def txdone(self):
                return self.done
            def read(self, n):
                return b"abc"[:n]
        uart = UART()
        transport = cls(uart)
        self.assertEqual(transport.write(b"12345"), 3)
        self.assertEqual(transport.write(b"45"), 2)
        self.assertEqual(transport.tx_snapshot()["pending"], 5)
        uart.done = True
        self.assertEqual(transport.tx_snapshot()["completed"], 5)
        self.assertEqual(transport.tx_snapshot()["pending"], 0)
        self.assertEqual(transport.read(2), b"ab")
