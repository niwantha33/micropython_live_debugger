import importlib.util
import pathlib
import unittest

spec = importlib.util.spec_from_file_location("mps_qemu_debug", pathlib.Path(__file__).parents[1] / "mps_qemu_debug.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

TOKEN = "a" * 32

class Clock:
    def __init__(self):
        self.ms = 0
    def ticks_ms(self):
        return self.ms
    def ticks_diff(self, a, b):
        return a - b
    def sleep_ms(self, ms):
        self.ms += ms

class Wire:
    def __init__(self, commands, on_stop=None):
        self.commands = commands[:]
        self.output = []
        self.on_stop = on_stop
        self.stops = 0
    def poll(self):
        return self.commands.pop(0) if self.commands else None
    def send(self, value):
        self.output.append(value)
        if value.get("event") == "stopped":
            self.stops += 1
            if self.on_stop:
                self.commands += self.on_stop(self.stops)

def request(i, cmd, **kw):
    return dict(id=i, command=cmd, session=TOKEN, **kw)

def launch(source, lines, on_stop, **kw):
    wire = Wire([request(1, "hello", protocol=1), request(2, "launch", source=source, lines=lines, **kw)], on_stop)
    d = m.Debugger(wire, Clock())
    d.serve()
    return wire.output

class DebuggerTests(unittest.TestCase):
    def test_true_line_events_and_compiler_locals_step_in_out_over(self):
        code = "def inner(x):\n    y = x + 1\n    return y\ndef outer():\n    a = 5\n    b = inner(a)\n    c = b + 1\n    return c\nresult = outer()\n"
        commands = ["stepIn", "next", "stepOut", "continue"]
        out = launch(code, [6, 999], lambda n: [request(10+n, commands[n-1])] if n <= len(commands) else [])
        stops = [x for x in out if x.get("event") == "stopped"]
        self.assertEqual([x["frames"][0]["line"] for x in stops], [6, 2, 3, 7])
        self.assertEqual(dict((v["name"], v["value"]) for v in stops[2]["frames"][0]["locals"])["y"], "6")
        verify = next(x for x in out if x.get("id") == 2)
        self.assertEqual([b["verified"] for b in verify["breakpoints"]], [True, False])
        self.assertEqual(out[-1]["reason"], "completed")
    def test_stop_at_entry_releases_vm_and_next_session_runs(self):
        out = launch("x=1\nx=2\n", [], lambda n: [request(3, "stop")], stopOnEntry=True)
        self.assertEqual(out[-1]["reason"], "cancelled")
        out2 = launch("x=3\n", [], None)
        self.assertEqual(out2[-1]["reason"], "completed")
    def test_paused_heartbeat_timeout(self):
        out = launch("x=1\nx=2\n", [1], None)
        self.assertEqual(out[-1]["reason"], "cancelled")
    def test_wrong_session_cannot_resume(self):
        wrong = request(4, "continue")
        wrong["session"] = "b" * 32
        out = launch("x=1\n", [1], lambda n: [wrong, request(5, "stop")])
        self.assertFalse(any(x.get("id") == 4 for x in out))
        self.assertEqual(out[-1]["reason"], "cancelled")
    def test_safe_value_summary_does_not_call_user_repr(self):
        class Evil:
            def __repr__(self):
                raise AssertionError("user code executed")
        self.assertEqual(m.preview(Evil()), "<object>")
        self.assertEqual(m.preview(1 << 10000), "<large int>")
        self.assertEqual(m.preview([Evil()]), "<container length 1>")
    def test_compile_error_not_false_success(self):
        out = launch("def :\n", [], None)
        self.assertEqual(out[-1]["reason"], "error")
        self.assertFalse(any(x.get("id") == 2 and x.get("ok") for x in out))
    def test_closure_locals_are_actual_values(self):
        code = "def outer():\n    x=7\n    def inner():\n        y=x+1\n        return y\n    return inner()\nouter()\n"
        out = launch(code, [5], lambda n: [request(4, "continue")])
        stop = next(x for x in out if x.get("event") == "stopped")
        self.assertEqual(dict((v["name"], v["value"]) for v in stop["frames"][0]["locals"])["x"], "7")
    def test_oversized_and_invalid_breakpoints_fail_closed(self):
        out = launch("x=1\n", [True], None)
        self.assertEqual(out[-1]["reason"], "error")
        out = launch("x=1\n" * 10000, [], None)
        self.assertEqual(out[-1]["reason"], "error")

if __name__ == "__main__":
    unittest.main()
