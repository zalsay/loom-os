#pragma once
#include <stddef.h>

/* Only the launcher borrows a request, and only the HTTP task publishes. */
typedef struct upload647 {
    size_t size;
    int result;
    char id[81];
    char raw[];
} upload647;
upload647 *upload647_take(void);
void upload647_finish(upload647 *req, int result);
