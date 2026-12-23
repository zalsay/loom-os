#include "sysmeta_reader.h"

#include "esp_rom_crc.h"
#include <string.h>

/* Pinned ESP-IDF nvs_constants.h, nvs_page.hpp and nvs_types.cpp. */
enum {
    PAGES = LOOM452_SYSMETA_SIZE / LOOM452_PAGE_SIZE, ENTRIES = 126,
    ENTRY_SIZE = 32, BITMAP = 32, DATA = 64,
    ERASED = 0, WRITTEN = 2, EMPTY = 3,
    U8 = 0x01, U32 = 0x04, SZ = 0x21, LEGACY_BLOB = 0x41,
    BLOB_DATA = 0x42, BLOB_IDX = 0x48,
};

typedef struct {
    uint8_t owner;
    uint8_t namespaces[32], used[32];
    uint32_t sequences[PAGES];
    unsigned sequence_count;
    loom450_key_t keys[2];
} scan_t;

static uint32_t le32(const uint8_t *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 |
           (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static bool erased(const uint8_t *p, unsigned len)
{
    while (len--) if (*p++ != 0xff) return false;
    return true;
}

static unsigned state(const uint8_t *p, unsigned i)
{
    return (p[BITMAP + i / 4] >> ((i % 4) * 2)) & 3u;
}

static uint32_t crc(const uint8_t *p, unsigned len)
{
    return esp_rom_crc32_le(UINT32_MAX, p, len);
}

/* Independent from the embedded CRCs: catches ordinary sampling drift even
 * when a writer updates the value together with its CRC. Not authentication
 * and not a concurrency guarantee. */
static uint64_t fingerprint(const uint8_t *p)
{
    uint64_t hash = UINT64_C(0xcbf29ce484222325);
    for (unsigned i = 0; i < LOOM452_PAGE_SIZE; i++)
        hash = (hash ^ p[i]) * UINT64_C(0x100000001b3);
    return hash;
}

static loom452_status_t visit(const uint8_t *p, scan_t *s, uint8_t owner)
{
    const uint32_t ps = le32(p);
    if (ps == UINT32_MAX)
        return erased(p, LOOM452_PAGE_SIZE) ? LOOM452_OK : LOOM452_INCOMPLETE;
    if (le32(p + 28) != crc(p + 4, 24)) return LOOM452_CORRUPT;
    if (p[8] != 0xfe || !erased(p + 9, 19)) return LOOM452_UNSUPPORTED;
    if (ps == UINT32_C(0xfffffff8)) return LOOM452_INCOMPLETE; /* GC in progress */
    if (ps != UINT32_C(0xfffffffe) && ps != UINT32_C(0xfffffffc)) return LOOM452_CORRUPT;
    if ((p[63] & 0xf0) != 0xf0) return LOOM452_CORRUPT;

    uint32_t seq = le32(p + 4);
    for (unsigned i = 0; i < s->sequence_count; i++)
        if (s->sequences[i] == seq) return LOOM452_AMBIGUOUS;
    s->sequences[s->sequence_count++] = seq;

    bool tail = false;
    for (unsigned i = 0; i < ENTRIES;) {
        const uint8_t *e = p + DATA + i * ENTRY_SIZE;
        unsigned es = state(p, i);
        if (es == EMPTY) {
            if (!erased(e, ENTRY_SIZE)) return LOOM452_INCOMPLETE;
            tail = true;
            ++i;
            continue;
        }
        if (tail || (es != ERASED && es != WRITTEN)) return LOOM452_INCOMPLETE;
        if (es == ERASED) { ++i; continue; }

        if (le32(e + 4) != esp_rom_crc32_le(crc(e, 4), e + 8, 24) ||
            !e[8] || !memchr(e + 8, 0, 16) || e[0] == 0xff)
            return LOOM452_CORRUPT;

        const uint8_t ns = e[0], type = e[1], span = e[2], chunk = e[3];
        const char *key = (const char *)e + 8;
        switch (type) {
        case U8: case 0x11: case 0x02: case 0x12: case U32: case 0x14:
        case 0x08: case 0x18: case 0x24: case 0x28: case BLOB_IDX:
            if (span != 1 || chunk != 0xff) return LOOM452_CORRUPT;
            break;
        case SZ: case LEGACY_BLOB: case BLOB_DATA: {
            const unsigned len = e[24] | (unsigned)e[25] << 8;
            if (span != 1 + (len + ENTRY_SIZE - 1) / ENTRY_SIZE || span > ENTRIES - i ||
                (chunk == 0xff) == (type == BLOB_DATA)) return LOOM452_CORRUPT;
            for (unsigned j = 1; j < span; j++)
                if (state(p, i + j) != WRITTEN) return LOOM452_INCOMPLETE;
            if (le32(e + 28) != crc(e + ENTRY_SIZE, len) ||
                (type == SZ && (!len || e[ENTRY_SIZE + len - 1] != 0)))
                return LOOM452_CORRUPT;
            break;
        }
        default: return LOOM452_UNSUPPORTED;
        }

        if (ns == 0) {
            const uint8_t id = e[24];
            if (type != U8 || id == 0 || id == 0xff) return LOOM452_CORRUPT;
            bool match = strcmp(key, "iris_ota_demo") == 0;
            unsigned bit = 1u << (id % 8);
            if ((s->namespaces[id / 8] & bit) || (match && s->owner))
                return LOOM452_AMBIGUOUS;
            s->namespaces[id / 8] |= bit;
            if (match) s->owner = id;
        } else {
            s->used[ns / 8] |= 1u << (ns % 8);
            if (owner && ns == owner) {
                int k = strcmp(key, "last_good") == 0 ? 0 :
                        strcmp(key, "target") == 0 ? 1 : -1;
                if (k >= 0) {
                    if (type != U32) return LOOM452_WRONG_TYPE;
                    if (s->keys[k].state == LOOM450_PRESENT) return LOOM452_AMBIGUOUS;
                    s->keys[k] = (loom450_key_t){LOOM450_PRESENT, le32(e + 24)};
                }
            }
        }
        i += span;
    }
    return LOOM452_OK;
}

loom452_keys_t loom452_parse_sysmeta(loom452_read_page_t read, void *context,
                                    uint8_t scratch[LOOM452_PAGE_SIZE])
{
    if (!read || !scratch) return (loom452_keys_t){.status = LOOM452_BAD_ARGUMENT};
    uint64_t seen[PAGES];
    scan_t s;
    uint8_t owner = 0;
    for (unsigned pass = 0; pass < 2; pass++) {
        memset(&s, 0, sizeof(s));
        for (unsigned i = 0; i < PAGES; i++) {
            if (!read(context, i * LOOM452_PAGE_SIZE, scratch))
                return (loom452_keys_t){.status = LOOM452_IO};
            uint64_t tag = fingerprint(scratch);
            if (pass && tag != seen[i]) return (loom452_keys_t){.status = LOOM452_CHANGED};
            seen[i] = tag;
            loom452_status_t st = visit(scratch, &s, owner);
            if (st != LOOM452_OK) return (loom452_keys_t){.status = st};
        }
        for (unsigned i = 0; i < sizeof(s.used); i++)
            if (s.used[i] & ~s.namespaces[i]) return (loom452_keys_t){.status = LOOM452_CORRUPT};
        if (pass && owner != s.owner) return (loom452_keys_t){.status = LOOM452_CHANGED};
        owner = s.owner;
    }
    for (unsigned k = 0; k < 2; k++)
        if (s.keys[k].state == LOOM450_UNREAD) s.keys[k].state = LOOM450_ABSENT;
    return (loom452_keys_t){LOOM452_OK, s.keys[0], s.keys[1]};
}
