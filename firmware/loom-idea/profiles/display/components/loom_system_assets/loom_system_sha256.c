#include "loom_system_sha256.h"
#include "psa/crypto.h"

bool loom_system_sha256(const unsigned char *data, size_t size,
                        unsigned char digest[32])
{
    size_t written = 0;
    return psa_crypto_init() == PSA_SUCCESS &&
        psa_hash_compute(PSA_ALG_SHA_256, data, size, digest, 32, &written) ==
            PSA_SUCCESS && written == 32;
}
