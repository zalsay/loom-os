#ifndef LOOM_PUBLICATION_TEST_HOOKS_H
#define LOOM_PUBLICATION_TEST_HOOKS_H
#include "loom_display_publication.h"

/* Test-copy-only schedule points. Never included by production C/CMake. */
typedef enum {
    PUB_HOOK_WRITER_ODD=1, PUB_HOOK_WRITER_PAYLOAD, PUB_HOOK_WRITER_EVEN,
    PUB_HOOK_READER_FIRST, PUB_HOOK_READER_PAYLOAD
} publication_test_point_t;
void loom_pub_test_hook(publication_test_point_t point, const loom_display_publication_t *p);
#endif
