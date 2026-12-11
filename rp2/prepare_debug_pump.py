"""Patch the hash-verified protocol-v5 pump for this frozen candidate only."""
from pathlib import Path
import sys

p = Path(sys.argv[1])
s = p.read_text()
def once(old, new):
    global s
    if s.count(old) != 1:
        raise SystemExit("pump integrity: unexpected anchor " + old[:80])
    s = s.replace(old, new, 1)

once("continues = 0\n", """continues = 0
# Separate transport identity; wire command and handshake stay protocol v5.
PUMP_TRANSPORT_REVISION = 2
trace_drained = 0
trace_written = 0
trace_dropped = 0
reply_dropped = 0


def _write_all(cdc, data):
    # One producer; finish the current frame/chunk before sending another.
    written = 0
    retries = 0
    while written < len(data) and _running:
        try:
            if not (cdc.is_open() and cdc.dtr):
                break
            count = cdc.write(data[written:])
            if count:
                written += count
                retries = 0
                continue
        except OSError:
            pass
        except Exception:
            break
        retries += 1
        if retries > 100:
            break
        time.sleep_ms(1)
    return written


def _write_reply(cdc, frame):
    global reply_dropped
    reply_dropped += len(frame) - _write_all(cdc, frame)


def transport_snapshot():
    return {"revision": PUMP_TRANSPORT_REVISION, "trace_drained": trace_drained,
            "trace_written": trace_written, "trace_dropped": trace_dropped,
            "reply_dropped": reply_dropped}
""")
once("    global _running, bytes_in, cmds, continues\n",
     "    global _running, bytes_in, cmds, continues\n"
     "    global trace_drained, trace_written, trace_dropped\n")
start = s.index("            chunks += 1\n")
end = s.index("\n        try:\n            inc = cdc.read(64)", start)
old = s[start:end]
if "data[written:]" not in old or "retries > 100" not in old:
    raise SystemExit("unexpected trace write loop")
s = s[:start] + """            chunks += 1
            trace_drained += len(data)
            sent = _write_all(cdc, data)
            trace_written += sent
            trace_dropped += len(data) - sent
""" + s[end:]
if s.count("cdc.write(frame)") != 15:
    raise SystemExit("unexpected reply writer count: %d" % s.count("cdc.write(frame)"))
s = s.replace("cdc.write(frame)", "_write_reply(cdc, frame)")
p.write_text(s)
