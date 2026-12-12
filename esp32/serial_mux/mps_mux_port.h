/* SPDX-License-Identifier: MIT */
#ifndef MPS_MUX_PORT_H
#define MPS_MUX_PORT_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* ISR only reads ownership and sets the sticky ingress overflow flag.
 * Session/parser/queues are exclusively task-context under MicroPython GIL. */
extern volatile bool mps_mux_port_owned;
extern volatile bool mps_mux_rx_overflow;
extern volatile bool mps_mux_port_debug_active;
void mps_mux_port_service(void);
int mps_mux_port_repl_get(void);
bool mps_mux_port_repl_ready(void);
size_t mps_mux_port_repl_write(const char *data, size_t len);
void mps_mux_port_soft_reset(void);
#endif
