if(CMAKE_BUILD_EARLY_EXPANSION)
    # Dependency discovery must not generate assets into its script directory.
    idf_component_register(SRCS "loom_lua.c" INCLUDE_DIRS "include" REQUIRES lua_5_5_0_7)
    return()
endif()
idf_build_get_property(python PYTHON)
get_filename_component(loom_source_root "${CMAKE_CURRENT_LIST_DIR}/../../../.." ABSOLUTE)
set(core_generator "${CMAKE_CURRENT_LIST_DIR}/../../tools/pack_core.py")
set(core_generated "${CMAKE_CURRENT_BINARY_DIR}/core_assets")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
    "${core_generator}" "${loom_source_root}/core/errors.lua"
    "${loom_source_root}/core/navigation.lua" "${loom_source_root}/api/nav.lua")
execute_process(COMMAND "${python}" -B "${core_generator}" --output-dir "${core_generated}"
    RESULT_VARIABLE core_result OUTPUT_VARIABLE core_output ERROR_VARIABLE core_error)
if(NOT core_result EQUAL 0)
    message(FATAL_ERROR "Pinned Loom core assets rejected: ${core_output}${core_error}")
endif()
idf_component_register(SRCS "loom_lua.c" INCLUDE_DIRS "include" PRIV_INCLUDE_DIRS "${core_generated}"
    REQUIRES lua_5_5_0_7)
