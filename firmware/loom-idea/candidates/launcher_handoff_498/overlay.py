"""Bound native handoff overlay. No build or device activity in this module."""
from hashlib import sha256
from pathlib import Path

CAND = Path(__file__).resolve().parent
BASE = CAND.parents[1] / ".deps/display-build-496-stable-display"
OWNER = "components/loom_display/"
ADAPTER = "components/esp_lvgl_present/"
LVGL = ADAPTER + "src/display/"
OWNER_C = OWNER + "loom_display.c"
LVGL_C = LVGL + "lvgl_present_display.c"
TRIAL = LVGL + "loom_diag_lvgl.inc"
PRESENTER = "vendor/loom_frozen_components/espressif__esp_display_present/src/loom_diag_present.inc"
SOURCES = {
    OWNER_C: "936b9bcc6d64b595a1e800a7e20cea77a979ae70f12c36778bf9fd7dfadb95c7",
    OWNER + "loom_diag_render.inc": "089e35d88ccb5febe9b3f0439a2b26f2483c8d5c4a382471db4407c29166a541",
    LVGL_C: "bdba7cf6f06e84f107c507f50c1fe7d407152c0f2760479c8f9ff5d0ca01422a",
    TRIAL: "c9b8a87f201ea493fe9e14694d5713840fe1c87e1f6b4297223fde474aaf7d4d",
    ADAPTER + "include/loom_diag_lvgl.h": "7f6b8fc9dabbab0a5155725d7b9b6cd7afa023c4500a6c271e726b8a76df58c4",
    PRESENTER: "4e1b2adafdffaed9b2726716255a166c594719c0376dc5d6f1b27ec1cf3d23b5",
}


def replace(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f"missing/ambiguous source anchor: {before!r}")
    return text.replace(before, after, 1)


def sources(base=BASE):
    result = {}
    for name, digest in SOURCES.items():
        content = (base / name).read_bytes()
        if sha256(content).hexdigest() != digest:
            raise ValueError(f"496 input drift: {name}")
        result[name] = content.decode()
    return result


HOME_ARM = """esp_err_t loom_diag_arm_locked(lv_display_t *display, lv_obj_t *screen,
                              int64_t deadline_us)
{
    if (loom_trial_active != &loom_boot_trial) return ESP_ERR_INVALID_STATE;
    return loom_trial_arm_locked(display, screen, deadline_us);
}

esp_err_t loom_diag_boot_receipt_locked(lv_display_t *display, lv_obj_t *screen,
                                      loom_diag_status_t *out)
{
    if (!display || !screen || !out || !loom_boot_sealed ||
            loom_trial_active != &loom_boot_trial || loom_boot_trial.display != display ||
            loom_boot_trial.screen != screen || !loom_diag_has_receipt(&loom_boot_trial.status) ||
            !loom_diag_current(lvgl_present_find_node(display)))
        return ESP_ERR_INVALID_STATE;
    *out = loom_boot_trial.status;
    return ESP_OK;
}

esp_err_t loom_diag_home_arm_locked(lv_display_t *display, lv_obj_t *screen,
                                   int64_t deadline_us)
{
    loom_diag_status_t boot;
    if (!screen || screen == loom_boot_trial.screen ||
            loom_diag_boot_receipt_locked(display, loom_boot_trial.screen, &boot) != ESP_OK ||
            lv_obj_get_display(screen) != display)
        return ESP_ERR_INVALID_STATE;
    loom_trial_active = &loom_home_trial;
    esp_err_t result = loom_trial_arm_locked(display, screen, deadline_us);
    if (result != ESP_OK) {
        loom_trial_active = &loom_boot_trial;
    } else {
        loom_home_trial.minimum_ticket = boot.ticket;
    }
    return result;
}

"""

POLL = """static esp_err_t loom_trial_poll(loom_trial_t *trial, lv_display_t *display,
                                 loom_diag_status_t *out)
{
    if (!display || !out) return ESP_ERR_INVALID_ARG;
    esp_err_t result = esp_lv_adapter_lock(0);
    if (result != ESP_OK) return result;
    if (display != trial->display || !trial->status.state) {
        result = ESP_ERR_INVALID_STATE;
    } else if (trial == &loom_boot_trial && loom_boot_sealed) {
        *out = trial->status;  /* Historical boot receipt, never a Home receipt. */
    } else if (trial != loom_trial_active) {
        result = ESP_ERR_INVALID_STATE;
    } else {
        esp_lv_adapter_display_node_t *node = lvgl_present_find_node(display);
        if ((trial->status.state == LOOM_DIAG_PENDING && !loom_diag_lease(node)) ||
                (trial->status.state == LOOM_DIAG_COMPLETE && !loom_diag_current(node)))
            loom_diag_frame_failed(LOOM_DIAG_FAILED, LOOM_PHASE_FRAME_OWNER, LOOM_REASON_STATE, 0);
        *out = trial->status;
        if (trial == &loom_boot_trial && loom_diag_has_receipt(out)) loom_boot_sealed = true;
    }
    esp_lv_adapter_unlock();
    return result;
}

esp_err_t loom_diag_poll(lv_display_t *display, loom_diag_status_t *out)
{
    return loom_trial_poll(&loom_boot_trial, display, out);
}

esp_err_t loom_diag_home_poll(lv_display_t *display, loom_diag_status_t *out)
{
    return loom_trial_poll(&loom_home_trial, display, out);
}
"""


