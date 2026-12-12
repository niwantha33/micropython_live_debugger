"""S3 native CDC TX: one submitter, one completion consumer.

Never chain a new IN transfer from inside the completion callback: the
runtime TinyUSB class still owns the previous transfer's cleanup until
that callback returns. The pump kicks on every read/write. Each submitted
view ends in a short USB packet to avoid host read buffering.
"""
from mpy_studio_esp_cdc import DebugCDC as QueueCDC


class DebugCDC(QueueCDC):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.last_submit_error = None
        self.last_callback_error = None
        self.tx_queue_peak = 0

    def trace_room(self):
        # Reserve space for a command response; never remove bytes from the
        # native ring merely to wait for Python TX queue capacity.
        return max(0, self._wb.writable() - 256)

    def _wr_xfer(self):
        if self.is_open() and not self.xfer_pending(self.ep_d_in) and self._wb.readable():
            data = self._wb.pend_read()
            if len(data) % 64 == 0:
                data = data[:-1]
            self.submit_xfer(self.ep_d_in, data, self._wr_cb)

    def _kick_from_pump(self):
        try:
            self._wr_xfer()
        except Exception as e:
            self.tx_submit_errors += 1
            self.last_submit_error = e

    def write(self, data):
        count = self._wb.write(data)
        self.tx_accepted += count
        self.tx_queue_peak = max(self.tx_queue_peak, self._wb.readable())
        self._kick_from_pump()
        return count

    def _wr_cb(self, ep, res, num_bytes):
        if res != 0:
            self.tx_xfer_errors += 1
            return
        try:
            self._wb.finish_read(num_bytes)
            self.tx_completed += num_bytes
        except Exception as e:
            self.tx_callback_errors += 1
            self.last_callback_error = e
        # No endpoint submission from the callback. The pump owns it.

    def tx_error_snapshot(self):
        # Separate from revision-2 numeric counters used for conservation.
        return {"last_submit_error": repr(self.last_submit_error),
                "last_callback_error": repr(self.last_callback_error),
                "queue_peak": self.tx_queue_peak}
