/*
 * SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
 *
 * SPDX-License-Identifier: Apache-2.0
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <string.h>

#define LOOM_CONTROL_RUNTIME_PATH "/loom-os-runtime"

/* Paths reaching the storage resolver must already have one unambiguous form. */
static inline bool loom_control_path_is_canonical(const char *path)
{
    if (!path || path[0] != '/') {
        return false;
    }
    if (path[1] == '\0') {
        return true;
    }

    const char *segment = path + 1;
    for (const char *p = segment;; ++p) {
        const unsigned char ch = (unsigned char)*p;
        if (ch == '%' || ch == '\\' || (ch != 0 && ch < 0x20) || ch == 0x7f) {
            return false;
        }
        if (ch == '/' || ch == '\0') {
            const size_t length = (size_t)(p - segment);
            if (length == 0 || (length == 1 && segment[0] == '.') ||
                (length == 2 && segment[0] == '.' && segment[1] == '.')) {
                return false;
            }
            if (ch == '\0') {
                return true;
            }
            segment = p + 1;
        }
    }
}

static inline bool loom_control_path_is_runtime_subtree(const char *path)
{
    static const size_t runtime_length = sizeof(LOOM_CONTROL_RUNTIME_PATH) - 1;
    if (!loom_control_path_is_canonical(path)) {
        return false;
    }
    const size_t length = strlen(path);
    return length >= runtime_length &&
           strncmp(path, LOOM_CONTROL_RUNTIME_PATH, runtime_length) == 0 &&
           (length == runtime_length || path[runtime_length] == '/');
}

/* True when deleting path recursively would remove or contain the protected tree. */
static inline bool loom_control_path_is_runtime_delete_target(const char *path)
{
    if (!loom_control_path_is_canonical(path)) {
        return false;
    }
    if (loom_control_path_is_runtime_subtree(path)) {
        return true;
    }

    static const size_t runtime_length = sizeof(LOOM_CONTROL_RUNTIME_PATH) - 1;
    return strcmp(path, "/") == 0 ||
           (strlen(path) < runtime_length &&
            strncmp(LOOM_CONTROL_RUNTIME_PATH, path, strlen(path)) == 0 &&
            LOOM_CONTROL_RUNTIME_PATH[strlen(path)] == '/');
}