def patches(base=BASE):
    src = sources(base)
    body = replace(src[TRIAL],
        '/* One boot-time trial, serialized by the existing LVGL mutex, not the IRQ. */\n'
        '#include "loom_diag_lvgl.h"', '/* Serialized by the LVGL mutex, not the IRQ. */\n'
        '#include "loom_home_lvgl.h"')
    body = replace(body, "static struct {", "typedef struct {")
    body = replace(body, "} loom_diag_trial;", """    uint64_t minimum_ticket;
} loom_trial_t;

static loom_trial_t loom_boot_trial, loom_home_trial;
static loom_trial_t *loom_trial_active = &loom_boot_trial;
static bool loom_boot_sealed;
#define loom_diag_trial (*loom_trial_active)""")
    # The readiness check must not append a later error to archived boot data.
    body = replace(body, "        loom_diag_note_esp(&loom_diag_trial.status.failure, LOOM_PHASE_FRAME_OWNER, error);",
        "        if (!(loom_trial_active == &loom_boot_trial && loom_boot_sealed))\n"
        "            loom_diag_note_esp(&loom_diag_trial.status.failure, LOOM_PHASE_FRAME_OWNER, error);")
    body = replace(body, "    loom_diag_note(&loom_diag_trial.status.failure, LOOM_PHASE_FRAME_OWNER, LOOM_REASON_STATE, 0);\n"
        "    return false;", "    if (!(loom_trial_active == &loom_boot_trial && loom_boot_sealed))\n"
        "        loom_diag_note(&loom_diag_trial.status.failure, LOOM_PHASE_FRAME_OWNER, LOOM_REASON_STATE, 0);\n"
        "    return false;")
    body = replace(body, "esp_err_t loom_diag_arm_locked(", "static esp_err_t loom_trial_arm_locked(")
    body = replace(body, "void loom_diag_abandon_locked(", HOME_ARM + "static void loom_trial_abandon_locked(")
    body = replace(body, "static void loom_diag_begin(", """void loom_diag_abandon_locked(lv_display_t *display, lv_obj_t *screen)
{
    if (loom_trial_active == &loom_boot_trial) loom_trial_abandon_locked(display, screen);
}

void loom_diag_home_abandon_locked(lv_display_t *display, lv_obj_t *screen)
{
    if (loom_trial_active == &loom_home_trial) loom_trial_abandon_locked(display, screen);
}

static void loom_diag_begin(""")
    body = replace(body, "else if (*result != ESP_OK || !ticket || end < now || !loom_diag_current(node)) {",
        "else if (*result != ESP_OK || ticket <= loom_diag_trial.minimum_ticket ||\n"
        "               end < now || !loom_diag_current(node)) {")
    start, separator, _ = body.partition("esp_err_t loom_diag_poll(")
    if not separator:
        raise ValueError("missing 496 poll")
    owner = replace(src[OWNER_C], '#include "loom_diag_render.inc"',
        '#include "loom_diag_render.inc"\n#include "loom_launcher_handoff.inc"')
    owner = replace(owner, "    if (report.close_attempted) return leave(LOOM_DUPLICATE);",
        "    if (launcher.key.job) return leave(LOOM_BUSY); /* Resident while borrowed. */\n"
        "    if (report.close_attempted) return leave(LOOM_DUPLICATE);")
    return {
        OWNER_C: owner.encode(), TRIAL: (start + POLL).encode(),
        LVGL_C: src[LVGL_C].encode(),  # Recompile the real LVGL event/flush call sites.
        ADAPTER + "include/loom_home_lvgl.h": (CAND / "loom_home_lvgl.h").read_bytes(),
        **{OWNER + name: (CAND / name).read_bytes()
           for name in ("loom_launcher_handoff.h", "loom_launcher_handoff.inc")},
    }
