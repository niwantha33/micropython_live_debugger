"""S3 full-speed native CDC: terminate each submitted IN transfer with a short packet.

The generic DebugCDC queues an arbitrary contiguous view. A transfer with
length divisible by the 64-byte endpoint maximum packet size can leave a
host CDC read waiting for a short packet. Submit one byte less in that case;
the completion callback consumes only the submitted bytes and immediately
sends the remainder. No padding, duplicate bytes, or timeout relaxation.
"""
from mpy_studio_esp_cdc import DebugCDC as QueueCDC


class DebugCDC(QueueCDC):
    def _wr_xfer(self):
        if self.is_open() and not self.xfer_pending(self.ep_d_in) and self._wb.readable():
            data = self._wb.pend_read()
            if len(data) % 64 == 0:
                data = data[:-1]
            self.submit_xfer(self.ep_d_in, data, self._wr_cb)
