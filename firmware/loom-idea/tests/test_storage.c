#include "loom_storage.h"

#include <stdio.h>
#include <string.h>

#define CHECK(condition) do { \
    if (!(condition)) { \
        fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition); \
        return 1; \
    } \
} while (0)

typedef struct {
    int get_handle_calls;
    int get_space_calls;
    int set_path_calls;
    int set_provider_calls;
    int set_path_fail;
    int set_provider_fail;
    int get_handle_result;
    int get_space_result;
    void *handle;
    uint64_t total;
    uint64_t free_bytes;
    claw_path_space_provider_t provider;
    void *provider_ctx;
} fixture_t;

static fixture_t f;

/* Link-only stubs for the production wrapper; scenarios exercise the
 * injected seam and never call these hardware-facing symbols. */
esp_err_t esp_board_manager_get_device_handle(const char *name, void **handle)
{
    (void)name;
    (void)handle;
    return ESP_ERR_FAIL;
}

esp_err_t mosaico_nand_flash_get_space(void *handle, uint64_t *total,
                                       uint64_t *free_bytes)
{
    (void)handle;
    (void)total;
    (void)free_bytes;
    return ESP_ERR_FAIL;
}

esp_err_t claw_paths_set(claw_path_root_t root, const char *path)
{
    (void)root;
    (void)path;
    return ESP_ERR_FAIL;
}

esp_err_t claw_paths_set_space_provider(claw_path_root_t root,
                                        claw_path_space_provider_t provider,
                                        void *ctx)
{
    (void)root;
    (void)provider;
    (void)ctx;
    return ESP_ERR_FAIL;
}

static esp_err_t get_handle(const char *name, void **handle)
{
    CHECK(strcmp(name, "nand_flash") == 0);
    ++f.get_handle_calls;
    *handle = f.handle;
    return f.get_handle_result;
}

static esp_err_t get_space(void *handle, uint64_t *total, uint64_t *free_bytes)
{
    CHECK(handle == f.handle);
    ++f.get_space_calls;
    *total = f.total;
    *free_bytes = f.free_bytes;
    return f.get_space_result;
}

static esp_err_t set_path(claw_path_root_t root, const char *path)
{
    CHECK(root == CLAW_PATH_DATA || root == CLAW_PATH_SYSTEM);
    CHECK(path != NULL);
    ++f.set_path_calls;
    return f.set_path_fail ? ESP_ERR_FAIL : ESP_OK;
}

static esp_err_t set_provider(claw_path_root_t root,
                              claw_path_space_provider_t provider,
                              void *ctx)
{
    CHECK(root == CLAW_PATH_DATA);
    CHECK(provider != NULL);
    ++f.set_provider_calls;
    f.provider = provider;
    f.provider_ctx = ctx;
    return f.set_provider_fail ? ESP_ERR_FAIL : ESP_OK;
}

static loom_storage_ops_t ops(void)
{
    return (loom_storage_ops_t){
        .get_device_handle = get_handle,
        .get_space = get_space,
        .set_path = set_path,
        .set_space_provider = set_provider,
    };
}

static void reset_fixture(void)
{
    memset(&f, 0, sizeof(f));
    f.handle = (void *)(uintptr_t)0x1234;
    f.total = 1024 * 1024;
    f.free_bytes = 512 * 1024;
}

static int happy(void)
{
    reset_fixture();
    loom_storage_ops_t o = ops();
    CHECK(loom_storage_init_with_ops(&o, "/nand", "/system") == ESP_OK);
    CHECK(f.get_handle_calls == 1 && f.get_space_calls == 1);
    CHECK(f.set_path_calls == 2 && f.set_provider_calls == 1);
    uint64_t total = 0, free_bytes = 0;
    CHECK(f.provider(f.provider_ctx, &total, &free_bytes) == ESP_OK);
    CHECK(total == f.total && free_bytes == f.free_bytes);
    loom_storage_report_t report;
    CHECK(loom_storage_status(&report) == ESP_OK);
    CHECK(report.ready && !report.system_resources_ready);
    CHECK(strcmp(report.data_path, "/nand") == 0);
    CHECK(strcmp(report.system_path, "/system") == 0);
    return 0;
}

static int empty_path(void)
{
    reset_fixture();
    loom_storage_ops_t o = ops();
    CHECK(loom_storage_init_with_ops(&o, "", "/system") == ESP_ERR_INVALID_ARG);
    CHECK(f.get_handle_calls == 0);
    CHECK(loom_storage_init_with_ops(&o, "/nand", "/system") == ESP_ERR_INVALID_STATE);
    return 0;
}

