/* Included by the app_main display-owner TU, not exported to RPC or Lua. */
#include "esp_ota_ops.h"

/* Probe image state first. A previously confirmed app still autostarts, but
 * does not write OTA or recovery metadata on every boot. */
static bool launcher_pending_verify(void)
{
    const esp_partition_t *running = esp_ota_get_running_partition();
    esp_ota_img_states_t state;
    const esp_err_t error = running ? esp_ota_get_state_partition(running, &state) :
                                     ESP_ERR_INVALID_STATE;
    if (error != ESP_OK) {
        ESP_LOGI(TAG, "Loom IDEA image state unavailable; confirmation skipped: %s",
                 esp_err_to_name(error));
        return false;
    }
    return state == ESP_OTA_IMG_PENDING_VERIFY;
}

static bool launcher_touch_current(void)
{
    bool registered = false;
    display_service_info_t info = {0};
    return display_service_session_get_info(s_resident_launcher.display, &info) == ESP_OK &&
           info.touch_available &&
           display_service_lvgl_touch_registered(&registered) == ESP_OK && registered;
}

static bool launcher_first_frame(lua_State *vm)
{
    const int64_t now = esp_timer_get_time();
    const int64_t span = INT64_C(5000000);
    if (now < 0 || now > INT64_MAX - span || !loom_system_vfs_mounted() ||
            !launcher_touch_current())
        return false;
    const int64_t deadline = now + span;
    lv_display_t *display = NULL;
    if (loom_borrow_lvgl_arm_first(vm, s_resident_launcher.display, deadline, &display) != ESP_OK)
        return false;

    /* No display lock is held while waiting. No Lua runs or can navigate
     * the root between the proof and the owner's optional confirmation. */
    const bool pending = launcher_pending_verify();
    int64_t last = now;
    for (;;) {
        const int64_t before = esp_timer_get_time();
        if (before < last || before >= deadline)
            return false;
        loom_diag_status_t receipt = {0};
        const esp_err_t error = loom_diag_launcher_poll(display, &receipt);
        const int64_t after = esp_timer_get_time();
        if (after < before || after >= deadline)
            return false;
        last = after;
        if (error == ESP_OK && loom_diag_has_receipt(&receipt)) {
            if (!launcher_touch_current() || !loom_system_vfs_mounted())
                return false;
            /* Recheck root/lease/fault after the touch query. The same
             * display owner remains alive, but Iris executes outside locks. */
            loom_diag_status_t current = {0};
            if (loom_diag_launcher_poll(display, &current) == ESP_OK &&
                    loom_diag_has_receipt(&current) && current.ticket == receipt.ticket &&
                    current.generation == receipt.generation) {
                const int64_t checked = esp_timer_get_time();
                if (checked < last || checked >= deadline)
                    return false;
                const esp_err_t accepted = pending ? loom_launcher_accept_once() : ESP_OK;
                ESP_LOGI(TAG, "Launcher first frame: generation=%lu ticket=%llu",
                         (unsigned long)current.generation, (unsigned long long)current.ticket);
                if (pending) {
                    ESP_LOGI(TAG, "Loom IDEA installation confirmation: %s",
                             esp_err_to_name(accepted));
                    /* Keep UI usable on an indeterminate/partial write.
                     * Do not retry confirmation or infer rollback state. */
                }
                return true;
            }
        } else if (error != ESP_ERR_TIMEOUT &&
                   (error != ESP_OK || receipt.state != LOOM_DIAG_PENDING)) {
            return false;
        }
        vTaskDelay(1);
    }
}
