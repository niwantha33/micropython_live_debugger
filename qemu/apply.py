#!/usr/bin/env python3
"""Overlay the pinned upstream QEMU port only. Fail on unexpected anchors."""
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent
REF = (ROOT / "MICROPYTHON_REF").read_text().strip()

def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("non-unique or missing patch anchor: " + old[:120])
    return text.replace(old, new, 1)

def overlay(root):
    root = pathlib.Path(root)
    changes = {}
    def read(name):
        return changes.get(name, (root / name).read_text())
    def patch(name, old, new):
        changes[name] = replace_once(read(name), old, new)
    config = "ports/qemu/mpconfigport.h"
    patch(config, '#define MICROPY_PERSISTENT_CODE_LOAD (1)',
          '''#define MICROPY_PERSISTENT_CODE_LOAD (1)
#if defined(QEMU_SOC_MPS2)
#define MICROPY_PY_SYS_SETTRACE (1)
#define MICROPY_PERSISTENT_CODE_SAVE (1)
#define MICROPY_ENABLE_SOURCE_LINE (1)
#define MICROPY_MPS_QEMU_SOURCE_DEBUG (1)
#endif''')
    # The Studio intentionally disables semihosting. Upstream ARM startup
    # invokes semihosting before enabling UART; that traps on this launch.
    startup = "ports/qemu/mcu/arm/startup.c"
    patch(startup, "    mp_semihosting_init();", """    #if !MICROPY_MPS_QEMU_SOURCE_DEBUG
    mp_semihosting_init();
    #endif""")
    patch(startup, "    mp_semihosting_exit(status);", """    #if !MICROPY_MPS_QEMU_SOURCE_DEBUG
    mp_semihosting_exit(status);
    #else
    (void)status;
    #endif""")
    # Both layouts must remain identical up to the ASM-only tail. Other ports,
    # frozen code, loaded .mpy and native functions get no name metadata.
    name = "py/emitglue.h"
    old = "    mp_bytecode_prelude_t prelude;"
    data = read(name)
    if data.count(old) != 2:
        raise ValueError("unexpected raw-code layouts")
    changes[name] = data.replace(old, old + '''
    #if MICROPY_MPS_QEMU_SOURCE_DEBUG
    uint16_t mps_local_count;
    qstr *mps_local_names;
    uint8_t *mps_local_cells;
    #endif''')
    patch("py/emitbc.c", "            emit->scope->scope_flags);",
          '''            emit->scope->scope_flags);
        #if MICROPY_MPS_QEMU_SOURCE_DEBUG
        // Preserve compiler-authoritative slot/name mapping; not serialized
        // into .mpy, and never interpreted as an operand stack.
        mp_raw_code_t *mps_rc = emit->scope->raw_code;
        size_t mps_count = emit->scope->num_locals;
        mps_rc->mps_local_count = mps_count;
        if (mps_count) {
            mps_rc->mps_local_names = m_new0(qstr, mps_count);
            mps_rc->mps_local_cells = m_new0(uint8_t, mps_count);
            for (size_t i = 0; i < emit->scope->id_info_len; ++i) {
                const id_info_t *id = &emit->scope->id_info[i];
                if ((id->kind == ID_INFO_KIND_LOCAL || id->kind == ID_INFO_KIND_CELL ||
                     id->kind == ID_INFO_KIND_FREE) && id->local_num < mps_count) {
                    mps_rc->mps_local_names[id->local_num] = id->qst;
                    mps_rc->mps_local_cells[id->local_num] =
                        id->kind == ID_INFO_KIND_CELL || id->kind == ID_INFO_KIND_FREE;
                }
            }
        }
        #endif''')
    patch("py/objcode.c", "        case MP_QSTR_co_code:", """        #if MICROPY_MPS_QEMU_SOURCE_DEBUG
        case MP_QSTR_mps_is_bytecode:
            dest[0] = mp_obj_new_bool(rc->kind == MP_CODE_BYTECODE);
            break;
        #endif
        case MP_QSTR_co_code:""")
    patch("py/profile.c", '#include "py/profile.h"', '#include "py/profile.h"\n#include "py/nlr.h"')
    patch("py/profile.c", "if (o->code_state->prev_state) {",
          "if (o->code_state->prev_state && o->code_state->prev_state->frame) {")
    patch("py/profile.c", "        case MP_QSTR_f_globals:",
          '''        #if MICROPY_MPS_QEMU_SOURCE_DEBUG
        case MP_QSTR_f_locals: {
            const mp_raw_code_t *rc = o->code->rc;
            const mp_code_state_t *cs = o->code_state;
            if (rc->mps_local_count > cs->n_state ||
                (rc->mps_local_count && (!rc->mps_local_names || !rc->mps_local_cells))) {
                dest[0] = mp_const_none;
                break;
            }
            mp_obj_t locals = mp_obj_new_dict(0);
            for (size_t i = 0; i < rc->mps_local_count; ++i) {
                qstr name = rc->mps_local_names[i];
                mp_obj_t value = cs->state[cs->n_state - 1 - i];
                if (name == 0 || value == MP_OBJ_NULL) {
                    continue;
                }
                if (rc->mps_local_cells[i]) {
                    value = mp_obj_cell_get(value);
                    if (value == MP_OBJ_NULL) {
                        continue;
                    }
                }
                mp_obj_dict_store(locals, MP_OBJ_NEW_QSTR(name), value);
            }
            dest[0] = locals;
            break;
        }
        #endif
        case MP_QSTR_f_globals:''')
    patch("py/profile.c",
          "    mp_obj_t top = mp_call_function_n_kw(callback, 3, 0, a);",
          '''    mp_obj_t top;
    #if MICROPY_MPS_QEMU_SOURCE_DEBUG
    // Cancellation and a failed trace callback must not poison the next
    // raw-REPL/VM run. Restore the recursion guard before propagating NLR.
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        top = mp_call_function_n_kw(callback, 3, 0, a);
        nlr_pop();
    } else {
        mp_prof_is_executing = false;
        nlr_jump(nlr.ret_val);
    }
    #else
    top = mp_call_function_n_kw(callback, 3, 0, a);
    #endif''')
    # A one-line Python loop may never produce another LINE event. Poll
    # bounded transport work at a low opcode cadence on traced frames,
    # without synthesizing line breakpoints or step completion.
    patch("py/profile.c", """        top = mp_prof_callback_invoke(callback, args);
    }

    // SETTRACE event RETURN""", """        top = mp_prof_callback_invoke(callback, args);
    }
    #if MICROPY_MPS_QEMU_SOURCE_DEBUG
    else if (callback != MP_OBJ_NULL) {
        static uint32_t mps_opcode_count;
        if ((++mps_opcode_count & 63) == 0) {
            args->event = MP_OBJ_NEW_QSTR(MP_QSTR_opcode);
            top = mp_prof_callback_invoke(callback, args);
        }
    }
    #endif

    // SETTRACE event RETURN""")
    # Do not modify the regular UART0 REPL; the frozen controller uses UART1.
    for name, contents in changes.items():
        (root / name).write_text(contents)
    target = root / "ports/qemu/mps_source_debug"
    target.mkdir(exist_ok=False)
    shutil.copyfile(ROOT / "mps_qemu_debug.py", target / "mps_qemu_debug.py")
    shutil.copyfile(ROOT / "manifest.py", target / "manifest.py")

def main():
    root = pathlib.Path(sys.argv[1]).resolve()
    revision = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    if revision != REF:
        raise SystemExit("Wrong MicroPython source revision: " + revision)
    if subprocess.check_output(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"], text=True).strip():
        raise SystemExit("MicroPython checkout must be clean")
    overlay(root)

if __name__ == "__main__":
    main()
