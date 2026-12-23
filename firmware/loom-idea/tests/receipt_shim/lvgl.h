#pragma once
#include "../display_shim/lvgl.h"
typedef struct host_indev lv_indev_t;
bool lv_obj_is_valid(const lv_obj_t *obj);
void lv_obj_delete(lv_obj_t *obj);
