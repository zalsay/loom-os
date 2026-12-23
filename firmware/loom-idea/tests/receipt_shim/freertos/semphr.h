#pragma once
#include "freertos/FreeRTOS.h"
#include <stdint.h>
typedef uint32_t TickType_t;
#define pdTRUE 1
#define pdMS_TO_TICKS(v) ((TickType_t)(v))
typedef void *SemaphoreHandle_t;
int xSemaphoreTake(SemaphoreHandle_t handle, TickType_t timeout);
int xSemaphoreGive(SemaphoreHandle_t handle);
void vSemaphoreDelete(SemaphoreHandle_t handle);
