#pragma once
#include <assert.h>
#include <stdio.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdbool.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
typedef int esp_err_t,BaseType_t;
typedef unsigned UBaseType_t,TickType_t;
typedef void *SemaphoreHandle_t,*QueueHandle_t,*TaskHandle_t;
typedef void (*TaskFunction_t)(void *);
enum { ESP_FAIL=-1, ESP_OK, ESP_ERR_INVALID_ARG, ESP_ERR_NO_MEM,ESP_ERR_TIMEOUT,ESP_ERR_INVALID_STATE,
       ESP_ERR_NOT_FOUND,ESP_ERR_NOT_SUPPORTED,ESP_ERR_INVALID_SIZE,tskNO_AFFINITY=-1,tskIDLE_PRIORITY=0,
       pdPASS=1,pdTRUE=1,pdFALSE=0 };
#define portMAX_DELAY UINT32_MAX
#define pdMS_TO_TICKS(x) (x)
#define ESP_LOGI(...)
#define ESP_LOGD(...)
#define ESP_LOGE(...)
#define ESP_LOGW(...)
#define xSemaphoreTake(a,b) pdTRUE
#define xSemaphoreGive(a) ((void)0)
#define xSemaphoreCreateMutex() ((void *)1)
#define vSemaphoreDelete(x) ((void)0)
#define xTaskGetTickCount() 1u
#define vTaskDelay(t) abort()
#define vQueueDelete(q) free(q)
#define vTaskDelete(t) ((void)0)
#define claw_utils_time_now_ms() 1
#define claw_utils_utf8_prefix_len(s,n) (n)
#define esp_err_to_name(e) "error"
static inline char *claw_utils_string_dup(const char *s) { return s?strdup(s):NULL; }
static inline char *claw_utils_string_dup_printf(const char *fmt,...) {
    char *s=NULL;
    va_list ap;
    va_start(ap,fmt);
    vasprintf(&s,fmt,ap);
    va_end(ap);
    return s;
}
QueueHandle_t xQueueCreate(unsigned,size_t);
int xQueueSend(QueueHandle_t,const void *,unsigned);
int xQueueReceive(QueueHandle_t,void *,unsigned);
