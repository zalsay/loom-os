cmake_minimum_required(VERSION 3.16)
set(MOSAICO_UTILS_ROOT "${CMAKE_CURRENT_LIST_DIR}/.deps/esp-mosaico-utils-c5688aec14fa943ecd3813338cf9b7030dc03734")
set(LOOM_LUA_ROOT "${CMAKE_CURRENT_LIST_DIR}/.deps/lua_5_5_0_7")
if(NOT EXISTS "${MOSAICO_UTILS_ROOT}/ESP-Iris/components/esp_iris/include/esp_iris.h")
    message(FATAL_ERROR "Prepare pinned dependencies first; see README.md")
endif()
if(NOT EXISTS "${LOOM_LUA_ROOT}/include/luaconf.h")
    message(FATAL_ERROR "Prepare verified Lua 5.5.0~7 with tools/prepare_lua.py first")
endif()
set(SDKCONFIG "${CMAKE_BINARY_DIR}/sdkconfig")
set(SDKCONFIG_DEFAULTS "${CMAKE_CURRENT_LIST_DIR}/sdkconfig.defaults")
set(ESP_IRIS_BUILD_PROFILE "usb" CACHE STRING "Iris transport dependency profile")
list(APPEND EXTRA_COMPONENT_DIRS
    "${LOOM_LUA_ROOT}"
    "${MOSAICO_UTILS_ROOT}/ESP-Iris/components/esp_iris"
    "${MOSAICO_UTILS_ROOT}/mosaico-tools/components/esp_mosaico_app_recovery")
include("${MOSAICO_UTILS_ROOT}/mosaico-tools/cmake/mosaico_idf_project.cmake")
project(loom_idea VERSION 0.1.0)
# The pinned luaconf.h references this Kconfig symbol without including
# sdkconfig.h. Export the same explicit definition to Lua and its consumers.
if(NOT "${CONFIG_LUA_MAXSTACK}" STREQUAL "1000000")
    message(FATAL_ERROR "Loom's fixed Lua probe requires CONFIG_LUA_MAXSTACK=1000000")
endif()
idf_component_get_property(loom_lua_library lua_5_5_0_7 COMPONENT_LIB)
target_compile_definitions(${loom_lua_library} PUBLIC CONFIG_LUA_MAXSTACK=${CONFIG_LUA_MAXSTACK})
include("${MOSAICO_UTILS_ROOT}/mosaico-tools/cmake/system_update.cmake")
