#include "install_receipt.h"
#include "esp_app_desc.h"
#include "esp_ota_ops.h"
#include "psa/crypto.h"
#include <string.h>

bool loom455_verify_signature(const loom455_handoff_t *h)
{
    if (psa_crypto_init() != PSA_SUCCESS) return false;
    const psa_algorithm_t alg = PSA_ALG_ECDSA(PSA_ALG_SHA_256);
    psa_key_attributes_t attrs = PSA_KEY_ATTRIBUTES_INIT;
    psa_set_key_type(&attrs, PSA_KEY_TYPE_ECC_PUBLIC_KEY(PSA_ECC_FAMILY_SECP_R1));
    psa_set_key_bits(&attrs, 256);
    psa_set_key_usage_flags(&attrs, PSA_KEY_USAGE_VERIFY_MESSAGE);
    psa_set_key_algorithm(&attrs, alg);
    mbedtls_svc_key_id_t key = MBEDTLS_SVC_KEY_ID_INIT;
    if (psa_import_key(&attrs, h->trusted_key, sizeof(h->trusted_key), &key) != PSA_SUCCESS)
        return false;
    const psa_status_t valid = psa_verify_message(key, alg, h->receipt, LOOM455_SIGNED_SIZE,
        h->receipt + LOOM455_SIGNED_SIZE, LOOM455_SIGNATURE_SIZE);
    const psa_status_t cleaned = psa_destroy_key(key);
    return valid == PSA_SUCCESS && cleaned == PSA_SUCCESS;
}

bool loom455_boot_matches(uint32_t slot, uint32_t size, const uint8_t elf_sha256[32])
{
    const esp_partition_t *running = esp_ota_get_running_partition();
    if (!running || running->type != ESP_PARTITION_TYPE_APP || running->subtype != ESP_PARTITION_SUBTYPE_APP_OTA_0 ||
        running->address != slot || running->size != size || strcmp(running->label, "main_app") != 0)
        return false;
    const esp_app_desc_t *desc = esp_app_get_description();
    return desc && memcmp(desc->app_elf_sha256, elf_sha256, 32) == 0;
}
