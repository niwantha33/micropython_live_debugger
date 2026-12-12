import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "frozen"))
from mpy_studio_serial_mux import Decoder, encode, crc16, MAX_PAYLOAD


class WireTests(unittest.TestCase):
    def test_crc_standard(self):
        self.assertEqual(crc16(b"123456789"), 0x29b1)

    def test_all_byte_values_fragmented(self):
        payload = bytes(range(256))
        decoder = Decoder()
        frames = []
        for seq, start in enumerate(range(0, 256, MAX_PAYLOAD)):
            part = payload[start:start+MAX_PAYLOAD]
            wire = encode(seq, seq, part)
            self.assertLessEqual(len(wire), 242)
            self.assertTrue(all(b >= 32 and b != 127 for b in wire))
            for byte in wire:
                frames.extend(decoder.feed(bytes((byte,))))
        self.assertEqual(b"".join(x[2] for x in frames), payload)
        self.assertEqual(decoder.errors, 0)

    def test_corruption_recovery_and_bounds(self):
        good = encode(2, 65535, b"debug")
        bad = bytearray(good)
        bad[-3] ^= 1
        decoder = Decoder()
        self.assertEqual(decoder.feed(b"boot log\r\n" + bad + good), [(2, 65535, b"debug")])
        self.assertGreater(decoder.errors, 0)
        self.assertEqual(decoder.feed(b"~" + b"A" * 5000 + good), [(2, 65535, b"debug")])
        self.assertLessEqual(len(decoder.raw), MAX_PAYLOAD + 8)

    def test_invalid_arguments(self):
        for args in ((4, 0, b""), (0, -1, b""), (0, 0, bytes(113))):
            with self.assertRaises(ValueError):
                encode(*args)

    def test_truncation_and_adjacent_frames(self):
        decoder = Decoder()
        a = encode(1, 7, b"abc")
        b = encode(3, 8, b"\x03\x04\x7e")
        self.assertEqual(decoder.feed(a[:-3] + b + a), [(3, 8, b"\x03\x04\x7e"), (1, 7, b"abc")])
        self.assertGreater(decoder.errors, 0)
