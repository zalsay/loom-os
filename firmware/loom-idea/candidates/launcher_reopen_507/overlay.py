"""Derive 507 from the sealed 506 image sources without editing their tree."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path

CAND = Path(__file__).resolve().parent
PREV = CAND.with_name("launcher_control_506")
ROOT = CAND.parents[3]
RECEIPT = ROOT / ("copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/"
                  "执行记录/2026-12-08-ep04-idea-506-launcher-control-r2/RESULT.json")
MAIN = "main/main.c"
PLATFORM = "main/loom_platform_display.c"
PLATFORM_H = "main/loom_platform.h"
RUNNER = "main/loom_launcher_runner.inc"
CONFIRM = "main/loom_launcher_confirm.inc"
CONTROL = "main/loom_launcher_control.inc"
CONTROL_H = "main/loom_launcher_control.h"
DISPLAY = "components/loom_display/"
HANDOFF = DISPLAY + "loom_launcher_handoff.inc"
HANDOFF_H = DISPLAY + "include/loom_launcher_handoff.h"
ADAPTER = "components/esp_lvgl_present/"
TRIAL = ADAPTER + "src/display/loom_diag_lvgl.inc"
FRAME = ADAPTER + "src/display/loom_launcher_frame.inc"
FRAME_H = ADAPTER + "include/loom_home_lvgl.h"
CHANGED = {MAIN, PLATFORM, PLATFORM_H, RUNNER, CONFIRM, CONTROL, CONTROL_H,
           HANDOFF, HANDOFF_H, TRIAL, FRAME, FRAME_H}


def pinned(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"sealed 506 input changed: {path}")
    return data


def load(name, path, digest):
    pinned(path, digest)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def replace(src, before, after):
    before, after = before.encode(), after.encode()
    if src.count(before) != 1:
        raise ValueError(f"missing or ambiguous 506 source anchor: {before!r}")
    return src.replace(before, after, 1)


def baseline():
    prior = load("sealed_506_overlay", PREV / "overlay.py",
                 "a22ce51d2f24d904e4927d2f86aaffcaa6b0a0131ed476c76c46c0b4135d1071")
    base, stock, files = prior.patches()
    receipt = json.loads(pinned(RECEIPT, "864b52e5e5321327fc57e87691aaf2db976548278b0db55b7df69d2f9b590f7e"))
    if receipt["passed"] is not True or {
        path: sha256(data).hexdigest() for path, data in files.items()
    } != receipt["generated_sha256"]:
        raise ValueError("generated 506 sources differ from the packaged baseline")
    return base, stock, files


def patches():
    base, stock, old = baseline()
    files = dict(old)
    def change(path, before, after):
        files[path] = replace(files[path], before, after)

    change(CONTROL_H, "LOOM506_IDEA_HOME, LOOM506_FAILED,",
           "LOOM506_IDEA_HOME, LOOM506_FAILED, LOOM507_OPENING,")
    change(CONTROL_H, "LOOM506_BACK, LOOM506_EXIT };", "LOOM506_BACK, LOOM506_EXIT, LOOM507_REOPEN };")
    files[CONTROL_H] += b"bool loom507_claim_open(bool local_click);\n"
    change(CONTROL, "    if (action == LOOM506_BACK) return LOOM506_DEMO;",
           "    if (action == LOOM506_BACK) return LOOM506_DEMO;\n"
           "    if (action == LOOM507_REOPEN) return LOOM506_IDEA_HOME;")
    change(CONTROL, "    if (action == LOOM506_BACK) return LOOM506_LAUNCHER;",
           "    if (action == LOOM506_BACK || action == LOOM507_REOPEN) return LOOM506_LAUNCHER;")
    change(CONTROL, "loom506.revision == UINT32_MAX || revision != loom506.revision ||",
           "loom506.revision > UINT32_MAX - 3 || revision != loom506.revision ||")
    control = (CAND / "reopen_control.inc").read_bytes()
    files[CONTROL] += b"\n" + control

    change(MAIN, "        loom_job_t job;", "        if (complete) loom_platform_poll_launcher();\n        loom_job_t job;")
    files[PLATFORM_H] += b"void loom_platform_poll_launcher(void);\n"
    change(PLATFORM, "void loom_platform_boot_launcher(void)\n{\n    if (!loom_system_vfs_mounted()) return;",
           "static uint64_t s_launcher_job;\n\nstatic void platform_run_launcher(void)\n{\n"
           "    if (!loom_system_vfs_mounted() || s_launcher_job == UINT64_MAX) {\n"
           "        loom506_finish(false);\n        return;\n    }")
    change(PLATFORM, "loom_launcher_run_once(1, 6000, &run);",
           "loom_launcher_run_once(++s_launcher_job, 6000, &run);\n"
           "    if (result != LOOM_OK) loom506_finish(false);")
    files[PLATFORM] += b"""
