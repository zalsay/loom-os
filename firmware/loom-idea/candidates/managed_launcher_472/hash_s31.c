#include "handoff.h"
#include "psa/crypto.h"

bool loom472_sha256(const uint8_t *input, size_t size, uint8_t digest[32])
{
    size_t written = 0;
    return psa_hash_compute(PSA_ALG_SHA_256, input, size, digest, 32, &written) == PSA_SUCCESS
           && written == 32;
}
