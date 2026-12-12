/* SPDX-License-Identifier: MIT */
#include "py/runtime.h"
#include "py/mphal.h"
#include "py/mpthread.h"
#include "py/objstr.h"
#include <string.h>
#include "uart.h"
#include "usb_serial_jtag.h"
#include "mps_mux.h"
#include "mps_mux_port.h"
#ifdef MPS_MUX_WITH_DEBUGGER
extern void mps_mux_dbg_abort(void);
#endif

#if !MICROPY_PY_THREAD_GIL
#error "Serial mux port requires the ESP32 VM GIL"
#endif
#if (MICROPY_HW_ESP_USB_SERIAL_JTAG + MICROPY_HW_ENABLE_UART_REPL) != 1 || MICROPY_HW_USB_CDC
#error "Serial mux candidate requires exactly one physical serial REPL"
#endif

volatile bool mps_mux_port_owned;
volatile bool mps_mux_rx_overflow;
static mps_mux_t session;
static uint16_t tx_seq[4];
/* Credits measure decoded payload bytes, not encoded wire bytes. */
static uint32_t tx_credit[4], rx_credit[4], returned[4];
static uint32_t tx_payload[4], rx_payload[4], credit_waits;
static const uint32_t rx_capacity[4] = {0, 1024, 512, 0};
static uint8_t repl_data[1025], debug_data[513];
static ringbuf_t repl = {repl_data, sizeof(repl_data), 0, 0};
static ringbuf_t debug = {debug_data, sizeof(debug_data), 0, 0};
static bool servicing;
static bool terminal_cleaned;
volatile bool mps_mux_port_debug_active;

/* Called under GIL. Do not use mp_hal_stdout_tx_strn here (recursion).
 * Return the number admitted to the physical driver, not host receipt. */
static bool send_frame(uint8_t ch, const uint8_t *data, size_t n) {
    uint8_t wire[MPS_MUX_WIRE_MAX];
    size_t count = mps_mux_encode(ch, tx_seq[ch], data, n, wire);
    if (!count) return false;
    #if MICROPY_HW_ESP_USB_SERIAL_JTAG
    size_t sent = usb_serial_jtag_tx_strn((const char *)wire, count);
    #else
    size_t sent = (size_t)uart_stdout_tx_strn((const char *)wire, count);
    #endif
    if (sent != count) return false;
    ++tx_seq[ch];
    return true;
}

static void cleanup_terminal(void) {
    mps_mux_port_debug_active = false;
    if (!terminal_cleaned) {
        terminal_cleaned = true;
        #ifdef MPS_MUX_WITH_DEBUGGER
        mps_mux_dbg_abort();
        #endif
    }
    ringbuf_reset(&repl);
    ringbuf_reset(&debug);
}

static void latch_fault(void) {
    if (session.state != MPS_MUX_FAULT) ++session.errors;
    session.state = MPS_MUX_FAULT;
    cleanup_terminal();
}

static bool grant(uint8_t ch, uint32_t n) {
    if (!n || n > 65535u || rx_credit[ch] + n > rx_capacity[ch]) return false;
    uint8_t msg[4] = {MPS_MUX_CREDIT, ch, (uint8_t)n, (uint8_t)(n >> 8)};
    if (!send_frame(MPS_MUX_CONTROL, msg, sizeof(msg))) return false;
    rx_credit[ch] += n;
    return true;
}

static bool deliver(void *arg, uint8_t ch, const uint8_t *data, size_t n) {
    (void)arg;
    if (ch == MPS_MUX_CONTROL) {
        if (data[0] == MPS_MUX_CREDIT) {
            uint8_t target = data[1];
            uint32_t amount = (uint32_t)data[2] | ((uint32_t)data[3] << 8);
            if (tx_credit[target] + amount > 65535u) return false;
            tx_credit[target] += amount;
        }
        /* Echo every control request. HELLO advertises initial RX capacity. */
        if (!send_frame(ch, data, n)) return false;
        if (data[0] == MPS_MUX_HELLO) {
            return grant(MPS_MUX_REPL, rx_capacity[MPS_MUX_REPL]) &&
                   grant(MPS_MUX_DEBUG, rx_capacity[MPS_MUX_DEBUG]);
        }
        return true;
    }
    ringbuf_t *q = ch == MPS_MUX_REPL ? &repl : &debug;
    if (ringbuf_free(q) < n || rx_credit[ch] < n) return false;
    rx_credit[ch] -= n;
    rx_payload[ch] += n;
    for (size_t i = 0; i < n; ++i) {
        if (ch == MPS_MUX_REPL && data[i] == mp_interrupt_char) {
            mp_sched_keyboard_interrupt();
            ++returned[ch];
        } else {
            (void)ringbuf_put(q, data[i]);
        }
    }
    /* Acknowledge physical ingress only after whole-frame admission.
       Host sends no second frame until this acknowledgement. */
    uint16_t seq = session.expected_rx[ch];
    uint8_t ack[4] = {MPS_MUX_ACK, ch, (uint8_t)seq, (uint8_t)(seq >> 8)};
    return send_frame(MPS_MUX_CONTROL, ack, sizeof(ack));
}