void loom_platform_boot_launcher(void)
{
    if (!s_launcher_job) platform_run_launcher();
}

void loom_platform_poll_launcher(void)
{
    if (loom507_claim_open(loom_display_take_home_open())) platform_run_launcher();
}
"""
    change(RUNNER, "    const loom_launcher_key_t key = {job, vm};",
           "    memset(&s_resident_launcher, 0, sizeof(s_resident_launcher));\n"
           "    const loom_launcher_key_t key = {job, vm};")
    change(RUNNER, "!launcher_first_frame(vm)", "!launcher_first_frame(vm, job == 1)")
    change(RUNNER, "    loom506_finish(result == LOOM_OK && out->vm_closed && out->lua_status == LUA_OK &&\n"
                   "                   out->outcome == LOOM_LAUNCHER_USER_EXIT);",
           "    const bool clean = result == LOOM_OK && out->vm_closed && out->lua_status == LUA_OK &&\n"
           "                       out->outcome == LOOM_LAUNCHER_USER_EXIT;\n"
           "    if (clean) atomic_flag_clear(&s_resident_attempt);\n"
           "    loom506_finish(clean);")
    change(CONFIRM, "static bool launcher_first_frame(lua_State *vm)",
           "static bool launcher_first_frame(lua_State *vm, bool installing_boot)")
    change(CONFIRM, "const bool pending = launcher_pending_verify();",
           "const bool pending = installing_boot && launcher_pending_verify();")

    change(TRIAL, "static bool loom_boot_sealed;", "static bool loom_boot_sealed;\n"
           "static uint64_t loom_last_frame_ticket;")
    change(TRIAL, "    loom_diag_trial.deadline_us = deadline_us;",
           "    loom_diag_trial.deadline_us = deadline_us;\n"
           "    loom_diag_trial.minimum_ticket = loom_last_frame_ticket;")
    change(TRIAL, "    } else {\n        loom_home_trial.minimum_ticket = boot.ticket;\n    }",
           "    }")
    change(TRIAL, "        loom_diag_trial.status.ticket = ticket;",
           "        loom_diag_trial.status.ticket = ticket;\n        loom_last_frame_ticket = ticket;")
    change(FRAME, "    loom_launcher_trial.minimum_ticket = loom_boot_trial.status.ticket;\n", "")
    change(FRAME, "    loom_launcher_trial.screen = NULL;", "    loom_launcher_trial = (loom_trial_t){0};")
    files[FRAME] += b"""
esp_err_t loom_diag_home_depart_locked(lv_display_t *display, lv_obj_t *home,
                                      loom_diag_status_t *out)
{
    if (!display || !home || !out || loom_trial_active != &loom_home_trial ||
            loom_home_trial.screen != home || !loom_diag_has_receipt(&loom_home_trial.status) ||
            !loom_diag_current(lvgl_present_find_node(display)))
        return ESP_ERR_INVALID_STATE;
    *out = loom_home_trial.status;
    return ESP_OK;
}

