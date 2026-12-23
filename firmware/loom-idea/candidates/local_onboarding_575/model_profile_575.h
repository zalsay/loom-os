#ifndef LOOM_MODEL_PROFILE_575_H
#define LOOM_MODEL_PROFILE_575_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
enum { M575_OPENAI, M575_ANTHROPIC, M575_GEMINI, M575_COMPATIBLE, M575_PROVIDER_COUNT };
enum { M575_DEFAULT, M575_LOW, M575_MEDIUM, M575_HIGH, M575_EFFORT_COUNT };
typedef struct {
    uint8_t provider, effort;
    char endpoint[129];
    char model[65];
    char key[193];
} m575_profile_t;
enum { M575_NONCE=12, M575_TAG=16, M575_BOX=M575_NONCE+M575_TAG+sizeof(m575_profile_t) };
enum { M575_BAD=-1, M575_EMPTY=0, M575_OK=1, M575_UNAVAILABLE=-2 };
extern const char *const m575_providers[M575_PROVIDER_COUNT];
extern const char *const m575_depths[M575_EFFORT_COUNT];
extern const char *const m575_endpoints[M575_PROVIDER_COUNT];
bool m575_reasoning(unsigned provider, const char *model);
bool m575_profile_valid(const m575_profile_t *p);
void m575_key_mask(const char *key, char out[13]);
void m575_wipe(void *p, size_t n);
#endif
