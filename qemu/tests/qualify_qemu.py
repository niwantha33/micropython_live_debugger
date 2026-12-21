#!/usr/bin/env python3
"""Fail-closed integration qualification using real Cortex-M3 firmware/QEMU."""
import json
import pathlib
import re
import secrets
import socket
import subprocess
import sys
import time

def ports():
    listeners = [socket.socket() for _ in range(3)]
    try:
        for s in listeners:
            s.bind(("127.0.0.1", 0))
        return [s.getsockname()[1] for s in listeners]
    finally:
        for s in listeners:
            s.close()

def connect(port, child):
    end = time.monotonic() + 10
    while time.monotonic() < end:
        if child.poll() is not None:
            raise RuntimeError("QEMU exited")
        try:
            s = socket.create_connection(("127.0.0.1", port), timeout=0.2)
            s.settimeout(10)
            return s
        except OSError:
            time.sleep(0.05)
    raise TimeoutError("QEMU port not ready")

def until(sock, marker):
    data = bytearray()
    end = time.monotonic() + 10
    while marker not in data:
        if len(data) > 65536 or time.monotonic() > end:
            raise RuntimeError("UART0 response exceeded bound")
        try:
            chunk = sock.recv(1)
        except TimeoutError as exc:
            raise TimeoutError("UART0 waiting for %r; received %r" % (marker, bytes(data[-256:]))) from exc
        if not chunk:
            raise EOFError("UART0 closed")
        data.extend(chunk)
    return bytes(data)

class JsonPeer:
    def __init__(self, sock):
        self.sock = sock
        self.reader = sock.makefile("rb")
    def send(self, message):
        self.sock.sendall(json.dumps(message).encode() + b"\n")
    def recv(self):
        line = self.reader.readline(65537)
        if not line or not line.endswith(b"\n"):
            raise RuntimeError("Incomplete/oversized protocol frame")
        return json.loads(line)
    def close(self):
        self.reader.close()
        self.sock.close()

class DebugPeer:
    def __init__(self, peer):
        self.peer = peer
        self.session = secrets.token_hex(16)
        self.id = 0
    def request(self, command, expected=True, **fields):
        self.id += 1
        self.peer.send(dict(id=self.id, session=self.session, command=command, **fields))
        result = self.peer.recv()
        assert result.get("id") == self.id and result.get("session") == self.session and result.get("ok") is expected, result
        return result
    def event(self, kind):
        result = self.peer.recv()
        assert result.get("event") == kind and result.get("session") == self.session, result
        return result