void loom_diag_home_retire_locked(void)
{
    loom_home_trial = (loom_trial_t){0};
    loom_trial_active = &loom_boot_trial;
}
"""
    files[FRAME_H] += b"""
esp_err_t loom_diag_home_depart_locked(lv_display_t *, lv_obj_t *, loom_diag_status_t *);
void loom_diag_home_retire_locked(void);
"""

    files[HANDOFF_H] += b"\n/* app_main only; callback is a latch, not a display operation. */\n"
    files[HANDOFF_H] += b"bool loom_display_take_home_open(void);\n"
    change(HANDOFF_H, "and this candidate admits only one Launcher per boot.",
           "and only a proven Home can hand the display back to a fresh VM.")
    change(HANDOFF, "} launcher;", "} launcher;\nstatic uint64_t last_launcher_job;")
    change(HANDOFF, "    if (launcher.key.job) return leave(LOOM_DUPLICATE);",
           "    if (launcher.key.job || key.job <= last_launcher_job) return leave(LOOM_DUPLICATE);")
    change(HANDOFF, "    if (key.job != launcher.key.job || key.vm != launcher.key.vm)",
           "    if (key.job <= last_launcher_job) return leave(out->result = LOOM_DUPLICATE);\n"
           "    if (key.job != launcher.key.job || key.vm != launcher.key.vm)")
    change(HANDOFF, "    error = loom_diag_boot_receipt_locked(display, diagnostic_screen, &boot);",
           """    if (last_launcher_job) {
        error = loom_diag_home_depart_locked(display, launcher_home_screen, &boot);
        if (error == ESP_OK) {
            error = display_service_session_load_screen_locked(session, diagnostic_screen);
            if (error == ESP_OK && lv_display_get_screen_active(display) == diagnostic_screen) {
                atomic_store(&launcher_home_open, false);
                loom_diag_home_retire_locked();
            } else {
                if (error == ESP_OK) error = ESP_ERR_INVALID_STATE;
                report.quarantined = true;
            }
        }
    } else {
        error = loom_diag_boot_receipt_locked(display, diagnostic_screen, &boot);
    }""")
    change(HANDOFF, """    lv_display_t *previous = lv_display_get_default();
    lv_display_set_default(display);
    lv_obj_t *screen = lv_obj_create(NULL);
    lv_display_set_default(previous);
    lv_obj_t *label = screen ? lv_label_create(screen) : NULL;
    if (!label) {
        if (screen) lv_obj_delete(screen);
        loom_diag_note(&out->failure, LOOM_PHASE_SCREEN_CREATE, LOOM_REASON_ALLOCATION, 0);
        return LOOM_FAILED;
    }
    lv_obj_set_style_bg_color(screen, lv_color_hex(0x14202c), 0);
    loom_large_text(label, "LOOM IDEA\\nHome");
    lv_obj_center(label);
""", """    lv_obj_t *screen = launcher_home_make_locked(display);
    if (!screen) {
        loom_diag_note(&out->failure, LOOM_PHASE_SCREEN_CREATE, LOOM_REASON_ALLOCATION, 0);
        return LOOM_FAILED;
    }
    atomic_store(&launcher_home_open, false);
""")
    change(HANDOFF, "        lv_obj_delete(screen);", """        if (lv_display_get_screen_active(display) != screen) {
            launcher_home_screen = NULL;
            lv_obj_delete(screen);
        }""")
    change(HANDOFF, "static struct {", (CAND / "home_widget.inc").read_text() + "\nstatic struct {")
    change(HANDOFF, "        out->home.result = (uint8_t)result;\n    }",
           "        out->home.result = (uint8_t)result;\n"
           "    } else {\n"
           "        last_launcher_job = key.job;\n"
           "        memset(&launcher, 0, sizeof(launcher));\n"
           "    }")
    if {name for name in files if files[name] != old[name]} != CHANGED or old.keys() != files.keys():
        raise ValueError("unexpected 507 overlay scope")
    return base, stock, files
