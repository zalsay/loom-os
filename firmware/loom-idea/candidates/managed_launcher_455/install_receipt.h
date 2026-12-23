#ifndef LOOM455_INSTALL_RECEIPT_H
#define LOOM455_INSTALL_RECEIPT_H

#include "../managed_launcher_451/recovery_snapshot.h"
#include <stddef.h>

enum {
    LOOM455_SIGNED_SIZE = 80,
    LOOM455_SIGNATURE_SIZE = 64,
    LOOM455_RECEIPT_SIZE = LOOM455_SIGNED_SIZE + LOOM455_SIGNATURE_SIZE,
    LOOM455_KEY_SIZE = 65,
    LOOM455_MAIN_APP_SIZE = 0x1f0000,
};

/* A detached signed record plus the separately provisioned public key.
 * The handoff implementation must never extract the key from the record
 * or accept a key or receipt from the status RPC. */
typedef struct {
    size_t length;
    uint8_t receipt[LOOM455_RECEIPT_SIZE];
    uint8_t trusted_key[LOOM455_KEY_SIZE];
} loom455_handoff_t;

/* Bounded startup handoff: copies once; no crypto, Flash I/O or blocking. */
bool loom455_load_handoff(loom455_handoff_t *handoff);

/* Worker context only; authenticates and binds the record to the running
 * target and its ELF descriptor. 451 still verifies the partition hash. */
bool loom455_bind_receipt(const loom455_handoff_t *handoff, loom451_expected_image_t *expected);

bool loom455_verify_signature(const loom455_handoff_t *handoff);
bool loom455_boot_matches(uint32_t slot, uint32_t size, const uint8_t elf_sha256[32]);

#endif
