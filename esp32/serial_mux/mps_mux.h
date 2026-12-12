/* SPDX-License-Identifier: MIT */
#ifndef MPS_MUX_H
#define MPS_MUX_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MPS_MUX_MAX_PAYLOAD 112u
#define MPS_MUX_RAW_MAX (MPS_MUX_MAX_PAYLOAD + 8u)
#define MPS_MUX_WIRE_MAX (2u * MPS_MUX_RAW_MAX + 2u)
#define MPS_MUX_NONCE_SIZE 16u
#define MPS_MUX_ARM_MS 2000u
#define MPS_MUX_LEASE_MS 3000u

typedef enum {
    MPS_MUX_RAW, MPS_MUX_ARMED, MPS_MUX_ACTIVE, MPS_MUX_CLOSED, MPS_MUX_FAULT
} mps_mux_state_t;
typedef enum {
    MPS_MUX_CONTROL, MPS_MUX_REPL, MPS_MUX_DEBUG, MPS_MUX_RTA
} mps_mux_channel_t;
enum { MPS_MUX_HELLO = 1, MPS_MUX_PING = 2, MPS_MUX_CLOSE = 3, MPS_MUX_CREDIT = 4, MPS_MUX_ACK = 5 };
typedef bool (*mps_mux_deliver_t)(void *, uint8_t, const uint8_t *, size_t);
typedef struct {
    mps_mux_state_t state;
    uint8_t nonce[MPS_MUX_NONCE_SIZE];
    uint16_t expected_rx[4];
    uint32_t last_ms, errors;
    size_t used;
    bool in_frame, escaped;
    uint8_t raw[MPS_MUX_RAW_MAX];
} mps_mux_t;

/* Single task owns this state. No ISR calls, heap, I/O, or locks. */
void mps_mux_reset(mps_mux_t *s);
bool mps_mux_arm(mps_mux_t *s, const uint8_t nonce[MPS_MUX_NONCE_SIZE], uint32_t now);
void mps_mux_poll(mps_mux_t *s, uint32_t now);
void mps_mux_feed(mps_mux_t *s, const uint8_t *bytes, size_t len, uint32_t now,
                  mps_mux_deliver_t deliver, void *arg);
uint16_t mps_mux_crc16(const uint8_t *data, size_t n);
/* Returns encoded length or zero; output must have MPS_MUX_WIRE_MAX bytes. */
size_t mps_mux_encode(uint8_t ch, uint16_t seq, const uint8_t *data, size_t n,
                      uint8_t out[MPS_MUX_WIRE_MAX]);
#endif
