#ifndef LOOM_IDEA_DIAGNOSTIC_PATH_H
#define LOOM_IDEA_DIAGNOSTIC_PATH_H

#include <stdint.h>

#ifndef LOOM_IDEA_DIAG_PATH_PROFILE
#define LOOM_IDEA_DIAG_PATH_PROFILE 0
#endif
#if LOOM_IDEA_DIAG_PATH_PROFILE != 0 && LOOM_IDEA_DIAG_PATH_PROFILE != 1
#error "invalid path profile"
#endif

typedef enum {
    LOOM_PATH_RECOVERY_ATTEMPT,
    LOOM_PATH_TOUCH_WAIT_ATTEMPT,
    LOOM_PATH_LVGL_CLEANUP_CALL,
    LOOM_PATH_RAW_CLEANUP_CALL,
    LOOM_PATH_COUNT,
} loom_diag_path_point_t;

typedef struct {
    uintptr_t lowest_sp;
    uint32_t hits;
} loom_diag_path_sample_t;

typedef struct {
    uint32_t request_id;
    loom_diag_path_sample_t points[LOOM_PATH_COUNT];
} loom_diag_path_record_t;

int loom_diag_path_read(uint32_t request_id, loom_diag_path_record_t *out);

#if LOOM_IDEA_DIAG_PATH_PROFILE
void loom_diag_path_mark(loom_diag_path_point_t point, uintptr_t sp);
#if defined(__riscv) && !defined(LOOM_IDEA_DIAG_PATH_HOST_TEST)
#define LOOM_DIAG_PATH_SP(out, point) __asm__ volatile ("mv %0, sp" : "=r"(out) : : "memory")
#elif defined(LOOM_IDEA_DIAG_PATH_HOST_TEST) && !defined(__riscv)
uintptr_t loom_diag_path_fake_sp(loom_diag_path_point_t point);
#define LOOM_DIAG_PATH_SP(out, point) ((out) = loom_diag_path_fake_sp(point))
#else
#error "path stack sampling requires the S31 target or the isolated host fixture"
#endif
#define LOOM_DIAG_PATH_MARK(point) do { \
    uintptr_t loom_path_sp; \
    LOOM_DIAG_PATH_SP(loom_path_sp, point); \
    loom_diag_path_mark(point, loom_path_sp); \
} while (0)
#else
#define LOOM_DIAG_PATH_MARK(point) ((void)0)
#endif
#endif
