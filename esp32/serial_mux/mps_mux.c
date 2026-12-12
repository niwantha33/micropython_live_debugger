/* SPDX-License-Identifier: MIT */
#include "mps_mux.h"
#include <string.h>
#define FLAG 0x7eu
#define ESC 0x7du
#define VERSION 1u

static bool reserved(uint8_t b) {
    return b < 32u || b == ESC || b == FLAG || b == 127u;
}

uint16_t mps_mux_crc16(const uint8_t *data, size_t n) {
    uint16_t crc = 0xffffu;
    for (size_t i = 0; i < n; ++i) {
        crc ^= (uint16_t)((uint16_t)data[i] << 8);
        for (unsigned bit = 0; bit < 8u; ++bit) {
            crc = (uint16_t)((uint16_t)(crc << 1) ^ ((crc & 0x8000u) ? 0x1021u : 0u));
        }
    }
    return crc;
}

size_t mps_mux_encode(uint8_t ch, uint16_t seq, const uint8_t *data, size_t n,
                      uint8_t out[MPS_MUX_WIRE_MAX]) {
    if (ch > MPS_MUX_RTA || n > MPS_MUX_MAX_PAYLOAD || !out || (n && !data)) return 0;
    uint8_t raw[MPS_MUX_RAW_MAX] = {VERSION, ch, (uint8_t)seq, (uint8_t)(seq >> 8),
                                   (uint8_t)n, 0};
    if (n) memcpy(raw + 6, data, n);
    uint16_t crc = mps_mux_crc16(raw, n + 6u);
    raw[n + 6u] = (uint8_t)crc;
    raw[n + 7u] = (uint8_t)(crc >> 8);
    size_t pos = 0;
    out[pos++] = FLAG;
    for (size_t i = 0; i < n + 8u; ++i) {
        if (reserved(raw[i])) {
            out[pos++] = ESC;
            out[pos++] = raw[i] ^ 0x20u;
        } else out[pos++] = raw[i];
    }
    out[pos++] = FLAG;
    return pos;
}

void mps_mux_reset(mps_mux_t *s) {
    memset(s, 0, sizeof(*s));
    s->state = MPS_MUX_RAW;
}

bool mps_mux_arm(mps_mux_t *s, const uint8_t nonce[MPS_MUX_NONCE_SIZE], uint32_t now) {
    if (s->state != MPS_MUX_RAW || !nonce) return false;
    memcpy(s->nonce, nonce, MPS_MUX_NONCE_SIZE);
    s->last_ms = now;
    s->state = MPS_MUX_ARMED;
    return true;
}

static void fault(mps_mux_t *s) {
    ++s->errors;
    s->state = MPS_MUX_FAULT;
    s->used = 0;
    s->in_frame = false;
    s->escaped = false;
}

void mps_mux_poll(mps_mux_t *s, uint32_t now) {
    uint32_t elapsed = now - s->last_ms;
    if ((s->state == MPS_MUX_ARMED && elapsed >= MPS_MUX_ARM_MS) ||
        (s->state == MPS_MUX_ACTIVE && elapsed >= MPS_MUX_LEASE_MS)) fault(s);
}

static void receive(mps_mux_t *s, uint32_t now, mps_mux_deliver_t deliver, void *arg) {
    const uint8_t *r = s->raw;
    const size_t n = s->used;
    if (s->escaped || n < 8u || r[0] != VERSION || r[1] > MPS_MUX_RTA ||
        r[5] != 0 || r[4] > MPS_MUX_MAX_PAYLOAD || n != (size_t)r[4] + 8u ||
        mps_mux_crc16(r, n - 2u) != (uint16_t)(r[n-2u] | ((uint16_t)r[n-1u] << 8))) {
        fault(s); return;
    }
    const uint8_t ch = r[1];
    const uint16_t seq = (uint16_t)(r[2] | ((uint16_t)r[3] << 8));
    const uint8_t *data = r + 6;
    const size_t size = r[4];
    if (seq != s->expected_rx[ch]) { fault(s); return; }
    if (s->state == MPS_MUX_ARMED) {
        if (ch != MPS_MUX_CONTROL || size != 1u + MPS_MUX_NONCE_SIZE ||
            data[0] != MPS_MUX_HELLO || memcmp(data + 1, s->nonce, MPS_MUX_NONCE_SIZE)) {
            fault(s); return;
        }
    } else if (ch == MPS_MUX_CONTROL) {
        const bool simple = size == 1u && (data[0] == MPS_MUX_PING || data[0] == MPS_MUX_CLOSE);
        const bool credit = size == 4u && data[0] == MPS_MUX_CREDIT &&
            (data[1] == MPS_MUX_REPL || data[1] == MPS_MUX_DEBUG) && (data[2] || data[3]);
        if (!simple && !credit) {
            fault(s); return;
        }
    } else if (ch == MPS_MUX_RTA || size == 0u) {
        /* Host may not inject trace events. Empty data frames are invalid. */
        fault(s); return;
    }
    /* Adapter must reserve whole-frame capacity before accepting any bytes.
       False is fatal, never replayed as raw REPL. */
    if (!deliver || !deliver(arg, ch, data, size)) { fault(s); return; }
    ++s->expected_rx[ch]; /* unsigned wrap is intentional */
    s->last_ms = now;
    if (s->state == MPS_MUX_ARMED) s->state = MPS_MUX_ACTIVE;
    else if (ch == MPS_MUX_CONTROL && data[0] == MPS_MUX_CLOSE) s->state = MPS_MUX_CLOSED;
}

void mps_mux_feed(mps_mux_t *s, const uint8_t *bytes, size_t len, uint32_t now,
                  mps_mux_deliver_t deliver, void *arg) {
    mps_mux_poll(s, now);
    for (size_t i = 0; i < len; ++i) {
        if (s->state != MPS_MUX_ARMED && s->state != MPS_MUX_ACTIVE) break;
        uint8_t b = bytes[i];
        if (b == FLAG) {
            if (s->in_frame && (s->used || s->escaped)) receive(s, now, deliver, arg);
            if (s->state != MPS_MUX_ARMED && s->state != MPS_MUX_ACTIVE) break;
            s->in_frame = true;
            s->escaped = false;
            s->used = 0;
        } else {
            if (!s->in_frame) { fault(s); break; }
            if (s->escaped) {
                b ^= 0x20u;
                s->escaped = false;
                if (!reserved(b)) { fault(s); break; }
            } else if (b == ESC) {
                s->escaped = true;
                continue;
            } else if (reserved(b)) { fault(s); break; }
            if (s->used == sizeof(s->raw)) { fault(s); break; }
            s->raw[s->used++] = b;
        }
    }
}