def main(elf):
    assert pathlib.Path(elf).is_file()
    repl_port, debug_port, qmp_port = ports()
    name = "mps-" + secrets.token_hex(8)
    child = subprocess.Popen(["qemu-system-arm", "-machine", "mps2-an385", "-cpu", "cortex-m3",
        "-name", name, "-kernel", elf, "-serial", f"tcp:127.0.0.1:{repl_port},server,nowait",
        "-serial", f"tcp:127.0.0.1:{debug_port},server,nowait", "-qmp",
        f"tcp:127.0.0.1:{qmp_port},server=on,wait=off", "-nographic", "-monitor", "null",
        "-semihosting-config", "enable=off"])
    peers = []
    try:
        qmp = JsonPeer(connect(qmp_port, child)); peers.append(qmp)
        assert "QMP" in qmp.recv()
        def monitor(cmd, args=None):
            qmp.send(dict(execute=cmd, arguments=args or {}, id=1))
            for _ in range(32):
                result = qmp.recv()
                if result.get("id") == 1:
                    assert "return" in result, result
                    return result["return"]
            raise RuntimeError("No QMP response")
        monitor("qmp_capabilities")
        assert monitor("query-name")["name"] == name
        def led(expected):
            raw = monitor("human-monitor-command", {"command-line": "xp /1wx 0x40028000"})
            match = re.search(r"40028000:\s+0x([0-9a-f]+)", raw, re.I)
            assert match and int(match[1], 16) & 1 == expected, raw
        repl = connect(repl_port, child); peers.append(repl)
        peer = JsonPeer(connect(debug_port, child)); peers.append(peer)
        def start():
            repl.sendall(b"\r\x03\x03")
            time.sleep(.1)
            repl.sendall(b"\x01")
            until(repl, b"raw REPL; CTRL-B to exit\r\n>")
            repl.sendall(b"import mps_qemu_debug; mps_qemu_debug.serve()\x04")
            until(repl, b"OK")
            d = DebugPeer(peer)
            hello = d.request("hello", protocol=1)
            assert hello["target"] == "mps2-an385" and hello["locals"] is True
            return d
        d = start()
        source = ("from machine import mem32\n"
                  "def inner(x):\n"
                  "    y=x+1\n"
                  "    return y\n"
                  "def outer():\n"
                  "    a=5\n"
                  "    b=inner(a)\n"
                  "    mem32[0x40028000]=1\n"
                  "    c=b+1\n"
                  "    mem32[0x40028000]=0\n"
                  "    return c\n"
                  "result=outer()\n"
                  "print(result)\n")
        reply = d.request("launch", source=source, lines=[7,9,11,999])
        assert [b["verified"] for b in reply["breakpoints"]] == [True, True, True, False]
        d.event("running")
        def stopped(line):
            stop = d.event("stopped")
            frame = stop["frames"][0]
            assert frame["line"] == line, stop
            return {v["name"]: v["value"] for v in frame["locals"]}
        assert stopped(7)["a"] == "5"
        led(0)
        d.request("stepIn"); assert stopped(3)["x"] == "5"
        d.request("next"); assert stopped(4)["y"] == "6"
        d.request("stepOut"); assert stopped(8)["b"] == "6"
        d.request("continue"); stopped(9); led(1)
        d.request("continue"); stopped(11); led(0)
        d.request("continue"); assert d.event("terminated")["reason"] == "completed"
        assert b"7" in until(repl, b"\x04\x04>")
        print("QFW-02 native Python breakpoints, stack locals, stepping, UART output and FPGAIO LED: PASS")
        d = start()
        d.request("launch", source="x=1\nx=2\n", lines=[], stopOnEntry=True)
        d.event("running"); stopped(1); d.request("ping"); d.request("stop")
        assert d.event("terminated")["reason"] == "cancelled"
        until(repl, b"\x04\x04>")
        d = start()
        d.request("launch", source="print(123)\n", lines=[])
        d.event("running"); assert d.event("terminated")["reason"] == "completed"
        assert b"123" in until(repl, b"\x04\x04>")
        print("QFW-03 stop, heartbeat, restart and raw REPL recovery: PASS")
        d = start()
        closure = "def outer():\n    x=7\n    def inner():\n        y=x+1\n        return y\n    return inner()\nouter()\n"
        d.request("launch", source=closure, lines=[5])
        d.event("running")
        stop = d.event("stopped")
        assert stop["frames"][0]["line"] == 5 and stop["frames"][0]["name"] == "inner", stop
        local = {v["name"]: v["value"] for v in stop["frames"][0]["locals"]}
        assert local["x"] == "7" and local["y"] == "8", local
        assert any(f["name"] == "outer" for f in stop["frames"][1:]), stop
        peer.send(dict(id=999, session="f"*32, command="continue"))
        d.request("ping")
        assert d.request("breakpoints", lines=[6,999])["breakpoints"] == [{"line": 6, "verified": True}, {"line":999, "verified":False}]
        d.request("breakpoints", lines=[])
        d.request("continue")
        assert d.event("terminated")["reason"] == "completed"
        until(repl, b"\x04\x04>")
        print("QFW-04 closure values, nested call stack, live breakpoint changes, foreign session rejection: PASS")
        d = start()
        d.request("launch", expected=False, source="def :\n", lines=[])
        assert d.event("terminated")["reason"] == "error"
        until(repl, b"\x04\x04>")
        d = start()
        d.request("launch", source="x=0\nwhile True: x+=1\n", lines=[])
        d.event("running"); d.request("pause")
        assert d.event("stopped")["reason"] == "pause"
        d.request("continue"); d.request("stop")
        assert d.event("terminated")["reason"] == "cancelled"
        until(repl, b"\x04\x04>")
        print("QFW-05 compile error recovery, running pause/continue/stop in one-line loop: PASS")
        d = start()
        d.request("launch", source="x=1\nx=2\n", lines=[1])
        d.event("running"); d.event("stopped")
        peer.sock.settimeout(20)
        assert d.event("terminated")["reason"] == "cancelled"
        peer.sock.settimeout(10)
        until(repl, b"\x04\x04>")
        print("QFW-06 abandoned debugger lease expiry and REPL recovery: PASS")
        monitor("stop")
        status = monitor("query-status")
        assert status["running"] is False
        regs = monitor("human-monitor-command", {"command-line":"info registers"})
        assert all(re.search(r"\bR0?%d=" % i, regs, re.I) for i in range(16)), regs
        led(0)
        monitor("cont")
        assert monitor("query-status")["running"] is True
        print("QFW-07 QMP CPU register visibility, halt/resume and LED persistence: PASS")
    finally:
        for peer in reversed(peers):
            peer.close()
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
    print("QEMU FIRMWARE QUALIFICATION: PASS")

if __name__ == "__main__":
    main(sys.argv[1])
