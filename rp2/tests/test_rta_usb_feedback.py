"""Exercise the 0025 source transformation and the generated callback in C."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

PATCH = Path(__file__).resolve().parents[2] / "firmware/patches/0025-rp2-rta-usb-feedback.sh"


class RtaUsbFeedbackTests(unittest.TestCase):
    def test_callback_guard_normal_nested_exception_and_non_main_core(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "py").mkdir()
            (root / "shared/tinyusb").mkdir(parents=True)
            header = root / "py/moddbg.h"
            source = root / "py/moddbg.c"
            usb = root / "shared/tinyusb/mp_usbd_runtime.c"
            header.write_text(
                "extern volatile uint8_t mp_dbg_rta_enabled;\n"
                "#define MP_DBG_RTA_ALLOWED() (get_core_num() == 0)\n")
            source.write_text(
                "volatile uint8_t mp_dbg_rta_enabled = 0;\n"
                "static const mp_rom_map_elem_t dbg_module_globals_table[] = {\n};\n")
            usb.write_text(
                "#if MICROPY_HW_ENABLE_USB_RUNTIME_DEVICE\n"
                "static mp_obj_t usbd_callback_function_n(mp_obj_t fun, size_t n_args, const mp_obj_t *args) {\n"
                "    nlr_buf_t nlr;\n"
                "    if (nlr_push(&nlr) == 0) {\n"
                "        mp_obj_t ret = mp_call_function_n_kw(fun, n_args, 0, args);\n"
                "        nlr_pop();\n"
                "        return ret;\n"
                "    } else {\n"
                "        usbd_pend_exception(MP_OBJ_FROM_PTR(nlr.ret_val));\n"
                "        return MP_OBJ_NULL;\n"
                "    }\n}\n#endif\n")
            subprocess.run(["bash", str(PATCH)], env=dict(os.environ, MPY_DIR=directory),
                           check=True, capture_output=True, text=True)
            self.assertIn("MP_QSTR_rta_transport_revision", source.read_text())
            self.assertIn("MP_QSTR_rta_usb_callbacks", source.read_text())
            harness = root / "test.c"
            harness.write_text(r"""
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#define PICO_RP2350 1
#define MICROPY_HW_ENABLE_USB_RUNTIME_DEVICE 1
typedef uintptr_t mp_obj_t;
typedef struct { void *ret_val; } nlr_buf_t;
#define MP_OBJ_NULL 0
#define MP_OBJ_FROM_PTR(p) ((mp_obj_t)(p))
static unsigned core;
static unsigned fail_next;
static unsigned exceptions;
static unsigned get_core_num(void) { return core; }
volatile uint8_t mp_dbg_rta_enabled = 1;
volatile uint32_t mp_dbg_rta_usb_depth = 0;
volatile uint32_t mp_dbg_rta_usb_callbacks = 0;
static int nlr_push(nlr_buf_t *n) {
    n->ret_val = (void *)1;
    if (fail_next) { fail_next = 0; return 1; }
    return 0;
}
static void nlr_pop(void) {}
static void usbd_pend_exception(mp_obj_t e) {
    assert(e == 1);
    ++exceptions;
}
static mp_obj_t mp_call_function_n_kw(mp_obj_t, size_t, size_t, const mp_obj_t *);
#include "shared/tinyusb/mp_usbd_runtime.c"
static mp_obj_t mp_call_function_n_kw(mp_obj_t fun, size_t n, size_t kw, const mp_obj_t *a) {
    (void)n; (void)kw; (void)a;
    assert(!MP_DBG_RTA_ALLOWED());
    if (core == 0) {
        assert(mp_dbg_rta_usb_depth > 0);
        if (fun == 1) {
            assert(mp_dbg_rta_usb_depth == 1);
            assert(usbd_callback_function_n(2, 0, NULL) == 42);
            assert(mp_dbg_rta_usb_depth == 1);
            fail_next = 1;
            assert(usbd_callback_function_n(2, 0, NULL) == MP_OBJ_NULL);
            assert(mp_dbg_rta_usb_depth == 1);
        }
        if (fun == 2) assert(mp_dbg_rta_usb_depth == 2);
    } else {
        assert(mp_dbg_rta_usb_depth == 0);
    }
    return 42;
}
int main(void) {
    assert(MP_DBG_RTA_ALLOWED());
    assert(usbd_callback_function_n(1, 0, NULL) == 42);
    assert(exceptions == 1 && mp_dbg_rta_usb_callbacks == 3);
    assert(mp_dbg_rta_usb_depth == 0 && MP_DBG_RTA_ALLOWED());
    fail_next = 1;
    assert(usbd_callback_function_n(1, 0, NULL) == MP_OBJ_NULL);
    assert(exceptions == 2 && mp_dbg_rta_usb_callbacks == 4);
    assert(mp_dbg_rta_usb_depth == 0 && MP_DBG_RTA_ALLOWED());
    mp_dbg_rta_enabled = 0;
    assert(usbd_callback_function_n(3, 0, NULL) == 42);
    assert(mp_dbg_rta_usb_callbacks == 4);
    mp_dbg_rta_enabled = 1;
    core = 1;
    assert(usbd_callback_function_n(3, 0, NULL) == 42);
    assert(mp_dbg_rta_usb_callbacks == 4 && mp_dbg_rta_usb_depth == 0);
    assert(!MP_DBG_RTA_ALLOWED());
    return 0;
}
""")
            executable = root / "test"
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            "-I", directory, str(harness), "-o", str(executable)],
                           check=True, capture_output=True, text=True)
            subprocess.run([str(executable)], check=True, capture_output=True, text=True)
            repeat = subprocess.run(["bash", str(PATCH)], env=dict(os.environ, MPY_DIR=directory),
                                    capture_output=True, text=True)
            self.assertNotEqual(repeat.returncode, 0)