void mps_mux_port_service(void) {
    if (!mps_mux_port_owned || servicing) return;
    servicing = true;
    #if MICROPY_HW_ESP_USB_SERIAL_JTAG
    usb_serial_jtag_poll_rx();
    #endif
    uint32_t now = (uint32_t)mp_hal_ticks_ms();
    if (mps_mux_rx_overflow) latch_fault();
    mps_mux_poll(&session, now);
    /* Bound work per poll; physical ring is the sole ingress queue.
       CLOSED/FAULT bytes are consumed and discarded, never raw Python. */
    for (size_t i = 0; i < 256; ++i) {
        int b = ringbuf_get(&stdin_ringbuf);
        if (b < 0) break;
        uint8_t byte = (uint8_t)b;
        mps_mux_feed(&session, &byte, 1, now, deliver, NULL);
    }
    if (session.state == MPS_MUX_CLOSED || session.state == MPS_MUX_FAULT) {
        cleanup_terminal();
    } else if (session.state == MPS_MUX_ACTIVE) {
        mps_mux_port_debug_active = true;
        /* Return consumed credit in batches, or when a queue becomes empty. */
        for (uint8_t ch = MPS_MUX_REPL; ch <= MPS_MUX_DEBUG; ++ch) {
            ringbuf_t *q = ch == MPS_MUX_REPL ? &repl : &debug;
            if (returned[ch] && (returned[ch] >= MPS_MUX_MAX_PAYLOAD || !ringbuf_avail(q))) {
                if (!grant(ch, returned[ch])) { latch_fault(); break; }
                returned[ch] = 0;
            }
        }
    }
    servicing = false;
}

int mps_mux_port_repl_get(void) {
    mps_mux_port_service();
    int b = session.state == MPS_MUX_ACTIVE ? ringbuf_get(&repl) : -1;
    if (b >= 0) ++returned[MPS_MUX_REPL];
    return b;
}

bool mps_mux_port_repl_ready(void) {
    mps_mux_port_service();
    return session.state == MPS_MUX_ACTIVE && ringbuf_avail(&repl) != 0;
}

static size_t send_data(uint8_t ch, const uint8_t *data, size_t len) {
    size_t done = 0;
    while (done < len) {
        mps_mux_port_service();
        if (session.state != MPS_MUX_ACTIVE) break;
        size_t n = len - done;
        if (n > MPS_MUX_MAX_PAYLOAD) n = MPS_MUX_MAX_PAYLOAD;
        /* Service control between bounded frames, and wait without holding
           the GIL if the peer has no receive credit. */
        uint32_t start = (uint32_t)mp_hal_ticks_ms();
        while (session.state == MPS_MUX_ACTIVE && tx_credit[ch] == 0) {
            ++credit_waits;
            if ((uint32_t)mp_hal_ticks_ms() - start >= 1800u) { latch_fault(); break; }
            mp_hal_delay_ms(1);
            mps_mux_port_service();
        }
        if (session.state != MPS_MUX_ACTIVE) break;
        if (n > tx_credit[ch]) n = tx_credit[ch];
        if (!send_frame(ch, data + done, n)) {
            latch_fault();
            break;
        }
        tx_credit[ch] -= n;
        tx_payload[ch] += n;
        done += n;
    }
    return done;
}

size_t mps_mux_port_repl_write(const char *data, size_t len) {
    return send_data(MPS_MUX_REPL, (const uint8_t *)data, len);
}

void mps_mux_port_soft_reset(void) {
    /* Do not open raw REPL while old framed input may still be in flight.
       A hardware reset is the recovery boundary for this candidate. */
    if (mps_mux_port_owned) latch_fault();
}

