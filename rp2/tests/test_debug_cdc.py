"""Host tests of the actual frozen debug CDC queue and completion handling."""
import pathlib
import runpy
import sys
import types
import unittest
from unittest.mock import patch

SOURCE = pathlib.Path(__file__).resolve().parents[1] / "frozen" / "mpy_studio_pico_cdc.py"


class DebugCdcTests(unittest.TestCase):
    def setUp(self):
        class FakeCDC:
            def __init__(self, **kwargs):
                self.fail_submit = False
            def _wr_xfer(self):
                if self.fail_submit:
                    raise RuntimeError("submit")
            def read(self, size):
                return None
        cdc = types.ModuleType("usb.device.cdc")
        cdc.CDCInterface = FakeCDC
        dbg = types.ModuleType("dbg")
        dbg.cdc_memory_barrier = lambda: None
        with patch.dict(sys.modules, {"usb.device.cdc": cdc, "dbg": dbg}):
            self.ns = runpy.run_path(str(SOURCE))

    def test_pending_usb_view_stable_across_producer_write_and_wrap(self):
        q = self.ns["SpscTxBuffer"](8)
        self.assertEqual(q.write(b"abcdef"), 6)
        pending = q.pend_read()
        self.assertEqual(q.write(b"ghij"), 2)
        self.assertEqual(bytes(pending), b"abcdef")
        self.assertEqual(q.writable(), 0)
        q.finish_read(3)
        self.assertEqual(bytes(q.pend_read()), b"defgh")
        self.assertEqual(q.write(b"ijk"), 1)
        self.assertEqual(q.write(b"jk"), 2)
        self.assertEqual(bytes(q.pend_read()), b"defghi")
        q.finish_read(6)
        self.assertEqual(bytes(q.pend_read()), b"jk")
        q.finish_read(2)
        self.assertEqual(q.readable(), 0)
        self.assertEqual(q.writable(), 8)

    def test_exact_byte_sequence_with_interleaved_small_transfers(self):
        q = self.ns["SpscTxBuffer"](17)
        data = bytes(range(256)) * 20
        output = bytearray()
        offset = 0
        while offset < len(data) or q.readable():
            before = q.pend_read()
            snapshot = bytes(before)
            offset += q.write(data[offset:offset+13])
            self.assertEqual(bytes(before), snapshot)
            chunk = q.pend_read()
            n = min(7, len(chunk))
            output.extend(chunk[:n])
            q.finish_read(n)
        self.assertEqual(output, data)

    def test_submit_failure_never_causes_retry_of_accepted_bytes(self):
        cdc = self.ns["DebugCDC"](txbuf=8)
        cdc.fail_submit = True
        self.assertEqual(cdc.write(b"abcd"), 4)
        self.assertEqual(cdc.tx_snapshot()["submit_errors"], 1)
        self.assertEqual(bytes(cdc._wb.pend_read()), b"abcd")
        cdc.fail_submit = False
        cdc._wr_cb(1, 0, 4)
        self.assertEqual(cdc.tx_snapshot()["completed"], 4)
        self.assertEqual(cdc.tx_snapshot()["pending"], 0)
        cdc._wr_cb(1, 1, 0)
        self.assertEqual(cdc.tx_snapshot()["xfer_errors"], 1)
