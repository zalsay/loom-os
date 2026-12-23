#pragma once
#include "upload.h"

enum { STORE_BASE_MAX = 48 };
typedef struct {
    char base[STORE_BASE_MAX+1], ip[24];
    int status;
    size_t bytes;
    upload647 *body;
} store_view;
void store_request(store_view *view, const char *base, const char *digest);
void store_release(upload647 *body);
