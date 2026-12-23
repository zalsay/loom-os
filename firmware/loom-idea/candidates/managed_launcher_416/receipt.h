#ifndef LOOM416_RECEIPT_H
#define LOOM416_RECEIPT_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    const void *session, *display, *root;
    uint32_t generation;
} loom416_owner_t;

typedef enum {
    LOOM416_IDLE, LOOM416_ARMED, LOOM416_RENDERING,
    LOOM416_COMPLETE, LOOM416_TERMINAL,
} loom416_phase_t;

typedef struct {
    loom416_owner_t owner;
    uint64_t epoch, ticket;
    loom416_phase_t phase;
} loom416_ledger_t;

/* Caller serializes all access. Epoch zero is reserved. */
uint64_t loom416_arm(loom416_ledger_t *, loom416_owner_t);
uint64_t loom416_begin(loom416_ledger_t *, loom416_owner_t);
uint64_t loom416_rendering(const loom416_ledger_t *, loom416_owner_t);
bool loom416_finish(loom416_ledger_t *, uint64_t epoch, uint64_t ticket);
uint64_t loom416_take(loom416_ledger_t *, loom416_owner_t, uint64_t epoch);
void loom416_cancel(loom416_ledger_t *, uint64_t epoch);
void loom416_drop(loom416_ledger_t *, const void *session);

/* This snapshot is meaningful only inside the successful TE commit path. */
bool loom416_exact_transfer(uint64_t ticket, uint64_t before,
                            uint64_t submitted, uint64_t completed, bool healthy);

#endif
