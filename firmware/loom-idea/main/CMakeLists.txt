idf_component_register(SRCS "main.c" "loom_rpc.c" "loom_platform_lua_probe.c"
    INCLUDE_DIRS "." REQUIRES loom_control loom_lua esp_iris esp_mosaico_app_recovery esp_timer freertos)
