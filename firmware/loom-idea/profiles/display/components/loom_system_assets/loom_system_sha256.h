#pragma once

#include <stdbool.h>
#include <stddef.h>

bool loom_system_sha256(const unsigned char *data, size_t size,
                        unsigned char digest[32]);
