idf_component_register(SRCS "loom_display.c" INCLUDE_DIRS "include"
    REQUIRES loom_owner display_service freertos esp_timer)
