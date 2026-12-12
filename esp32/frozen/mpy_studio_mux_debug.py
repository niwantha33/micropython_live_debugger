"""Existing debugger protocol v5 over ordered logical channel 2."""
class DebugMux:
    dtr = True

    def __init__(self, native):
        self.native = native
        self.accepted = 0
        self.write_errors = 0

    def is_open(self):
        return self.native.state() == 2

    def terminal(self):
        return self.native.state() in (3, 4)

    def trace_room(self):
        return self.native.trace_room()

    def read(self, size):
        return self.native.read_debug(min(size, 112))

    def write(self, data):
        try:
            n = self.native.write_debug(data)
        except Exception:
            self.write_errors += 1
            raise
        self.accepted += n
        return n

    def admission_snapshot(self):
        # FIFO acceptance is NOT physical completion or host receipt.
        return {"accepted": self.accepted, "write_errors": self.write_errors,
                "session_errors": self.native.errors(), "state": self.native.state()}
