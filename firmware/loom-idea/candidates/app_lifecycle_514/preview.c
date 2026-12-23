/* Host only: use the same storage and JSON bindings as the display profile.
 * Only the platform path, module registry and board peripherals are simulated. */
#include <stdlib.h>
#include <assert.h>
#include "lauxlib.h"
#include "lualib.h"
#include "esp_err.h"

static const char *claw_paths_get(int root)
{
    assert(root == 0);
    return getenv("LOOM_PREVIEW_DATA");
}
#define CLAW_PATH_DATA 0
#define claw_paths_get_space(...) ESP_ERR_FAIL
#define esp_err_to_name(err) "space query unavailable"
#define cap_lua_register_module(...) ESP_ERR_FAIL
#include "lua_module_storage.c"
#include "lua_module_json.c"

static void open_runtime(lua_State *L)
{
    luaL_openlibs(L);
    luaL_requiref(L, "storage", luaopen_storage, 0);
    lua_pop(L, 1);
    luaL_requiref(L, "json", luaopen_json, 0);
    lua_pop(L, 1);
}

#undef luaL_openlibs
#define luaL_openlibs open_runtime
#include "../ui_kit_511/preview.c"