static int relative_path(void)
{
    reset_fixture();
    loom_storage_ops_t o = ops();
    CHECK(loom_storage_init_with_ops(&o, "nand", "/system") == ESP_ERR_INVALID_ARG);
    CHECK(f.get_handle_calls == 0);
    return 0;
}

static int parent_path(void)
{
    reset_fixture();
    loom_storage_ops_t o = ops();
    CHECK(loom_storage_init_with_ops(&o, "/nand/../tmp", "/system") == ESP_ERR_INVALID_ARG);
    CHECK(loom_storage_init_with_ops(&o, "/nand", "/system") == ESP_ERR_INVALID_STATE);
    CHECK(f.get_handle_calls == 0);
    return 0;
}

static int missing_handle(void)
{
    reset_fixture();
    f.handle = NULL;
    loom_storage_ops_t o = ops();
    CHECK(loom_storage_init_with_ops(&o, "/nand", "/system") == ESP_ERR_INVALID_STATE);
    CHECK(f.get_handle_calls == 1 && f.get_space_calls == 0);
    return 0;
}

static int space_failure(void)
{
    reset_fixture();
    f.get_space_result = ESP_ERR_FAIL;
    loom_storage_ops_t o = ops();
    CHECK(loom_storage_init_with_ops(&o, "/nand", "/system") == ESP_ERR_FAIL);
    CHECK(f.get_handle_calls == 1 && f.get_space_calls == 1);
    CHECK(f.set_path_calls == 0 && f.set_provider_calls == 0);
    return 0;
}

static int invalid_space(void)
{
    reset_fixture();
    f.free_bytes = f.total + 1;
    loom_storage_ops_t o = ops();
    CHECK(loom_storage_init_with_ops(&o, "/nand", "/system") == ESP_ERR_INVALID_RESPONSE);
    CHECK(f.set_path_calls == 0);
    return 0;
}

static int duplicate_init(void)
{
    reset_fixture();
    loom_storage_ops_t o = ops();
    CHECK(loom_storage_init_with_ops(&o, "/nand", "/system") == ESP_OK);
    CHECK(loom_storage_init_with_ops(&o, "/nand", "/system") == ESP_ERR_INVALID_STATE);
    CHECK(f.get_handle_calls == 1 && f.set_path_calls == 2);
    return 0;
}

static int failure_no_retry(void)
{
    reset_fixture();
    f.get_handle_result = ESP_ERR_FAIL;
    loom_storage_ops_t o = ops();
    CHECK(loom_storage_init_with_ops(&o, "/nand", "/system") == ESP_ERR_FAIL);
    f.get_handle_result = ESP_OK;
    CHECK(loom_storage_init_with_ops(&o, "/nand", "/system") == ESP_ERR_INVALID_STATE);
    CHECK(f.get_handle_calls == 1);
    return 0;
}

static int path_contract(void)
{
    CHECK(loom_storage_path_valid("/nand"));
    CHECK(loom_storage_path_valid("/system/apps"));
    CHECK(!loom_storage_path_valid(NULL));
    CHECK(!loom_storage_path_valid(""));
    CHECK(!loom_storage_path_valid("nand"));
    CHECK(!loom_storage_path_valid("/nand/../tmp"));
    return 0;
}

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    int (*scenario)(void) = NULL;
    if (!strcmp(argv[1], "happy")) scenario = happy;
    else if (!strcmp(argv[1], "empty_path")) scenario = empty_path;
    else if (!strcmp(argv[1], "relative_path")) scenario = relative_path;
    else if (!strcmp(argv[1], "parent_path")) scenario = parent_path;
    else if (!strcmp(argv[1], "missing_handle")) scenario = missing_handle;
    else if (!strcmp(argv[1], "space_failure")) scenario = space_failure;
    else if (!strcmp(argv[1], "invalid_space")) scenario = invalid_space;
    else if (!strcmp(argv[1], "duplicate_init")) scenario = duplicate_init;
    else if (!strcmp(argv[1], "failure_no_retry")) scenario = failure_no_retry;
    else if (!strcmp(argv[1], "path_contract")) scenario = path_contract;
    if (scenario == NULL) return 2;
    int result = scenario();
    if (result == 0) printf("PASS %s\n", argv[1]);
    return result;
}
