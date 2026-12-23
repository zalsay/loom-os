#pragma once

#include "../managed_launcher_432/wiring.h"

bool loom441_service_complete(const void *vm, const void *identity,
                              const void *display, const void *root,
                              uint32_t ticket, uint32_t *generation);

/* The task identity has already been collected outside any spinlock. */
bool loom441_owner_complete(loom418_owner_t owner, uint32_t ticket,
                            bool success, const void *task);
