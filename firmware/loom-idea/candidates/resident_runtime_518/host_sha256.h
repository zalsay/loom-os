/* Replace the all-zero PSA hash in the Iris task emulator on macOS. */
#pragma once
#include <CommonCrypto/CommonDigest.h>
typedef CC_SHA256_CTX psa_hash_operation_t;
#define PSA_SUCCESS 0
#define PSA_ALG_SHA_256 1
static inline psa_hash_operation_t psa_hash_operation_init(void) { return (CC_SHA256_CTX){0}; }
static inline int psa_crypto_init(void) { return 0; }
static inline int psa_hash_setup(psa_hash_operation_t *p, unsigned alg)
{
    return alg == PSA_ALG_SHA_256 && CC_SHA256_Init(p) ? 0 : -1;
}
static inline int psa_hash_update(psa_hash_operation_t *p, const uint8_t *b, size_t n)
{
    return n <= UINT32_MAX && CC_SHA256_Update(p, b, (CC_LONG)n) ? 0 : -1;
}
static inline int psa_hash_finish(psa_hash_operation_t *p, uint8_t *b, size_t n, size_t *out)
{
    *out = CC_SHA256_DIGEST_LENGTH;
    return n >= *out && CC_SHA256_Final(b, p) ? 0 : -1;
}
static inline int psa_hash_abort(psa_hash_operation_t *p) { memset(p, 0, sizeof(*p)); return 0; }
