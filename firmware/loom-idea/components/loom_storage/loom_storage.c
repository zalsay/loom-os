#include "loom_storage.h"

#include <string.h>

#include "esp_board_manager.h"

/* setup_nand_flash.h is a generated-board header and is deliberately not a
 * public include path of this component.  The board component exports this
 * reviewed function from its whole-archive generated device translation unit. */
extern esp_err_t mosaico_nand_flash_get_space(void *device_handle,
                                               uint64_t *total_bytes,
                                               uint64_t *free_bytes);

static bool s_init_attempted;
static loom_storage_report_t s_report;
static loom_storage_ops_t s_ops;
static void *s_nand_handle;
static char s_data_path[32];
static char s_system_path[32];

static bool path_has_parent_component(const char *path)
{
    /* Reject the sequence outright.  This is stricter than component-wise
     * rejection and keeps all future path joiners inside a fixed root. */
    return path != NULL && strstr(path, "..") != NULL;
}

bool loom_storage_path_valid(const char *path)
{
    if (path == NULL || path[0] != '/' || path[1] == '\0' ||
        strlen(path) >= 32 || path_has_parent_component(path)) {
        return false;
    }
    return true;
}

static esp_err_t board_get_device_handle(const char *name, void **handle)
{
    return esp_board_manager_get_device_handle(name, handle);
}

static esp_err_t board_set_path(claw_path_root_t root, const char *path)
{
    return claw_paths_set(root, path);
}

static esp_err_t board_set_space_provider(claw_path_root_t root,
                                          claw_path_space_provider_t provider,
                                          void *ctx)
{
    return claw_paths_set_space_provider(root, provider, ctx);
}

static esp_err_t storage_space_provider(void *ctx, uint64_t *total_bytes,
                                        uint64_t *free_bytes)
{
    (void)ctx;
    if (s_ops.get_space == NULL || s_nand_handle == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    return s_ops.get_space(s_nand_handle, total_bytes, free_bytes);
}

static esp_err_t storage_init_impl(const loom_storage_ops_t *ops,
                                   const char *data_path,
                                   const char *system_path)
{
    if (ops == NULL || ops->get_device_handle == NULL ||
        ops->get_space == NULL || ops->set_path == NULL ||
        ops->set_space_provider == NULL || !loom_storage_path_valid(data_path) ||
        !loom_storage_path_valid(system_path)) {
        return ESP_ERR_INVALID_ARG;
    }

    s_ops = *ops;
    s_nand_handle = NULL;
    esp_err_t err = s_ops.get_device_handle("nand_flash", &s_nand_handle);
    if (err != ESP_OK) {
        return err;
    }
    if (s_nand_handle == NULL) {
        return ESP_ERR_INVALID_STATE;
    }

    uint64_t total = 0;
    uint64_t free_bytes = 0;
    err = s_ops.get_space(s_nand_handle, &total, &free_bytes);
    if (err != ESP_OK) {
        return err;
    }
    if (total == 0 || free_bytes > total) {
        return ESP_ERR_INVALID_RESPONSE;
    }

    /* Validate both roots before mutating either logical path. */
    err = s_ops.set_path(CLAW_PATH_DATA, data_path);
    if (err != ESP_OK) {
        return err;
    }
    err = s_ops.set_path(CLAW_PATH_SYSTEM, system_path);
    if (err != ESP_OK) {
        return err;
    }
    err = s_ops.set_space_provider(CLAW_PATH_DATA, storage_space_provider,
                                   NULL);
    if (err != ESP_OK) {
        return err;
    }

    s_report.result = ESP_OK;
    s_report.total_bytes = total;
    s_report.free_bytes = free_bytes;
    (void)strcpy(s_data_path, data_path);
    (void)strcpy(s_system_path, system_path);
    s_report.data_path = s_data_path;
    s_report.system_path = s_system_path;
    s_report.ready = true;
    /* The IDEA display profile has no mounted SYSTEM partition or fixed
     * Runtime asset bundle yet, so storage is wired but not publishable as a
     * complete Loom capability. */
    s_report.system_resources_ready = false;
    return ESP_OK;
}

esp_err_t loom_storage_init_with_ops(const loom_storage_ops_t *ops,
                                     const char *data_path,
                                     const char *system_path)
{
    if (s_init_attempted) {
        return ESP_ERR_INVALID_STATE;
    }
    s_init_attempted = true;
    s_report = (loom_storage_report_t){
        .result = ESP_ERR_INVALID_STATE,
        .init_attempted = true,
    };
    esp_err_t err = storage_init_impl(ops, data_path, system_path);
    s_report.result = err;
    if (err != ESP_OK) {
        s_report.ready = false;
        s_report.system_resources_ready = false;
    }
    return err;
}

esp_err_t loom_storage_init(void)
{
    const loom_storage_ops_t ops = {
        .get_device_handle = board_get_device_handle,
        .get_space = mosaico_nand_flash_get_space,
        .set_path = board_set_path,
        .set_space_provider = board_set_space_provider,
    };
    return loom_storage_init_with_ops(&ops, LOOM_STORAGE_DATA_PATH,
                                      LOOM_STORAGE_SYSTEM_PATH);
}

esp_err_t loom_storage_status(loom_storage_report_t *report)
{
    if (report == NULL) {
        return ESP_ERR_INVALID_ARG;
    }
    *report = s_report;
    return s_init_attempted ? ESP_OK : ESP_ERR_INVALID_STATE;
}
