"""504: resident fixed Launcher plus owner-gated installation confirmation."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

CAND = Path(__file__).resolve().parent
BASE = CAND.parents[1] / ".deps/display-build-496-stable-display"
PREVIOUS = CAND.with_name("launcher_touch_503")
TRIAL = "components/esp_lvgl_present/src/display/loom_diag_lvgl.inc"
ADAPTER_H = "components/esp_lvgl_present/include/loom_home_lvgl.h"
OWNER = "components/loom_display/"


def pin(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"sealed 503 input changed: {path}")
    return data


def replace(data, old, new):
    if data.count(old) != 1:
        raise ValueError(f"missing or ambiguous 503 seam: {old!r}")
    return data.replace(old, new, 1)


def patches():
    base = PREVIOUS / "overlay.py"
    pin(base, "849afab9da3d00c6f9272db6eac6371d923c77cd902f2cf2a74a989e2532ed56")
    pin(PREVIOUS / "loom_touch_irq.inc",
        "5c472aeeb9b9e7625c6ce699e3c9d38ccce57f48ed5201319e9ff165926b1279")
    spec = spec_from_file_location("loom_seed_503", base)
    seed = module_from_spec(spec)
    spec.loader.exec_module(seed)
    stock, changes = seed.patches()

    changes[TRIAL] = replace(changes[TRIAL], b"loom_boot_trial, loom_home_trial;",
                            b"loom_boot_trial, loom_home_trial, loom_launcher_trial;")
    changes[TRIAL] += b'\n#include "loom_launcher_frame.inc"\n'
    changes[str(Path(TRIAL).with_name("loom_launcher_frame.inc"))] = (
        CAND / "loom_launcher_frame.inc").read_bytes()
    changes[ADAPTER_H] += b"""
esp_err_t loom_diag_launcher_arm_locked(lv_display_t *, lv_obj_t *, int64_t);
void loom_diag_launcher_retire_locked(lv_display_t *);
esp_err_t loom_diag_launcher_poll(lv_display_t *, loom_diag_status_t *);
"""
    handoff = OWNER + "loom_launcher_handoff.inc"
    changes[handoff] = replace(changes[handoff], b"                    out->cleanup_called = true;",
        b"                    loom_diag_launcher_retire_locked(display);\n"
        b"                    out->cleanup_called = true;")

    # Preserve the built-in large font and native parking/exit receipts.
    # There is no local click, timer, or RPC START involved in boot.
    screen = OWNER + "loom_manual_screen.inc"
    large_font = changes[screen].split(b"static void loom_large_text(", 1)[1].split(
        b"\nstatic void loom_open_clicked", 1)[0]
    changes[screen] = b"""LV_FONT_DECLARE(lv_font_montserrat_36)
