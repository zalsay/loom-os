# Keep the retained 24 KiB window without removing image verification or recovery.
# The pinned upstream already uses -Oz for its other bootloader-only paths.
idf_component_register(REQUIRES esp_image_verify)

# IDF first expands dependencies in script mode, before library targets exist.
if(CMAKE_BUILD_EARLY_EXPANSION)
    return()
endif()

if(NOT BOOTLOADER_BUILD)
    message(FATAL_ERROR "loom_boot_size is bootloader-only")
endif()

idf_component_get_property(verify_lib esp_image_verify COMPONENT_LIB)
if(NOT TARGET "${verify_lib}")
    message(FATAL_ERROR "loom_boot_size: esp_image_verify target is missing")
endif()
get_target_property(verify_type "${verify_lib}" TYPE)
get_target_property(verify_imported "${verify_lib}" IMPORTED)
if(NOT verify_type STREQUAL "STATIC_LIBRARY" OR verify_imported)
    message(FATAL_ERROR "loom_boot_size requires a local STATIC_LIBRARY")
endif()

# PRIVATE and confined to this bootloader subproject; app compilation is unchanged.
target_compile_options("${verify_lib}" PRIVATE -Oz)
message(STATUS "Loom bootloader: esp_image_verify PRIVATE -Oz (verification retained)")
