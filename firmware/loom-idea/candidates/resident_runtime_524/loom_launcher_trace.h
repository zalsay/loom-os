#pragma once
#include <stdint.h>

/* Only the display owner writes. The first launch is independent of reopens. */
enum loom_trace_stage {
    TRACE_IDLE, TRACE_VM, TRACE_DISPLAY, TRACE_BIND, TRACE_SETUP, TRACE_FRAME,
    TRACE_ADMITTED, TRACE_NO_SYSTEM, TRACE_NO_VM, TRACE_DISPLAY_ERROR,
    TRACE_BIND_ERROR, TRACE_SETUP_ERROR, TRACE_FRAME_REJECTED, TRACE_LOOP_ERROR,
    TRACE_BAD_RETURN, TRACE_CLEANUP_ERROR, TRACE_EXITED
};
typedef struct {
    enum loom_trace_stage stage;
    int32_t native, lua_status, top, type;
    uint32_t module, line;
} loom_trace_t;
void loom_trace_record(uint64_t job, loom_trace_t sample);
#define LOOM_TRACE(job, point, code) \
    loom_trace_record((job), (loom_trace_t){.stage=(point), .native=(code), .type=-1})