static void loom_large_text(""" + large_font + b"""
static bool loom_make_diagnostic(lv_obj_t *screen)
{
    if (!screen) return false;
    lv_obj_set_style_bg_color(screen, lv_color_hex(0x14202c), 0);
    lv_obj_t *label = lv_label_create(screen);
    if (!label) return false;
    loom_large_text(label, "LOOM IDEA\\nStarting Loom...");
    lv_obj_center(label);
    return true;
}
"""
    del changes[OWNER + "loom_manual_gate.h"]
    dh = OWNER + "include/loom_display.h"
    changes[dh] = replace(changes[dh], b"\nvoid loom_display_arm_manual(void);\nbool loom_display_take_manual(void);\n", b"\n")
    ph = "main/loom_platform.h"
    changes[ph] = replace(changes[ph], b"loom_platform_poll_manual_launcher(void)",
                          b"loom_platform_boot_launcher(void)")
    main = "main/main.c"
    changes[main] = replace(changes[main],
        b"    const bool start_allowed = complete && loom_platform_start_allowed();\n", b"")
    changes[main] = replace(changes[main], b"    loom_control_set_diagnostic_start(&control, start_allowed);",
                            b"    loom_control_set_diagnostic_start(&control, false);")
    before, found, tail = changes[main].partition(b"#if CONFIG_LOOM_IDEA_AUTOSTART\n")
    if not found:
        raise ValueError("missing 503 diagnostic autostart block")
    _, found, tail = tail.partition(b"#endif\n")
    if not found:
        raise ValueError("unterminated 503 diagnostic autostart block")
    changes[main] = replace(before + tail, b"    for (;;) {",
                            b"    if (complete) loom_platform_boot_launcher();\n    for (;;) {")
    changes[main] = replace(changes[main], b"        loom_platform_poll_manual_launcher();\n", b"")

    platform = replace(changes[stock.PLATFORM],
        b"    if (loom_diag_has_receipt(boot) && loom_system_vfs_mounted()) loom_display_arm_manual();\n", b"")
    platform, found, _ = platform.partition(b"/* The app_main display owner consumes a local click")
    if not found:
        raise ValueError("missing 503 manual owner")
    changes[stock.PLATFORM] = platform + b"""
void loom_platform_boot_launcher(void)
{
    if (!loom_system_vfs_mounted()) return;
    loom_launcher_run_t run;
    const int result = loom_launcher_run_once(1, 6000, &run);
    ESP_LOGI(TAG, "resident Launcher result=%d outcome=%d lua=%d cleanup=%d home=%d retained=%d",
             result, run.outcome, run.lua_status, run.handoff.cleanup_error,
             loom_diag_has_receipt(&run.handoff.home), run.vm_retained);
}
"""
    borrow_h = stock.LUA_MOD + "loom_borrow_lvgl.h"
    changes[borrow_h] += b"""
esp_err_t loom_borrow_lvgl_arm_first(lua_State *, display_service_session_handle_t,
                                    int64_t, lv_display_t **);
"""
    borrow_c = stock.LUA_MOD + "loom_borrow_lvgl.inc"
    changes[borrow_c] += b"""
#include "loom_home_lvgl.h"

esp_err_t loom_borrow_lvgl_arm_first(lua_State *vm, display_service_session_handle_t session,
                                    int64_t deadline, lv_display_t **out)
{
    if (!out) return ESP_ERR_INVALID_ARG;
    *out = NULL;
    if (!borrowed_here(vm) || !s_loom_borrow.mounted || !session ||
            session != s_loom_borrow.session)
        return ESP_ERR_INVALID_STATE;
    esp_err_t result = lua_lvgl_lock();
    if (result != ESP_OK) return result;
    lv_display_t *display = display_service_session_display(session);
    lv_obj_t *root = s_lvgl.root_screen;
    if (s_lvgl.runtime_initialized && s_lvgl.runtime_owner == vm &&
            s_lvgl.display_session == session && root && display == s_lvgl.display && display &&
            lv_display_get_screen_active(display) == root) {
        lv_obj_update_layout(root);
        result = loom_diag_launcher_arm_locked(display, root, deadline);
        if (result == ESP_OK) *out = display;
    } else {
        result = ESP_ERR_INVALID_STATE;
    }
    lua_lvgl_unlock();
    return result;
}
"""
    changes["main/loom_launcher_entry_499.inc"] = embed()
    runner_h = "main/loom_launcher_runner.h"
    runner = "main/loom_launcher_runner.inc"
    changes[runner_h] = replace(changes[runner_h],
        b"/* Manual, same display-owner task. No RPC, boot, HEALTHY, or OTA wiring.\n"
        b" * UI and restoration have separate budgets. Clock checks are cooperative,\n"
        b" * not cancellation of a C/LVGL call already in progress. */",
        b"/* Resident loop on app_main. Only first-frame proof and restoration are timed. */")
    sig = b"uint64_t job, uint32_t ui_ms, uint32_t home_ms"
    changes[runner_h] = replace(changes[runner_h], sig, b"uint64_t job, uint32_t home_ms")
    changes[runner] = resident(changes[runner], sig)
    for name in ("loom_launcher_accept.h", "loom_launcher_confirm.inc", "loom_diag_ota_deny.c"):
        changes["main/" + name] = (CAND / name).read_bytes()
    cmake = "main/CMakeLists.txt"
    changes[cmake] = configure((BASE / cmake).read_bytes())
    return stock, changes


def embed():
    entry = (CAND / "entry.lua").read_bytes()
    lines = [", ".join(f"0x{b:02x}" for b in entry[i:i + 16]) for i in range(0, len(entry), 16)]
    return ("static const unsigned char loom_launcher_entry_504[] = {\n    " +
            ",\n    ".join(lines) + "\n};\n").encode()


def configure(cmake):
    cmake = replace(cmake, b"    cap_lua esp_board_manager", b"    app_update cap_lua esp_board_manager")
    cmake = replace(cmake, b"# Full Launcher execution, Runtime verification and HEALTHY stay disabled.",
                    b"# 504 starts the fixed Launcher; full Runtime remains unverified.")
    cmake = replace(cmake, b"# Reject all calls through the linked Iris platform confirmation seam.",
                    b"# Only the resident owner may enter the stock Iris confirmation chain.")
    return replace(cmake, b'"-u __wrap_esp_iris_platform_mark_healthy")',
                   b'"-u __wrap_esp_iris_platform_mark_healthy" '
                   b'"-Wl,--wrap=esp_ota_mark_app_valid_cancel_rollback")')


def resident(src, sig):
    src = replace(src, b'#include "loom_launcher_entry_499.inc"', b"""#include "loom_launcher_entry_499.inc"
#include "loom_launcher_accept.h"
#include "loom_home_lvgl.h" """.rstrip())
    src = replace(src, b"    int64_t last_us, deadline_us;\n", b"")
    active = src[src.index(b"static bool launcher_active("):src.index(b"static int lua_touch_available(")]
    src = replace(src, active, (b'#include "loom_launcher_confirm.inc"\n\n'))
    src = replace(src, b"loom_launcher_entry_499,", b"loom_launcher_entry_504,")
    src = replace(src, b"sizeof(loom_launcher_entry_499)", b"sizeof(loom_launcher_entry_504)")
    begin = src.index(b'    lua_getfield(vm, -1, "run");')
    end = src.index(b"static esp_err_t launcher_native_release(", begin)
    src = src[:begin] + b"""    lua_getfield(vm, -1, "begin");
    lua_call(vm, 0, 1);
    if (!lua_isfunction(vm, -1))
        return luaL_error(vm, "Launcher did not provide a resident loop");
    return 1;
}

""" + src[end:]
    src = replace(src, sig, b"uint64_t job, uint32_t home_ms")
    start = src.index(b"    if (!job || !ui_ms")
    end = src.index(b"    if (atomic_flag_test_and_set", start)
    src = src[:start] + b"    if (!job || !home_ms || home_ms > 8000) return LOOM_INVALID;\n" + src[end:]
    src = replace(src, b"    s_manual_launcher.last_us = now;\n    s_manual_launcher.deadline_us = now + span;\n", b"")
    src = replace(src, b"        out->lua_status = lua_pcall(vm, 0, 0, 0);", b"""        out->lua_status = lua_pcall(vm, 0, 1, 0);
        if (out->lua_status == LUA_OK && !launcher_first_frame(vm)) {
            ESP_LOGE(TAG, "Launcher first frame not admitted; no installation confirmation");
            out->lua_status = LUA_ERRRUN;
        }
        if (out->lua_status == LUA_OK) {
            out->lua_status = lua_pcall(vm, 0, 1, 0);
            const char *reason = lua_type(vm, -1) == LUA_TSTRING ? lua_tostring(vm, -1) : NULL;
            if (out->lua_status == LUA_OK && reason && !strcmp(reason, "user_exit"))
                s_manual_launcher.outcome = LOOM_LAUNCHER_USER_EXIT;
        }""")
    src = replace(src, b"    if (out->outcome == LOOM_LAUNCHER_STOPPED) return out->result = LOOM_EXPIRED;\n", b"")
    return src.replace(b"s_manual_launcher", b"s_resident_launcher").replace(
        b"s_manual_attempt", b"s_resident_attempt")
