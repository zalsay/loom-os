#include "esp_iris.h"
#include <errno.h>
#include <stdatomic.h>
#include <sys/stat.h>

#ifndef LOOM_DATA_PATH
#define LOOM_DATA_PATH "/nand"
#endif
#define LOOM_ROOT_DIR LOOM_DATA_PATH "/loom-os"
#define LOOM_PACKAGE_DIR LOOM_ROOT_DIR "/packages"

static atomic_int loom_package_state = ESP_ERR_INVALID_STATE;

static esp_err_t loom_package_status(void *ctx)
{
    (void)ctx;
    return atomic_load(&loom_package_state);
}

static esp_err_t loom_package_register(void)
{
    const esp_iris_file_volume_config_t volume = {
        .id = "loom-pkgs",
        .base_path = LOOM_PACKAGE_DIR,
        .capabilities = ESP_IRIS_FILE_VOLUME_READ | ESP_IRIS_FILE_VOLUME_LIST |
                        ESP_IRIS_FILE_VOLUME_WRITE,
    };
    return esp_iris_file_volume_register_deferred(&volume, loom_package_status, NULL);
}

static bool loom_ensure_directory(const char *path)
{
    if (mkdir(path, 0700) != 0 && errno != EEXIST) return false;
    struct stat st;
#ifdef ESP_PLATFORM
    /* NAND on IDF has no symlinks or lstat. */
    if (stat(path, &st) != 0) return false;
#else
    if (lstat(path, &st) != 0) return false;
#endif
    return S_ISDIR(st.st_mode) && !S_ISLNK(st.st_mode);
}

static esp_err_t loom_package_publish(bool ready)
{
    const esp_err_t status = ready && loom_ensure_directory(LOOM_ROOT_DIR) &&
        loom_ensure_directory(LOOM_PACKAGE_DIR) ? ESP_OK : ESP_FAIL;
    atomic_store(&loom_package_state, status);
    return status;
}
