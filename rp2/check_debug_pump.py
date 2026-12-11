"""Test the actual patched pump after its pinned source has been downloaded."""
import runpy
import sys
import types
from unittest.mock import patch

with patch.dict(sys.modules, {"dbg": types.ModuleType("dbg")}):
    ns = runpy.run_path(sys.argv[1])
write = ns["_write_all"]
g = write.__globals__
g["_running"] = True
g["time"] = types.SimpleNamespace(sleep_ms=lambda delay: None)


class CDC:
    dtr = True
    def __init__(self, stall=False):
        self.output = bytearray()
        self.stall = stall
        self.first = True
    def is_open(self):
        return True
    def write(self, data):
        if self.stall:
            return 0
        if self.first:
            self.first = False
            raise OSError("busy")
        n = min(3, len(data))
        self.output.extend(data[:n])
        return n


data = b"0123456789"
cdc = CDC()
assert write(cdc, data) == len(data)
assert cdc.output == data
ns["_write_reply"](cdc, data)
assert cdc.output == data * 2
assert ns["transport_snapshot"]()["reply_dropped"] == 0
ns["_write_reply"](CDC(stall=True), data)
assert ns["transport_snapshot"]()["reply_dropped"] == len(data)
print("Patched pump partial write/retry/loss checks PASS")
