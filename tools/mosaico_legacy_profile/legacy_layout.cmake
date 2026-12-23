# Isolated six-partition image build. Intentionally NOT a flash profile.
math(EXPR legacy_table_offset "${CONFIG_PARTITION_TABLE_OFFSET}")
if(NOT legacy_table_offset EQUAL 0x9000)
    message(FATAL_ERROR "Legacy build requires the retained table at 0x9000")
endif()
if(NOT CONFIG_PARTITION_TABLE_CUSTOM_FILENAME STREQUAL "partitions.legacy.csv")
    message(FATAL_ERROR "Legacy build requires the reviewed six-partition CSV")
endif()
foreach(spec "factory|0x20000|0x7d0000" "ui_apps|0x7f0000|0x320000" "system|0xb10000|0x2ee000")
    string(REPLACE "|" ";" fields "${spec}")
    list(GET fields 0 label)
    list(GET fields 1 expected_offset)
    list(GET fields 2 expected_size)
    partition_table_get_partition_info(actual_offset "--partition-name ${label}" "offset")
    partition_table_get_partition_info(actual_size "--partition-name ${label}" "size")
    math(EXPR actual_offset "${actual_offset}")
    math(EXPR actual_size "${actual_size}")
    math(EXPR expected_offset "${expected_offset}")
    math(EXPR expected_size "${expected_size}")
    if(NOT actual_offset EQUAL expected_offset OR NOT actual_size EQUAL expected_size)
        message(FATAL_ERROR "Legacy partition ${label} differs from the reviewed field layout")
    endif()
endforeach()

idf_build_get_property(legacy_build_dir BUILD_DIR)
idf_build_get_property(legacy_app_name EXECUTABLE_NAME)
partition_table_add_check_size_target(loom_legacy_factory_size
    BINARY_PATH "${legacy_build_dir}/${legacy_app_name}.bin"
    PARTITION_TYPE app PARTITION_SUBTYPE factory DEPENDS app)

# Build app/partition metadata/resources only. The existing device bootloader is
# retained; building this target neither builds nor packages a replacement.
add_custom_target(loom_legacy_images
    DEPENDS app partition_table_bin assets_ui_apps_bin littlefs_system_bin loom_legacy_factory_size)

# Fail before any generated esptool invocation. Also clear the image lists so
# flasher_args is not mistaken for an approved legacy install/update package.
add_custom_target(loom_legacy_no_device
    COMMAND ${CMAKE_COMMAND} -E echo "BLOCKED: legacy image build is not authorized to access a device"
    COMMAND ${CMAKE_COMMAND} -E false
    VERBATIM)
function(loom_legacy_block_directory directory)
    get_property(legacy_targets DIRECTORY "${directory}" PROPERTY BUILDSYSTEM_TARGETS)
    foreach(target IN LISTS legacy_targets)
        if(target MATCHES "(^flash$|(^|-)flash$|^erase[-_]|^monitor$|^merge-bin$|efuse)")
            add_dependencies(${target} loom_legacy_no_device)
            foreach(property FLASH_FILE FLASH_ENTRY IMAGES ENCRYPTED_IMAGES NON_ENCRYPTED_IMAGES)
                set_property(TARGET ${target} PROPERTY ${property} "")
            endforeach()
        endif()
    endforeach()
    get_property(children DIRECTORY "${directory}" PROPERTY SUBDIRECTORIES)
    foreach(child IN LISTS children)
        loom_legacy_block_directory("${child}")
    endforeach()
endfunction()
function(loom_legacy_block_all)
    loom_legacy_block_directory("${CMAKE_SOURCE_DIR}")
endfunction()
# Run after every component has registered its images/flash targets.
cmake_language(DEFER CALL loom_legacy_block_all)
message(STATUS "Legacy images only: factory@0x20000; ui_apps@0x7f0000; system@0xb10000; flash targets blocked")
