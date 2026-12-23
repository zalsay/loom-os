#pragma once
#include "esp_err.h"
#define LOOM_ROM_ROOT "/loomrom"
#define LOOM_ROM_FILE "/launcher.lua"
esp_err_t loom_rom_mount(void);
