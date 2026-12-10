"""Verify the actual 0021 patch transformation on synthetic pre-patch anchors."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PATCH = Path(__file__).resolve().parents[2] / "firmware" / "patches" / "0021-rp2-rta-core-isolation.sh"


class RtaCoreIsolationTests(unittest.TestCase):
    def test_candidate_replaces_both_gates_and_reserves_transition(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "py"
            root.mkdir()
            header = root / "moddbg.h"
            source = root / "moddbg.c"
            header.write_text("extern volatile uint8_t mp_dbg_rta_enabled;\n"
                              "#define HOOK (mp_dbg_rta_enabled && !mp_dbg_muted)\n")
            source.write_text("if (mp_dbg_rta_enabled && !mp_dbg_muted\n"
                              "    && fun != pump_fun_bc) {\n"
                              "    if (cur_code_state != rta_last_code_state) {\n"
                              "            uint32_t now_us = (uint32_t)mp_hal_ticks_us();\n"
                              "            rta_last_fun_bc = cur_fun_bc;\n"
                              "    }\n}\n")
            subprocess.run(["bash", str(PATCH)], env=dict(os.environ, MPY_DIR=directory),
                           check=True, capture_output=True, text=True)
            h, c = header.read_text(), source.read_text()
            self.assertIn("get_core_num() == 0", h)
            self.assertIn("#define MP_DBG_RTA_ALLOWED() (!mp_dbg_muted)", h)
            self.assertIn("mp_dbg_rta_enabled && MP_DBG_RTA_ALLOWED()", h)
            self.assertIn("mp_dbg_rta_enabled && MP_DBG_RTA_ALLOWED()", c)
            self.assertIn("cur_fun_bc != rta_last_fun_bc", c)
            self.assertLess(c.index("rta_ring_free() < timing_bytes"), c.index("mp_hal_ticks_us()"))
            self.assertIn("dbg_lost += timing_bytes", c)
            # Reapplication must fail rather than silently duplicate code.
            repeated = subprocess.run(["bash", str(PATCH)], env=dict(os.environ, MPY_DIR=directory),
                                      capture_output=True, text=True)
            self.assertNotEqual(repeated.returncode, 0)
