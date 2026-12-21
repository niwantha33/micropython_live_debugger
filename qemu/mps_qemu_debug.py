"""MPS QEMU source debugger: native VM line events over AN385 UART1.
No background thread, no source rewriting, no debugger eval or register writes.
The ordinary UART0 REPL is retained. Explicitly invoke serve() from raw REPL.
"""
import sys
import time
import json

PROTOCOL = 1
SOURCE = "mps_user.py"
MAX_FRAME = 65536
MAX_SOURCE = 32768
MAX_BREAKPOINTS = 64
LEASE_MS = 12000
UART1 = 0x40005000

class Cancelled(BaseException):
    pass

class Wire:
    def __init__(self, mem):
        self.mem = mem
        self.buf = bytearray()
        self.discard = False
        mem[UART1 + 16] = 16
        mem[UART1 + 8] = 3

    def poll(self, limit=512):
        # CMSDK UART: RXFULL=bit1, TXFULL=bit0. QEMU chardev applies
        # backpressure until DATA is read. Keep the receive buffer bounded.
        for _ in range(limit):
            if not self.mem[UART1 + 4] & 2:
                break
            byte = self.mem[UART1] & 255
            if byte == 10:
                if self.discard:
                    self.buf = bytearray()
                    self.discard = False
                    continue
                raw = self.buf
                self.buf = bytearray()
                try:
                    return json.loads(raw.decode())
                except ValueError:
                    return {}
            if not self.discard:
                if len(self.buf) >= MAX_FRAME:
                    self.buf = bytearray()
                    self.discard = True
                else:
                    self.buf.append(byte)
        return None

    def send(self, message):
        payload = (json.dumps(message) + "\n").encode()
        if len(payload) > MAX_FRAME:
            raise ValueError("debug message exceeds limit")
        start = time.ticks_ms()
        for byte in payload:
            while self.mem[UART1 + 4] & 1:
                if time.ticks_diff(time.ticks_ms(), start) > 5000:
                    raise Cancelled("debug UART write timeout")
            self.mem[UART1] = byte

def preview(value):
    # Never invoke user repr, properties, iteration or arbitrary expressions.
    kind = type(value)
    if kind is str:
        return repr(value[:48]) + ("..." if len(value) > 48 else "")
    if kind is bytes:
        return repr(value[:32]) + ("..." if len(value) > 32 else "")
    if value is None or kind is bool or kind is float:
        return repr(value)
    if kind is int:
        # Limit decimal conversion of pathological big integers.
        if -1000000000000000000 <= value <= 1000000000000000000:
            return str(value)
        return "<large int>"
    if kind is list or kind is tuple or kind is dict or kind is set:
        return "<container length %d>" % len(value)
    return "<object>"

def values(mapping):
    out = []
    if type(mapping) is not dict:
        return out
    for name in mapping:
        if type(name) is str and not name.startswith("__"):
            out.append({"name": name[:48], "value": preview(mapping[name])})
            if len(out) == 12:
                break
    return out

def frames(frame):
    result = []
    traversed = 0
    while frame is not None and len(result) < 8 and traversed < 128:
        traversed += 1
        code = frame.f_code
        if code.co_filename == SOURCE:
            loc = frame.f_globals if code.co_name == "<module>" else frame.f_locals
            result.append({"name": code.co_name[:48], "line": frame.f_lineno,
                           "locals": values(loc), "globals": values(frame.f_globals)})
        frame = frame.f_back
    return result

def depth(frame):
    count = 0
    traversed = 0
    while frame is not None and traversed < 128:
        traversed += 1
        if frame.f_code.co_filename == SOURCE:
            count += 1
        frame = frame.f_back
    return count

def executable_lines(code, result=None, level=0):
    if result is None:
        result = set()
    if level > 32:
        raise ValueError("source nesting limit")
    if not hasattr(code, "co_lines"):
        raise ValueError("compiler line metadata unavailable")
    # Native/ASM code has no Python line events. On candidate firmware the
    # added property identifies its kind; CPython test fixtures default true.
    if not getattr(code, "mps_is_bytecode", True):
        return result
    for start, end, line in code.co_lines():
        if end > start and type(line) is int and line > 0:
            result.add(line)
    for child in code.co_consts:
        if hasattr(child, "co_lines"):
            executable_lines(child, result, level + 1)
    return result

