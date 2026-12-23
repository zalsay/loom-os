/* The launcher owns updates. Voice reads only the committed output level. */
typedef struct { uint8_t brightness, volume; } levels676;
static bool valid676(const levels676 *p) {
    return p->brightness >= 5 && p->brightness <= 100 && p->volume <= 100;
}
#include "levels_io.inc"

extern esp_err_t lcd_panel_set_brightness_entry_t(esp_lcd_panel_handle_t panel, uint8_t percent);
static esp_err_t panel676(esp_lcd_panel_handle_t panel, uint8_t percent, void *ctx) {
    (void)ctx;
    return lcd_panel_set_brightness_entry_t(panel, percent);
}
static uint8_t brightness676 = 100;
static atomic_uint volume676 = 40;

static void restore676(void) {
    display_service_set_brightness_provider(panel676, NULL);
    levels676 p;
    if (load676(&p) != M575_OK) return;
    atomic_store(&volume676, p.volume);
    if (display_service_set_brightness(p.brightness) == ESP_OK) brightness676 = p.brightness;
}

static bool change676(unsigned which, int64_t value) {
    if (which > 1 || value < (which ? 0 : 5) || value > 100) return false;
    levels676 p = {brightness676, atomic_load(&volume676)};
    if (which) {
        if (value == p.volume) return true;
        p.volume = value;
    } else {
        if (value == p.brightness) return true;
        if (display_service_set_brightness(value) != ESP_OK) return false;
        p.brightness = value;
    }
    if (!write676(&p)) {
        if (!which && display_service_set_brightness(brightness676) != ESP_OK)
            brightness676 = p.brightness;
        return false;
    }
    brightness676 = p.brightness;
    atomic_store(&volume676, p.volume);
    return true;
}
