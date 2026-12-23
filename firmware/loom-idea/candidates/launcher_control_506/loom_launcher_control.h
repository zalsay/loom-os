#pragma once

#include <stdbool.h>

enum {
    LOOM506_SCHEMA = 1,
    LOOM506_STATUS_BYTES = 1,
    LOOM506_QUERY_BYTES = 16,
    LOOM506_REPLY_BYTES = 24,
    LOOM506_TTL_US = 1500000,
};

enum loom506_view {
    LOOM506_OFF = 0, LOOM506_LAUNCHER, LOOM506_DEMO, LOOM506_SETTINGS,
    LOOM506_CLOSING, LOOM506_IDEA_HOME, LOOM506_FAILED,
};
enum loom506_action { LOOM506_OPEN_DEMO = 1, LOOM506_BACK, LOOM506_EXIT };
enum loom506_outcome {
    LOOM506_NONE = 0, LOOM506_QUEUED, LOOM506_RUNNING, LOOM506_APPLIED,
    LOOM506_VIEW_CHANGED, LOOM506_EXPIRED, LOOM506_ACTION_FAILED,
};

/* Only the existing display owner calls these functions. No VM or LVGL
 * pointer crosses into the Iris worker. */
void loom506_publish(enum loom506_view view);
void loom506_finish(bool home_presented);
unsigned loom506_take(void);
