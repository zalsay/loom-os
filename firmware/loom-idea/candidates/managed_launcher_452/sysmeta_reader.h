#ifndef LOOM452_SYSMETA_READER_H
#define LOOM452_SYSMETA_READER_H

#include "../managed_launcher_450/commit_policy.h"

#define LOOM452_PAGE_SIZE 4096u
#define LOOM452_SYSMETA_SIZE 0x14000u

typedef enum {
    LOOM452_BAD_ARGUMENT,
    LOOM452_OK,
    LOOM452_LAYOUT,
    LOOM452_IO,
    LOOM452_UNSUPPORTED,
    LOOM452_CORRUPT,
    LOOM452_INCOMPLETE,
    LOOM452_AMBIGUOUS,
    LOOM452_WRONG_TYPE,
    LOOM452_CHANGED,
} loom452_status_t;

typedef struct {
    loom452_status_t status;
    loom450_key_t last_good, target;
} loom452_keys_t;

typedef bool (*loom452_read_page_t)(void *context, uint32_t offset,
                                    uint8_t page[LOOM452_PAGE_SIZE]);

/* One caller-owned page of scratch, exclusively held for both passes.
 * Requires the reviewed unencrypted format. No allocations or modifications
 * outside scratch. Does not acquire the storage owner's serialization lock. */
loom452_keys_t loom452_parse_sysmeta(loom452_read_page_t read, void *context,
                                    uint8_t scratch[LOOM452_PAGE_SIZE]);

/* S31 adapter. No status/RPC wiring and no confirmation or repair. Use in
 * task context outside UI locks. Caller must exclude writers before using
 * observations for any future read/commit/readback transaction. */
loom452_keys_t loom452_read_sysmeta(uint8_t scratch[LOOM452_PAGE_SIZE]);

#endif
