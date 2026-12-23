cmake_minimum_required(VERSION 3.16)
# This file is copied only to a fresh direct child of loom-idea/.deps.
get_filename_component(LOOM_PROJECT_ROOT "${CMAKE_CURRENT_LIST_DIR}/../.." ABSOLUTE)
set(MOSAICO_UTILS_ROOT "${LOOM_PROJECT_ROOT}/.deps/esp-mosaico-utils-c5688aec14fa943ecd3813338cf9b7030dc03734")
set(SDKCONFIG "${CMAKE_BINARY_DIR}/sdkconfig")
set(SDKCONFIG_DEFAULTS "${CMAKE_CURRENT_LIST_DIR}/sdkconfig.defaults")
set(ESP_IRIS_BUILD_PROFILE "usb" CACHE STRING "Iris dependency profile")
list(APPEND EXTRA_COMPONENT_DIRS
    "${MOSAICO_UTILS_ROOT}/ESP-Iris/components/esp_iris"
    "${MOSAICO_UTILS_ROOT}/mosaico-tools/components/esp_mosaico_app_recovery")
include("${MOSAICO_UTILS_ROOT}/mosaico-tools/cmake/mosaico_idf_project.cmake")
project(loom_idea_display_compile VERSION 0.1.0)

# Verify the stage and generate the exact bytes for the display-only provider.
idf_build_get_property(loom_python PYTHON)
set(loom_generated "${CMAKE_CURRENT_BINARY_DIR}/loom-system-assets")
execute_process(COMMAND "${loom_python}" -B "${LOOM_PROJECT_ROOT}/tools/pack_runtime.py"
    --generate-embedded "${CMAKE_CURRENT_LIST_DIR}/runtime-assets"
    --output-dir "${loom_generated}"
    RESULT_VARIABLE loom_assets_result OUTPUT_VARIABLE loom_assets_output
    ERROR_VARIABLE loom_assets_error)
if(NOT loom_assets_result EQUAL 0)
    message(FATAL_ERROR "Hash-checked Loom SYSTEM asset stage rejected: ${loom_assets_output}${loom_assets_error}")
endif()
message(STATUS "${loom_assets_output}")
idf_component_get_property(loom_system_library loom_system_assets COMPONENT_LIB)
target_include_directories(${loom_system_library} PRIVATE "${loom_generated}")
if(NOT "${CONFIG_LUA_MAXSTACK}" STREQUAL "1000000")
    message(FATAL_ERROR "Fixed Lua MAXSTACK configuration required")
endif()
idf_component_get_property(display_lua_library georgik__lua COMPONENT_LIB)
target_compile_definitions(${display_lua_library} PUBLIC CONFIG_LUA_MAXSTACK=${CONFIG_LUA_MAXSTACK})
# No bundle, filesystem packer, legacy top-level patcher or install target.
