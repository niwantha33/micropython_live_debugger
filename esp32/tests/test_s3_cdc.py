"""Test the actual S3 driver with the shared production SPSC ring."""
import pathlib
import runpy
import sys
import types
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[2]


class ShortPacketTests(unittest.TestCase):
    def setUp(self):
        class FakeCDC:
            ep_d_in = 0x82
            def __init__(self, **kwargs):
                self.pending = None
                self.output = bytearray()
                self.sizes = []
            def is_open(self):
                return True
            def xfer_pending(self, ep):
                return self.pending is not None
            def submit_xfer(self, ep, data, callback):
                assert self.pending is None
                self.pending = (data, callback)
                self.sizes.append(len(data))
            def complete(self):
                data, callback = self.pending
                self.pending = None
                self.output.extend(data)
                callback(self.ep_d_in, 0, len(data))
                # Simulate the next pump iteration after callback return.
                assert self.pending is None, "callback must not submit"
                self._kick_from_pump()
            def read(self, size):
                return None
        cdc = types.ModuleType("usb.device.cdc")
        cdc.CDCInterface = FakeCDC
        dbg = types.ModuleType("dbg")
        dbg.cdc_memory_barrier = lambda: None
        with patch.dict(sys.modules, {"usb.device.cdc": cdc, "dbg": dbg}):
            base = runpy.run_path(str(ROOT / "rp2/frozen/mpy_studio_pico_cdc.py"))
            adapter = types.ModuleType("mpy_studio_esp_cdc")
            adapter.DebugCDC = base["DebugCDC"]
            with patch.dict(sys.modules, {"mpy_studio_esp_cdc": adapter}):
                self.driver = runpy.run_path(str(ROOT / "esp32/frozen/mpy_studio_s3_cdc.py"))["DebugCDC"]

    def test_boundaries_exact_data_and_completion(self):
        for length in (1, 63, 64, 65, 127, 128, 129, 256, 1024, 8192):
            with self.subTest(length=length):
                dev = self.driver(txbuf=8192)
                data = bytes(i % 256 for i in range(length))
                self.assertEqual(dev.write(data), length)
                while dev.pending is not None:
                    dev.complete()
                self.assertEqual(dev.output, data)
                self.assertTrue(all(n > 0 and n % 64 != 0 for n in dev.sizes))
                state = dev.tx_snapshot()
                self.assertEqual(state["accepted"], length)
                self.assertEqual(state["completed"], length)
                self.assertEqual(state["pending"], 0)

    def test_wrap_and_append_while_pending(self):
        dev = self.driver(txbuf=128)
        expected = bytes(range(100)) + bytes(range(64))
        self.assertEqual(dev.write(expected[:100]), 100)
        self.assertEqual(dev.write(expected[100:]), 28)
        dev.complete()
        offset = 128
        while offset < len(expected):
            offset += dev.write(expected[offset:])
            if dev.pending is not None:
                dev.complete()
        while dev.pending is not None:
            dev.complete()
        self.assertEqual(dev.output, expected)
        self.assertTrue(all(n > 0 and n % 64 != 0 for n in dev.sizes))
        self.assertEqual(dev.tx_snapshot()["pending"], 0)

    def test_backpressure_reserves_command_capacity(self):
        dev = self.driver(txbuf=8192)
        self.assertEqual(dev.trace_room(), 7936)
        self.assertEqual(dev.write(bytes(7936)), 7936)
        self.assertEqual(dev.trace_room(), 0)
        self.assertEqual(dev.write(b"reply"), 5)
        while dev.pending is not None:
            dev.complete()
        self.assertEqual(dev.trace_room(), 7936)
        self.assertEqual(dev.tx_snapshot()["callback_errors"], 0)
        self.assertEqual(dev.tx_error_snapshot()["queue_peak"], 7941)

    def test_invalid_completion_is_observable(self):
        dev = self.driver(txbuf=8192)
        dev.write(b"abcd")
        dev._wr_cb(0x82, 0, 5)
        self.assertEqual(dev.tx_snapshot()["completed"], 0)
        self.assertEqual(dev.tx_snapshot()["callback_errors"], 1)
        self.assertIn("invalid USB TX completion length",
                      dev.tx_error_snapshot()["last_callback_error"])
