/*
 * Read one version-pinned SYSTEM bundle after the board's normal DATA mount.
 * No mount, save, create, repair, migration or fallback to user files.
 */
#include <fcntl.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <unistd.h>

#ifndef LOOM_572_HOST
#include "esp_heap_caps.h"

static unsigned char *loom_572_alloc(size_t size)
{
    return heap_caps_malloc(size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
}

static int loom_572_open(const char *path)
{
    /* The on-device LittleFS backend has no symlink support. If this VFS
     * does implement O_NOFOLLOW, use it as well; never open writes. */
    int flags = O_RDONLY;
#ifdef O_NOFOLLOW
    flags |= O_NOFOLLOW;
#endif
#ifdef O_NONBLOCK
    flags |= O_NONBLOCK;
#endif
    return open(path, flags);
}
#endif

static _Atomic(unsigned char *) s_nand_system;
static atomic_flag s_nand_system_loader = ATOMIC_FLAG_INIT;

loom_system_result_t loom_system_prepare(void)
{
    if (atomic_load_explicit(&s_nand_system, memory_order_acquire)) return LOOM_SYSTEM_OK;
    if (atomic_flag_test_and_set_explicit(&s_nand_system_loader, memory_order_acq_rel))
        return LOOM_SYSTEM_UNAVAILABLE;

    loom_system_result_t result = LOOM_SYSTEM_UNAVAILABLE;
    unsigned char *bytes = NULL;
    int fd = -1;
    if (atomic_load_explicit(&s_nand_system, memory_order_acquire)) {
        result = LOOM_SYSTEM_OK;
        goto done;
    }
    fd = loom_572_open(LOOM_SYSTEM_EXPECTED_NAND_PATH);
    if (fd < 0) goto done;
    struct stat st;
    if (fstat(fd, &st) || !S_ISREG(st.st_mode) || st.st_size < 0 ||
        (uint64_t)st.st_size != LOOM_SYSTEM_NAND_BYTES) {
        result = LOOM_SYSTEM_INTEGRITY_ERROR;
        goto done;
    }

    bytes = loom_572_alloc(LOOM_SYSTEM_NAND_BYTES);
    if (!bytes) goto done;
    size_t offset = 0;
    while (offset < LOOM_SYSTEM_NAND_BYTES) {
        const size_t left = LOOM_SYSTEM_NAND_BYTES - offset;
        const size_t request = left > 8192 ? 8192 : left;
        const ssize_t count = read(fd, bytes + offset, request);
        if (count <= 0 || (size_t)count > request) {
            result = LOOM_SYSTEM_INTEGRITY_ERROR;
            goto done;
        }
        offset += (size_t)count;
    }
    unsigned char tail;
    if (read(fd, &tail, 1) != 0) {
        result = LOOM_SYSTEM_INTEGRITY_ERROR;
        goto done;
    }

    unsigned char digest[32];
    if (!loom_system_sha256(bytes, LOOM_SYSTEM_NAND_BYTES, digest)) {
        result = LOOM_SYSTEM_HASH_ERROR;
        goto done;
    }
    if (memcmp(digest, loom_system_nand_sha256, sizeof(digest)) != 0) {
        result = LOOM_SYSTEM_INTEGRITY_ERROR;
        goto done;
    }
    const int close_result = close(fd);
    fd = -1;
    if (close_result) goto done;
    atomic_store_explicit(&s_nand_system, bytes, memory_order_release);
    bytes = NULL; /* Immutable process-lifetime view; no device writes. */
    result = LOOM_SYSTEM_OK;
done:
    if (fd >= 0) close(fd);
    free(bytes);
    atomic_flag_clear_explicit(&s_nand_system_loader, memory_order_release);
    return result;
}

static const unsigned char *loom_572_system_bytes(void)
{
    return atomic_load_explicit(&s_nand_system, memory_order_acquire);
}
