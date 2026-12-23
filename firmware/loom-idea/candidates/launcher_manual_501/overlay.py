"""Build an isolated 501 overlay; no changes to the sealed 496/500 inputs."""
from hashlib import sha256
import importlib.util
from pathlib import Path

CAND = Path(__file__).resolve().parent
BASE = CAND.parents[1] / ".deps/display-build-496-stable-display"
FONT = "vendor/loom_frozen_components/lvgl__lvgl/src/font/lv_font_montserrat_36.c"
PINS = {
    "main/main.c": "8be9aae1a70831f6b0132234320f42a978760867bb0fd032cf8e33c061dfdeb0",
    "main/loom_platform.h": "2e04947d33f4ca740836319890a84940a318a10782129f8a687a5ad6ce950d49",
    "components/loom_display/include/loom_display.h": "1a5b15dd6c26b0004aab5b4d0dfca8466801f9a9cbd9d8b63130fc73fa98b24c",
    FONT: "2388d7a652aa52a479c6410bd0ebdf31e2e6d0f8be58f61ecf5b41e1981fc159",
    "build/build.ninja": "5631d9acae1995ac402b7df03528e22355ee82a9b6278926e172cb89c52cdad9",
    "components/loom_display/loom_diag_render.inc": "089e35d88ccb5febe9b3f0439a2b26f2483c8d5c4a382471db4407c29166a541",
}


def pin(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"input changed: {path}")
    return data


def patches():
    prior = CAND.with_name("launcher_runner_500") / "overlay.py"
    pin(prior, "9592d55364cd44709ddf4c80c0393e01659a56f368a07396f955681ce05af70c")
    spec = importlib.util.spec_from_file_location("launcher_seed_501", prior)
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)
    stock, changes, _, _ = seed.inputs()
    replace = seed.replace_one
    display_root = "components/loom_display/"
    render = display_root + "loom_diag_render.inc"
    owner = display_root + "loom_display.c"
    home = display_root + "loom_launcher_handoff.inc"
    dh = display_root + "include/loom_display.h"
    ph = "main/loom_platform.h"
    main = "main/main.c"
    original = {name: pin(BASE / name, digest) for name, digest in PINS.items()}

    changes[owner] = replace(changes[owner], b'#include "loom_diag_render.inc"',
        b'#include "loom_manual_screen.inc"\n#include "loom_diag_render.inc"')
    changes[render] = replace(original[render],
        b'''            lv_obj_t *label = screen ? lv_label_create(screen) : NULL;
            if (label) {
                lv_label_set_text(label, "LOOM IDEA\\nDISPLAY DIAGNOSTIC");
                lv_obj_center(label);''', b'            if (loom_make_diagnostic(screen)) {')
    changes[home] = replace(changes[home],
        b'''    lv_obj_set_style_text_color(label, lv_color_hex(0xffffff), 0);
    lv_label_set_text(label, "LOOM IDEA\\nHome");
    lv_obj_align(label, LV_ALIGN_TOP_LEFT, 40, 92);
    lv_obj_set_style_transform_scale_x(label, 512, 0);
    lv_obj_set_style_transform_scale_y(label, 512, 0);''',
        b'''    loom_large_text(label, "LOOM IDEA\\nHome");
    lv_obj_center(label);''')
    for name in ("loom_manual_screen.inc", "loom_manual_gate.h"):
        changes[display_root + name] = (CAND / name).read_bytes()
    changes[dh] = original[dh] + b'\nvoid loom_display_arm_manual(void);\nbool loom_display_take_manual(void);\n'
    changes[ph] = original[ph] + b'\nvoid loom_platform_poll_manual_launcher(void);\n'
    changes[stock.PLATFORM] = replace(changes[stock.PLATFORM],
        b'    ESP_LOGI(TAG, "Loom LVGL display session ready:',
        b'    if (loom_diag_has_receipt(boot) && loom_system_vfs_mounted()) loom_display_arm_manual();\n'
        b'    ESP_LOGI(TAG, "Loom LVGL display session ready:')
    changes[stock.PLATFORM] += b'''
/* The app_main display owner consumes a local click after the LVGL callback
 * returns. This does not complete a remote job or change readiness. */
void loom_platform_poll_manual_launcher(void)
{
    if (!loom_display_take_manual()) return;
    loom_launcher_run_t run;
    const int result = loom_launcher_run_once(1, 80000, 6000, &run);
    ESP_LOGI(TAG, "manual Launcher result=%d outcome=%d lua=%d cleanup=%d home=%d retained=%d",
             result, run.outcome, run.lua_status, run.handoff.cleanup_error,
             loom_diag_has_receipt(&run.handoff.home), run.vm_retained);
}
'''
    changes[main] = replace(original[main],
        b'        vTaskDelay(pdMS_TO_TICKS(10));',
        b'        loom_platform_poll_manual_launcher();\n        vTaskDelay(pdMS_TO_TICKS(10));')
    return stock, changes
