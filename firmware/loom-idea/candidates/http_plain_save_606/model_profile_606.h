#ifndef LOOM_MODEL_PROFILE_606_H
#define LOOM_MODEL_PROFILE_606_H
#include "../local_onboarding_575/model_profile_575.h"
#define LOOM_CONFIG_FORM_MAX 1280u
#define LOOM_CONFIG_FORM_TYPE "application/x-www-form-urlencoded"
/* Plain-text record: magic(4) + profile + crc32(4). No encryption, no eFuse. */
enum { M606_MAGIC=0x4d363036u }; /* "M606" */
enum { M606_RECORD_SIZE=4+sizeof(m575_profile_t)+4 };
enum {
    L606_INVALID=0, L606_SAVED, L606_UNCHANGED, L606_KEY_REQUIRED,
    L606_STORAGE_UNAVAILABLE, L606_READ_FAILED, L606_WRITE_FAILED,
};
int loom_form_submit(const char *body, size_t bytes);
#endif
