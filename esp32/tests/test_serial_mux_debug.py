import pathlib
import runpy
import unittest

DebugMux = runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1] /
                             "frozen/mpy_studio_mux_debug.py"))["DebugMux"]

class Native:
    def __init__(self):
        self.mode = 0
        self.data = b""
        self.fail = False

    def state(self):
        return self.mode

    def errors(self):
        return int(self.mode == 4)

    def read_debug(self, n):
        out, self.data = self.data[:n], self.data[n:]
        return out

    def write_debug(self, data):
        if self.fail:
            raise OSError("transport failure")
        return len(data) if self.mode == 2 else 0

class DebugAdapterTests(unittest.TestCase):
    def test_lifecycle(self):
        native = Native()
        dev = DebugMux(native)
        self.assertFalse(dev.is_open())
        native.mode = 2
        self.assertTrue(dev.is_open())
        self.assertEqual(dev.write(b"\xaa\x03\x00"), 3)
        native.data = bytes(range(200))
        self.assertEqual(len(dev.read(200)), 112)
        self.assertEqual(len(dev.read(200)), 88)
        native.mode = 4
        self.assertTrue(dev.terminal())
        self.assertFalse(dev.is_open())
        self.assertEqual(dev.write(b"x"), 0)
        self.assertEqual(dev.admission_snapshot()["accepted"], 3)
        self.assertEqual(dev.admission_snapshot()["session_errors"], 1)
        self.assertFalse(hasattr(dev, "tx_snapshot"))

    def test_exception_visible(self):
        native = Native()
        native.mode = 2
        native.fail = True
        dev = DebugMux(native)
        with self.assertRaises(OSError):
            dev.write(b"data")
        self.assertEqual(dev.admission_snapshot()["write_errors"], 1)
        self.assertEqual(dev.admission_snapshot()["accepted"], 0)