static mp_obj_t mux_arm(mp_obj_t nonce_in) {
    mp_buffer_info_t nonce;
    mp_get_buffer_raise(nonce_in, &nonce, MP_BUFFER_READ);
    if (nonce.len != MPS_MUX_NONCE_SIZE || !mp_thread_is_main_thread() ||
        mps_mux_port_owned || ringbuf_avail(&stdin_ringbuf)) {
        mp_raise_ValueError(MP_ERROR_TEXT("mux arm requires idle main REPL and 16-byte nonce"));
    }
    mps_mux_reset(&session);
    memset(tx_seq, 0, sizeof(tx_seq));
    memset(tx_credit, 0, sizeof(tx_credit));
    memset(rx_credit, 0, sizeof(rx_credit));
    memset(returned, 0, sizeof(returned));
    memset(tx_payload, 0, sizeof(tx_payload));
    memset(rx_payload, 0, sizeof(rx_payload));
    credit_waits = 0;
    ringbuf_reset(&repl);
    ringbuf_reset(&debug);
    mps_mux_rx_overflow = false;
    terminal_cleaned = false;
    mps_mux_port_debug_active = false;
    if (!mps_mux_arm(&session, nonce.buf, (uint32_t)mp_hal_ticks_ms())) {
        mp_raise_ValueError(MP_ERROR_TEXT("mux arm failed"));
    }
    mps_mux_port_owned = true;
    /* Publish raw marker only AFTER physical RX ownership. */
    static const char marker[] = "MPS-MUX-CREDIT2\r\n";
    #if MICROPY_HW_ESP_USB_SERIAL_JTAG
    size_t marker_sent = usb_serial_jtag_tx_strn(marker, sizeof(marker) - 1);
    #else
    size_t marker_sent = (size_t)uart_stdout_tx_strn(marker, sizeof(marker) - 1);
    #endif
    if (marker_sent != sizeof(marker) - 1) latch_fault();
    while (session.state == MPS_MUX_ARMED) {
        mps_mux_port_service();
        mp_hal_delay_ms(1);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mux_arm_obj, mux_arm);

static mp_obj_t mux_state(void) {
    mps_mux_port_service();
    return MP_OBJ_NEW_SMALL_INT(session.state);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mux_state_obj, mux_state);

static mp_obj_t mux_read_debug(mp_obj_t count_in) {
    mp_int_t n = mp_obj_get_int(count_in);
    if (n < 0 || n > MPS_MUX_MAX_PAYLOAD) mp_raise_ValueError(MP_ERROR_TEXT("mux read length"));
    mps_mux_port_service();
    uint8_t buf[MPS_MUX_MAX_PAYLOAD];
    size_t used = 0;
    if (session.state == MPS_MUX_ACTIVE) {
        while (used < (size_t)n) {
            int b = ringbuf_get(&debug);
            if (b < 0) break;
            buf[used++] = (uint8_t)b;
            ++returned[MPS_MUX_DEBUG];
        }
    }
    return mp_obj_new_bytes(buf, used);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mux_read_debug_obj, mux_read_debug);

static mp_obj_t mux_write_debug(mp_obj_t data_in) {
    mp_buffer_info_t data;
    mp_get_buffer_raise(data_in, &data, MP_BUFFER_READ);
    return mp_obj_new_int_from_uint(send_data(MPS_MUX_DEBUG, data.buf, data.len));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mux_write_debug_obj, mux_write_debug);

static mp_obj_t mux_errors(void) {
    return mp_obj_new_int_from_uint(session.errors);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mux_errors_obj, mux_errors);

static mp_obj_t mux_abort(void) {
    if (mps_mux_port_owned) {
        if (session.state != MPS_MUX_CLOSED && session.state != MPS_MUX_FAULT) latch_fault();
        #ifdef MPS_MUX_WITH_DEBUGGER
        mps_mux_dbg_abort();
        #endif
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mux_abort_obj, mux_abort);

static mp_obj_t mux_trace_room(void) {
    mps_mux_port_service();
    uint32_t credit = tx_credit[MPS_MUX_DEBUG];
    /* Keep at least 256 payload bytes for ordered debugger replies. */
    return MP_OBJ_NEW_SMALL_INT(session.state == MPS_MUX_ACTIVE && credit > 256u ?
        (credit - 256u > MPS_MUX_MAX_PAYLOAD ? MPS_MUX_MAX_PAYLOAD : credit - 256u) : 0);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mux_trace_room_obj, mux_trace_room);

static mp_obj_t mux_credit_snapshot(void) {
    mp_obj_t v[7] = {
        mp_obj_new_int_from_uint(tx_payload[MPS_MUX_REPL]),
        mp_obj_new_int_from_uint(tx_payload[MPS_MUX_DEBUG]),
        mp_obj_new_int_from_uint(rx_payload[MPS_MUX_REPL]),
        mp_obj_new_int_from_uint(rx_payload[MPS_MUX_DEBUG]),
        mp_obj_new_int_from_uint(tx_credit[MPS_MUX_REPL]),
        mp_obj_new_int_from_uint(tx_credit[MPS_MUX_DEBUG]),
        mp_obj_new_int_from_uint(credit_waits),
    };
    return mp_obj_new_tuple(7, v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mux_credit_snapshot_obj, mux_credit_snapshot);

static const mp_rom_map_elem_t mux_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_trace_room), MP_ROM_PTR(&mux_trace_room_obj) },
    { MP_ROM_QSTR(MP_QSTR_credit_snapshot), MP_ROM_PTR(&mux_credit_snapshot_obj) },
    { MP_ROM_QSTR(MP_QSTR_abort), MP_ROM_PTR(&mux_abort_obj) },
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_mps_serial_mux) },
    { MP_ROM_QSTR(MP_QSTR_arm), MP_ROM_PTR(&mux_arm_obj) },
    { MP_ROM_QSTR(MP_QSTR_state), MP_ROM_PTR(&mux_state_obj) },
    { MP_ROM_QSTR(MP_QSTR_read_debug), MP_ROM_PTR(&mux_read_debug_obj) },
    { MP_ROM_QSTR(MP_QSTR_write_debug), MP_ROM_PTR(&mux_write_debug_obj) },
    { MP_ROM_QSTR(MP_QSTR_errors), MP_ROM_PTR(&mux_errors_obj) },
};
static MP_DEFINE_CONST_DICT(mux_globals, mux_globals_table);
const mp_obj_module_t mps_serial_mux_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&mux_globals,
};
MP_REGISTER_MODULE(MP_QSTR_mps_serial_mux, mps_serial_mux_module);
