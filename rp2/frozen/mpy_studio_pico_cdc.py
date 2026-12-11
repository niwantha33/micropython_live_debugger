"""RP2 debug CDC TX: single producer (pump), single consumer (USB callback).

The stock usb.device Buffer shares a byte count and moves unread bytes under
local IRQ masking. Local IRQ masking is not mutual exclusion across RP2 cores.
This ring keeps the in-flight USB memoryview stable until completion.
Only the debug CDC uses it; the stock REPL and RX path are unchanged.
"""
from usb.device.cdc import CDCInterface
from dbg import cdc_memory_barrier


class SpscTxBuffer:
    def __init__(self, capacity):
        self._b = memoryview(bytearray(capacity + 1))
        self._size = capacity + 1
        self._head = 0
        self._tail = 0

    def readable(self):
        head = self._head
        cdc_memory_barrier()
        return (head - self._tail) % self._size

    def writable(self):
        tail = self._tail
        cdc_memory_barrier()
        return (tail - self._head - 1) % self._size

    def write(self, data):
        head = self._head
        tail = self._tail
        cdc_memory_barrier()
        count = min(len(data), (tail - head - 1) % self._size,
                    self._size - head)
        if count:
            self._b[head:head + count] = data[:count]
            cdc_memory_barrier()
            self._head = (head + count) % self._size
        return count

    def pend_read(self):
        tail = self._tail
        head = self._head
        cdc_memory_barrier()
        count = min((head - tail) % self._size, self._size - tail)
        return self._b[tail:tail + count]

    def finish_read(self, count):
        tail = self._tail
        head = self._head
        cdc_memory_barrier()
        if count < 0 or count > min((head - tail) % self._size,
                                    self._size - tail):
            raise ValueError("invalid USB TX completion length")
        cdc_memory_barrier()
        self._tail = (tail + count) % self._size


class DebugCDC(CDCInterface):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._wb = SpscTxBuffer(kwargs.get("txbuf", 4096))
        self.tx_accepted = 0
        self.tx_completed = 0
        self.tx_submit_errors = 0
        self.tx_callback_errors = 0
        self.tx_xfer_errors = 0

    def _kick_from_pump(self):
        try:
            self._wr_xfer()
        except Exception:
            self.tx_submit_errors += 1

    def write(self, data):
        # Never throw after accepting bytes: the pump would resend them.
        # A short write is returned to the caller, as in timeout=0 CDC.
        count = self._wb.write(data)
        self.tx_accepted += count
        self._kick_from_pump()
        return count

    def read(self, size):
        # Also kick when the last producer write raced an empty completion.
        self._kick_from_pump()
        return super().read(size)

    def _wr_cb(self, ep, res, num_bytes):
        if res != 0:
            self.tx_xfer_errors += 1
            return
        try:
            self._wb.finish_read(num_bytes)
            self.tx_completed += num_bytes
            self._wr_xfer()
        except Exception:
            self.tx_callback_errors += 1

    def tx_snapshot(self):
        return {"revision": 2, "accepted": self.tx_accepted,
                "completed": self.tx_completed, "pending": self._wb.readable(),
                "submit_errors": self.tx_submit_errors,
                "callback_errors": self.tx_callback_errors,
                "xfer_errors": self.tx_xfer_errors}
