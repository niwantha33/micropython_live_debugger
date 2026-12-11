"""Compile the actual 0026 transformed ring capacity and reservation anchors."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PATCH = Path(__file__).resolve().parents[2] / "firmware" / "patches" / "0026-rp2350-rta-burst-capacity.sh"

SOURCE = """#include <stdint.h>
#include <stddef.h>
#include <assert.h>
#define DBG_RING_SIZE 4096
static uint8_t dbg_ring[DBG_RING_SIZE];
static volatile uint16_t dbg_head, dbg_tail;
static uint32_t dbg_lost;
static const void *rta_last_code_state = NULL;
static unsigned rta_name_used, rta_name_next;
static size_t rta_ring_free(void) {
    uint16_t head = dbg_head, tail = dbg_tail;
    return head >= tail ? DBG_RING_SIZE - (head - tail) - 1 : tail - head - 1;
}
static void reserve(size_t timing_bytes) {
            if (rta_ring_free() < timing_bytes) {
                dbg_lost += timing_bytes;
            }
}
static void reset(void) {
    rta_name_used = 0;
    rta_name_next = 0;
    rta_last_code_state = NULL;
}
typedef unsigned mp_obj_t;
typedef struct { unsigned key, value; } mp_rom_map_elem_t;
#define MP_OBJ_NEW_SMALL_INT(x) (x)
#define mp_obj_new_int_from_uint(x) (x)
#define MP_DEFINE_CONST_FUN_OBJ_0(name, fn) unsigned name
#define MP_ROM_QSTR(x) 0
#define MP_ROM_PTR(x) 0
static const mp_rom_map_elem_t dbg_module_globals_table[] = {
    {0, 0}
};
int main(void) {
    reset();
#ifdef PICO_RP2350
    assert(sizeof(dbg_ring) == 32768);
    assert(m_rta_ring_capacity() == 32767);
    assert(m_rta_ring_revision() == 1);
    dbg_head = 12000;
    reserve(22);
    assert(dbg_lost == 0);
    assert(m_rta_ring_reservation_peak() == 12022);
    dbg_head = 32760;
    reserve(22);
    assert(dbg_lost == 22);
    assert(m_rta_ring_reservation_peak() == 32760);
    dbg_tail = 32760;
    dbg_head = 10;
    assert(rta_ring_free() == 32749);
    reserve(22);
    assert(dbg_lost == 22);
    reset();
    assert(m_rta_ring_reservation_peak() == 0);
#elif defined(PICO_RP2040)
    assert(sizeof(dbg_ring) == 16384);
    assert(m_rta_ring_capacity() == 16383);
    assert(m_rta_ring_revision() == 1);
    // A full 64-iteration burst plus non-target traffic must fit.
    dbg_head = 8192;
    reserve(22);
    assert(dbg_lost == 0);
    assert(m_rta_ring_reservation_peak() == 8214);
    dbg_head = 16376;
    reserve(22);
    assert(dbg_lost == 22);
    assert(m_rta_ring_reservation_peak() == 16376);
    dbg_tail = 16376;
    dbg_head = 10;
    assert(rta_ring_free() == 16365);
    reserve(22);
    assert(dbg_lost == 22);
    reset();
    assert(m_rta_ring_reservation_peak() == 0);
#else
    assert(sizeof(dbg_ring) == 4096);
    dbg_head = 4090;
    reserve(22);
    assert(dbg_lost == 22);
#endif
    return 0;
}
"""


class BurstCapacityTests(unittest.TestCase):
    def test_capacity_wrap_reservation_and_unchanged_legacy_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "py" / "moddbg.c"
            source.parent.mkdir()
            source.write_text(SOURCE)
            env = dict(os.environ, MPY_DIR=directory)
            subprocess.run(["bash", str(PATCH)], env=env, check=True)
            for flags in (["-DPICO_RP2350=1"], ["-DPICO_RP2040=1"], []):
                binary = root / "fixture"
                subprocess.run(["cc", "-std=c99", *flags, str(source),
                                "-o", str(binary)], check=True)
                subprocess.run([str(binary)], check=True)
            repeated = subprocess.run(["bash", str(PATCH)], env=env,
                                      capture_output=True)
            self.assertNotEqual(repeated.returncode, 0)
