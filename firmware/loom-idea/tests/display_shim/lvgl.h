#pragma once
#include <stdint.h>
typedef struct host_display lv_display_t;
typedef struct host_obj lv_obj_t;
lv_obj_t *lv_obj_create(lv_obj_t *parent);
lv_obj_t *lv_label_create(lv_obj_t *parent);
void lv_label_set_text(lv_obj_t *label, const char *text);
void lv_obj_center(lv_obj_t *obj);
void lv_obj_delete(lv_obj_t *obj);
int32_t lv_display_get_horizontal_resolution(const lv_display_t *display);
int32_t lv_display_get_vertical_resolution(const lv_display_t *display);
