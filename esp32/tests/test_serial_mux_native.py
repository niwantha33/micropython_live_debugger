"""Cross-check native session engine against the Python wire implementation."""
import ctypes as c
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "frozen"))
from mpy_studio_serial_mux import encode, Decoder

CB = c.CFUNCTYPE(c.c_bool, c.c_void_p, c.c_uint8, c.POINTER(c.c_uint8), c.c_size_t)


@unittest.skipUnless(shutil.which("cc") and sys.platform.startswith("linux"), "native Linux C compiler required")
class NativeSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        tmp = Path(cls.temp.name)
        # Opaque state allocation uses actual C sizeof, never ctypes layout assumptions.
        helper = tmp / "helper.c"
        helper.write_text('#include "mps_mux.h"\nsize_t state_size(void){return sizeof(mps_mux_t);}\nint state_value(mps_mux_t *s){return s->state;}\n')
        library = tmp / "mux.so"
        subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        "-I", str(ROOT / "serial_mux"), str(ROOT / "serial_mux/mps_mux.c"),
                        str(helper), "-o", str(library)], check=True)
        cls.lib = c.CDLL(str(library))
        cls.lib.state_size.restype = c.c_size_t
        cls.lib.state_value.argtypes = [c.c_void_p]
        cls.lib.mps_mux_reset.argtypes = [c.c_void_p]
        cls.lib.mps_mux_arm.argtypes = [c.c_void_p, c.c_char_p, c.c_uint32]
        cls.lib.mps_mux_arm.restype = c.c_bool
        cls.lib.mps_mux_poll.argtypes = [c.c_void_p, c.c_uint32]
        cls.lib.mps_mux_feed.argtypes = [c.c_void_p, c.c_char_p, c.c_size_t, c.c_uint32, CB, c.c_void_p]
        cls.lib.mps_mux_encode.argtypes = [c.c_uint8, c.c_uint16, c.c_char_p, c.c_size_t, c.c_void_p]
        cls.lib.mps_mux_encode.restype = c.c_size_t

    def setUp(self):
        self.s = c.create_string_buffer(self.lib.state_size())
        self.lib.mps_mux_reset(self.s)
        self.received = []
        self.accept = True
        self.callback = CB(self.deliver)
        self.nonce = bytes(range(16))

    def deliver(self, arg, ch, data, n):
        if not self.accept:
            return False
        self.received.append((ch, c.string_at(data, n)))
        return True

    def feed(self, wire, now=1):
        self.lib.mps_mux_feed(self.s, wire, len(wire), now, self.callback, None)

    def arm(self, now=0):
        self.assertTrue(self.lib.mps_mux_arm(self.s, self.nonce, now))

    def hello(self, now=1):
        self.feed(encode(0, 0, b"\x01" + self.nonce), now)
        self.assertEqual(self.lib.state_value(self.s), 2)

    def test_native_encoder_identical(self):
        for payload in (b"", bytes(range(112)), bytes(range(144, 256)), b"\x7d\x7e\x7f"):
            out = c.create_string_buffer(242)
            size = self.lib.mps_mux_encode(3, 65535, payload, len(payload), out)
            self.assertEqual(out.raw[:size], encode(3, 65535, payload))
            self.assertEqual(Decoder().feed(out.raw[:size]), [(3, 65535, payload)])

    def test_raw_default_and_fragmented_entry(self):
        self.feed(encode(1, 0, b"do not execute"))
        self.assertEqual(self.received, [])
        self.arm()
        hello = encode(0, 0, b"\x01" + self.nonce)
        for byte in hello:
            self.feed(bytes((byte,)))
        self.assertEqual(self.lib.state_value(self.s), 2)
        self.feed(encode(1, 0, b"\x03\x04") + encode(2, 0, b"cmd"))
        self.assertEqual(self.received[-2:], [(1, b"\x03\x04"), (2, b"cmd")])
        self.feed(encode(0, 1, b"\x03") + encode(1, 1, b"ignored"))
        self.assertEqual(self.lib.state_value(self.s), 3)
        self.assertEqual(self.received[-1], (0, b"\x03"))
        self.assertFalse(self.lib.mps_mux_arm(self.s, self.nonce, 2))

    def test_bad_nonce_duplicate_crc_and_backpressure_fail_closed(self):
        self.arm()
        self.feed(encode(0, 0, b"\x01" + bytes(16)))
        self.assertEqual(self.lib.state_value(self.s), 4)
        self.assertEqual(self.received, [])
        for mode in ("duplicate", "crc", "full", "trace", "gap"):
            with self.subTest(mode=mode):
                self.lib.mps_mux_reset(self.s)
                self.received.clear()
                self.accept = True
                self.arm()
                self.hello()
                self.feed(encode(2, 0, b"once"))
                before = len(self.received)
                self.accept = mode != "full"
                wire = encode(3 if mode == "trace" else 2,
                              0 if mode in ("duplicate", "trace") else 2 if mode == "gap" else 1,
                              b"again")
                if mode == "crc":
                    broken = bytearray(wire)
                    broken[-3] ^= 1
                    wire = bytes(broken)
                self.feed(wire)
                self.feed(encode(2, 1, b"not replayed"))
                self.assertEqual(self.lib.state_value(self.s), 4)
                self.assertEqual(len(self.received), before)

    def test_lease_and_wrap(self):
        self.arm(0xffffff00)
        self.hello(0xffffff01)
        self.feed(encode(0, 1, b"\x02"), 100)
        self.lib.mps_mux_poll(self.s, 3099)
        self.assertEqual(self.lib.state_value(self.s), 2)
        self.lib.mps_mux_poll(self.s, 3100)
        self.assertEqual(self.lib.state_value(self.s), 4)
        self.lib.mps_mux_reset(self.s)
        self.arm(0)
        self.lib.mps_mux_poll(self.s, 2000)
        self.assertEqual(self.lib.state_value(self.s), 4)

    def test_overlong_frame(self):
        self.arm()
        self.feed(b"~" + b"A" * 5000)
        self.assertEqual(self.lib.state_value(self.s), 4)
        self.assertEqual(self.received, [])
