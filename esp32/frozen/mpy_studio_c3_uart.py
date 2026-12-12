"""ESP32-C3 dedicated UART1 transport. Not the REPL/UART0."""
class DebugUART:
    # TTL UART has no DTR/physical host-open detection. Use only the dedicated
    # adapter on an idle qualification board; host shutdown sends RTA OFF.
    dtr = True

    def __init__(self, uart):
        self.uart = uart
        self.accepted = 0
        self.completed = 0
        self.errors = 0

    def is_open(self):
        return True

    def read(self, size):
        return self.uart.read(size)

    def write(self, data):
        try:
            count = self.uart.write(data) or 0
        except Exception:
            self.errors += 1
            raise
        self.accepted += count
        return count

    def tx_snapshot(self):
        # The UART driver can queue bytes. Only mark completion once the
        # hardware reports empty; the host byte fence independently checks them.
        if self.uart.txdone():
            self.completed = self.accepted
        return {"revision": 2, "accepted": self.accepted,
                "completed": self.completed,
                "pending": self.accepted - self.completed,
                "submit_errors": self.errors, "callback_errors": 0,
                "xfer_errors": 0}
