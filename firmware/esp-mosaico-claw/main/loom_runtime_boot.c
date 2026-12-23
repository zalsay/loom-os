/*
 * SPDX-FileCopyrightText: 2026 Loom OS contributors
 * SPDX-License-Identifier: Apache-2.0
 */
#include "loom_runtime_boot.h"

#include "esp_log.h"
#include "sdkconfig.h"
#include "freertos/FreeRTOS.h"
#include "freertos/portmacro.h"

#include <stdbool.h>

#if CONFIG_APP_CLAW_CAP_LUA
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>

#include "app_fs.h"
#include "cJSON.h"
#include "cap_lua.h"

#define RUNTIME_DIR "loom-os-runtime"
#define CONFIG_FILE "autostart.json"
#define BOOTSTRAP_FILE "bootstrap.lua"
#define CONFIG_MAX_BYTES 256
#endif

static const char *TAG = "loom_runtime_boot";
static bool s_attempted;
static bool s_ready, s_submit_attempted, s_submitted;
static portMUX_TYPE s_attempt_lock = portMUX_INITIALIZER_UNLOCKED;

static bool claim_boot_attempt(void)
{
    bool claimed = false;
    taskENTER_CRITICAL(&s_attempt_lock);
    if (!s_attempted) {
        s_attempted = true;
        claimed = true;
    }
    taskEXIT_CRITICAL(&s_attempt_lock);
    return claimed;
}

#if CONFIG_APP_CLAW_CAP_LUA
static esp_err_t make_path(char *out, size_t out_size, const char *data_root,
                           const char *leaf)
{
    int length = snprintf(out, out_size, "%s/%s/%s", data_root, RUNTIME_DIR, leaf);
    if (length < 0 || (size_t)length >= out_size) return ESP_ERR_INVALID_SIZE;
    return ESP_OK;
}

static esp_err_t read_enabled_config(const char *path, bool *enabled)
{
    struct stat file_stat;
    if (stat(path, &file_stat) != 0) {
        if (errno == ENOENT) {
            *enabled = false;
            return ESP_OK;
        }
        return ESP_FAIL;
    }
    if (!S_ISREG(file_stat.st_mode) || file_stat.st_size <= 0 ||
        file_stat.st_size > CONFIG_MAX_BYTES) {
        return ESP_ERR_INVALID_SIZE;
    }

    FILE *file = fopen(path, "rb");
    if (!file) return ESP_FAIL;
    char body[CONFIG_MAX_BYTES + 1];
    size_t count = fread(body, 1, sizeof(body), file);
    bool read_failed = ferror(file) != 0;
    bool close_failed = fclose(file) != 0;
    if (read_failed || close_failed || count != (size_t)file_stat.st_size ||
        count > CONFIG_MAX_BYTES) {
        return ESP_FAIL;
    }
    body[count] = '\0';

    const char *parse_end = NULL;
    cJSON *root = cJSON_ParseWithLengthOpts(body, count + 1, &parse_end, 1);
    if (!cJSON_IsObject(root) || cJSON_GetArraySize(root) != 2) {
        cJSON_Delete(root);
        return ESP_ERR_INVALID_ARG;
    }
    const cJSON *schema = cJSON_GetObjectItemCaseSensitive(root, "schema");
    const cJSON *enabled_item = cJSON_GetObjectItemCaseSensitive(root, "enabled");
    if (parse_end != body + count ||
        !cJSON_IsNumber(schema) || schema->valuedouble != 1.0 ||
        !cJSON_IsBool(enabled_item)) {
        cJSON_Delete(root);
        return ESP_ERR_INVALID_ARG;
    }
    *enabled = cJSON_IsTrue(enabled_item);
    cJSON_Delete(root);
    return ESP_OK;
}
#endif

void loom_runtime_boot_status(bool *ready, bool *attempted, bool *submitted)
{
    taskENTER_CRITICAL(&s_attempt_lock);
    *ready=s_ready; *attempted=s_submit_attempted; *submitted=s_submitted;
    taskEXIT_CRITICAL(&s_attempt_lock);
}

esp_err_t loom_runtime_boot_request_start(void)
{
#if !CONFIG_APP_CLAW_CAP_LUA
    return ESP_ERR_NOT_SUPPORTED;
#else
    bool ready,attempted,submitted;
    loom_runtime_boot_status(&ready,&attempted,&submitted);
    if (!ready || attempted) return ESP_ERR_INVALID_STATE;
    const char *data_root = app_fs_storage_base_path();
    if (!data_root || !data_root[0]) return ESP_ERR_INVALID_STATE;
    char bootstrap_path[160];
    esp_err_t err = make_path(bootstrap_path, sizeof(bootstrap_path), data_root, BOOTSTRAP_FILE);
    if (err != ESP_OK) return err;
    struct stat bootstrap_stat;
    if (stat(bootstrap_path, &bootstrap_stat) != 0 || !S_ISREG(bootstrap_stat.st_mode)) {
        ESP_LOGW(TAG, "Loom Runtime autostart enabled but stable bootstrap is unavailable");
        return ESP_ERR_NOT_FOUND;
    }
    /* Shared with autostart: consume before submission, including failed or
     * ambiguous submissions. Never replace another job or create a boot loop. */
    bool claimed=false;
    taskENTER_CRITICAL(&s_attempt_lock);
    if (s_ready && !s_submit_attempted) { s_submit_attempted=true; claimed=true; }
    taskEXIT_CRITICAL(&s_attempt_lock);
    if (!claimed) return ESP_ERR_INVALID_STATE;
    char output[256] = {0};
    err = cap_lua_run_script_async(bootstrap_path, NULL, 0,
                                   "loom_runtime_bootstrap", "loom_runtime_bootstrap",
                                   false, output, sizeof(output));
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "Loom Runtime bootstrap submission failed: %s", esp_err_to_name(err));
        return err;
    }
    taskENTER_CRITICAL(&s_attempt_lock);
    s_submitted=true;
    taskEXIT_CRITICAL(&s_attempt_lock);
    ESP_LOGI(TAG, "Stable Loom Runtime bootstrap submitted asynchronously");
    return ESP_OK;
#endif
}

esp_err_t loom_runtime_boot_start(void)
{
    if (!claim_boot_attempt()) return ESP_ERR_INVALID_STATE;
#if !CONFIG_APP_CLAW_CAP_LUA
    ESP_LOGI(TAG,"Loom Runtime autostart unavailable: Lua capability disabled");
    return ESP_ERR_NOT_SUPPORTED;
#else
    /* Caller is after Claw startup and successful DATA recovery. Native HTTP
     * cannot launch during early boot even if it is already listening. */
    taskENTER_CRITICAL(&s_attempt_lock);
    s_ready=true;
    taskEXIT_CRITICAL(&s_attempt_lock);
    const char *data_root=app_fs_storage_base_path();
    if (!data_root || !data_root[0]) return ESP_ERR_INVALID_STATE;
    char path[160];
    esp_err_t err=make_path(path,sizeof(path),data_root,CONFIG_FILE);
    bool enabled=false;
    if (err==ESP_OK) err=read_enabled_config(path,&enabled);
    if (err!=ESP_OK) {
        ESP_LOGW(TAG,"Loom Runtime autostart config rejected: %s",esp_err_to_name(err));
        return err;
    }
    if (!enabled) {ESP_LOGI(TAG,"Loom Runtime autostart disabled");return ESP_OK;}
    return loom_runtime_boot_request_start();
#endif
}
