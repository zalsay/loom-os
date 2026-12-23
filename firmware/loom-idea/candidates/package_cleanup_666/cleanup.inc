/* 666: one migration before either inbox has a writer. USB 'K' reads the
 * result only. Neither the file service nor HTTP acquires delete access. */
#include <fcntl.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#ifdef ESP_PLATFORM
#include "psa/crypto.h"
#else
#include <CommonCrypto/CommonDigest.h>
#endif

static atomic_uint cleanup_result;
typedef struct {
    const char *path;
    size_t size;
    uint8_t sha[32];
} package666;
static const package666 catalog666[] = {
#include "packages666.h"
};
enum { OLD666 = 6, COUNT666 = sizeof catalog666 / sizeof catalog666[0] };
_Static_assert(COUNT666 == OLD666 + 2, "two retained packages required");

/* 0 absent, 1 byte-for-byte match, -1 changed or unreadable. */
static int check666(const package666 *pkg, uint8_t *buf)
{
    int fd = open(pkg->path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return errno == ENOENT ? 0 : -1;
    struct stat st;
    size_t n = 0;
    if (!fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_size == (off_t)pkg->size) {
        while (n < pkg->size) {
            ssize_t part = read(fd, buf+n, pkg->size-n);
            if (part <= 0) break;
            n += part;
        }
    }
    uint8_t digest[32];
    if (close(fd) || n != pkg->size) return -1;
#ifdef ESP_PLATFORM
    size_t len = 0;
    if (psa_hash_compute(PSA_ALG_SHA_256, buf, n, digest, sizeof digest, &len)
            != PSA_SUCCESS || len != sizeof digest) return -1;
#else
    if (!CC_SHA256(buf, (CC_LONG)n, digest)) return -1;
#endif
    return memcmp(digest, pkg->sha, sizeof digest) == 0 ? 1 : -1;
}

/* Bits 0..5: removed in this boot. 8: final readback OK. 9: consumed on a
 * previous boot. 10: failure or mismatch. No retry after partial removal. */
static unsigned migrate666(uint8_t *buf)
{
    const char *mark = LOOM_ROOT_DIR "/.pkg-clean-666";
    int fd = open(mark, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
    unsigned result = 0;
    if (fd < 0) {
        if (errno != EEXIST) return 1024;
        result = 512;
    } else {
        int ok = write(fd, "1", 1) == 1 && !fsync(fd);
        if (close(fd) || !ok) return 1024;
        unsigned targets = 0;
        for (unsigned i = 0; i < COUNT666; ++i) {
            int match = check666(&catalog666[i], buf);
            if (match < 0 || (i >= OLD666 && match != 1)) return 1024;
            if (i < OLD666 && match) targets |= 1u << i;
        }
        for (unsigned i = 0; i < OLD666; ++i) {
            if (!(targets & (1u << i))) continue;
            if (unlink(catalog666[i].path)) return result | 1024;
            result |= 1u << i;
        }
    }
    for (unsigned i = 0; i < COUNT666; ++i)
        if (check666(&catalog666[i], buf) != (i >= OLD666)) return result | 1024;
    return result | 256;
}

static unsigned cleanup666(void)
{
    size_t max_size = 0;
    for (unsigned i = 0; i < COUNT666; ++i)
        if (catalog666[i].size > max_size) max_size = catalog666[i].size;
#ifdef ESP_PLATFORM
    if (psa_crypto_init() != PSA_SUCCESS) return 1024;
#endif
    uint8_t *buf = malloc(max_size);
    if (!buf) return 1024;
    unsigned status = migrate666(buf);
    free(buf);
    return status;
}
