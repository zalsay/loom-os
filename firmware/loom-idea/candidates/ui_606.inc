/* 606: plain-text HTTP model save. Extends 605 Wi-Fi remembering.
 * Changes from ui_605: model_store_575.inc -> model_profile_606.inc +
 * model_store_606.inc + model_submit_606.inc. HTTP POST handler in
 * sta_static_606.c calls loom_form_submit directly. */
#include "lvgl.h"
#include <stdlib.h>
#include <string.h>
#include "model_profile_606.inc"
#ifndef LOOM584_HOST
#include "model_store_606.inc"
#include "model_submit_606.inc"
#include "sta_575.inc"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#endif
#include <stdatomic.h>

/* LOOM_603_SHARED_TOKENS */
LV_FONT_DECLARE(lv_font_montserrat_24)
LV_FONT_DECLARE(lv_font_montserrat_36)
enum { L603_BAR=32,L603_MARGIN=32,L603_WIDTH=416,L603_FOOT=324,L603_BODY_H=212 };