class Debugger:
    def __init__(self, wire, clock=time):
        self.wire = wire
        self.clock = clock
        self.last = clock.ticks_ms()
        self.session = None
        self.breakpoints = set()
        self.lines = set()
        self.mode = "continue"
        self.step_depth = 0
        self.pause_requested = False
        self.running = False

    def emit(self, kind, **data):
        data["event"] = kind
        data["session"] = self.session
        self.wire.send(data)

    def reply(self, req, **data):
        data["id"] = req["id"]
        data["session"] = self.session
        self.wire.send(data)

    def expired(self):
        return self.clock.ticks_diff(self.clock.ticks_ms(), self.last) > LEASE_MS

    def check_request(self, req):
        if type(req) is not dict or type(req.get("id")) is not int or req["id"] < 1:
            return False
        return req.get("session") == self.session

    def set_breakpoints(self, requested):
        if type(requested) is not list or len(requested) > MAX_BREAKPOINTS:
            raise ValueError("invalid breakpoint list")
        if any(type(line) is not int or not 1 <= line <= MAX_SOURCE for line in requested):
            raise ValueError("invalid breakpoint line")
        self.breakpoints = set(line for line in requested if line in self.lines)
        return [{"line": line, "verified": line in self.breakpoints} for line in requested]

    def command(self, req, paused=False, current_depth=0):
        if not self.check_request(req):
            return False
        self.last = self.clock.ticks_ms()
        cmd = req.get("command")
        if cmd == "ping":
            self.reply(req, ok=True)
        elif cmd == "stop":
            self.reply(req, ok=True)
            raise Cancelled("stop requested")
        elif cmd == "breakpoints":
            try:
                verified = self.set_breakpoints(req.get("lines"))
                self.reply(req, ok=True, breakpoints=verified)
            except ValueError as exc:
                self.reply(req, ok=False, error=str(exc))
        elif cmd == "pause" and not paused:
            self.pause_requested = True
            self.reply(req, ok=True)
        elif paused and cmd in ("continue", "next", "stepIn", "stepOut"):
            self.mode = cmd
            self.step_depth = current_depth
            self.reply(req, ok=True)
            return True
        else:
            self.reply(req, ok=False, error="command unavailable in current state")
        return False

    def trace(self, frame, event, arg):
        # Global call events select only the exact compiled source identity.
        if frame.f_code.co_filename != SOURCE:
            return None
        if event not in ("line", "opcode"):
            return self.trace
        req = self.wire.poll()
        if req is not None:
            self.command(req)
        if self.expired():
            raise Cancelled("debugger lease expired")
        d = depth(frame)
        should_stop = self.pause_requested or (event == "line" and frame.f_lineno in self.breakpoints)
        if event == "line" and (self.mode == "stepIn" or (self.mode == "next" and d <= self.step_depth) or (self.mode == "stepOut" and d < self.step_depth)):
            reason = "step"
            should_stop = True
        elif self.pause_requested:
            reason = "pause"
        else:
            reason = "breakpoint"
        if should_stop:
            self.pause_requested = False
            self.mode = "continue"
            self.emit("stopped", reason=reason, frames=frames(frame))
            while True:
                req = self.wire.poll()
                if req is not None and self.command(req, True, d):
                    break
                if self.expired():
                    raise Cancelled("debugger lease expired while paused")
                self.clock.sleep_ms(1)
        return self.trace

    def serve(self):
        # The host enters through UART0 raw REPL. No arbitrary UART1 program
        # starts without this explicit invocation and a bounded hello lease.
        code = None
        namespace = {}
        try:
            while not self.expired():
                req = self.wire.poll()
                if req is None:
                    self.clock.sleep_ms(1)
                    continue
                if self.session is None:
                    if type(req) is dict and req.get("command") == "hello" and req.get("protocol") == PROTOCOL and type(req.get("id")) is int:
                        session = req.get("session")
                        if type(session) is str and len(session) == 32 and all(c in "0123456789abcdef" for c in session):
                            self.session = session
                            self.last = self.clock.ticks_ms()
                            self.reply(req, ok=True, protocol=PROTOCOL, target="mps2-an385", source=SOURCE, locals=True)
                    continue
                if not self.check_request(req):
                    continue
                self.last = self.clock.ticks_ms()
                if req.get("command") == "stop":
                    self.command(req)
                elif req.get("command") == "launch":
                    acknowledged = False
                    try:
                        source = req.get("source")
                        if type(source) is not str or not 0 < len(source.encode()) <= MAX_SOURCE:
                            raise ValueError("invalid or oversized Python source")
                        code = compile(source, SOURCE, "exec")
                        self.lines = executable_lines(code)
                        verified = self.set_breakpoints(req.get("lines", []))
                        self.mode = "stepIn" if req.get("stopOnEntry") is True else "continue"
                        namespace = {"__name__": "__main__", "__file__": SOURCE}
                        self.reply(req, ok=True, breakpoints=verified)
                        acknowledged = True
                        self.running = True
                        self.emit("running")
                        sys.settrace(self.trace)
                        try:
                            exec(code, namespace, namespace)
                        finally:
                            sys.settrace(None)
                        self.emit("terminated", reason="completed")
                        return
                    except Cancelled:
                        raise
                    except BaseException as exc:
                        sys.settrace(None)
                        # Do not call user exception repr/str. Emit type only.
                        if not acknowledged:
                            self.reply(req, ok=False, error=type(exc).__name__)
                        self.emit("terminated", reason="error", error=type(exc).__name__)
                        return
                else:
                    self.command(req)
            raise Cancelled("debugger handshake expired")
        except Cancelled:
            sys.settrace(None)
            if self.session is not None:
                try:
                    self.emit("terminated", reason="cancelled")
                except Cancelled:
                    pass
        finally:
            sys.settrace(None)
            self.running = False

def serve():
    from machine import mem32
    Debugger(Wire(mem32)).serve()
