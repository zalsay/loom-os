"""Derive 493 from the exact sealed 492 source tree, not its build outputs."""
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / ".deps/display-build-492"
GEN = "components/gen_bmgr_codes/CMakeLists.txt"
ADAPTER = "components/esp_lvgl_present"
DISPLAY = "components/loom_display"
BASE_SEAL = "4a145e8ee8e812e81b5ab9c10e6d733f65af6aec4519926145371c24158e9f61"


def replace(source, old, new):
    if source.count(old) != 1:
        raise ValueError("unexpected 492 anchor: " + old[:100])
    return source.replace(old, new, 1)


def board_platform(s):
    s = replace(s, "static int start_board_display(void)",
                "static int start_board_display(loom_diag_failure_t *failure)")
    phases = (
        "BSP_BRIDGE", "BOARD_MANAGER", "NAND_OWNER", "SYSTEM_VFS", "CAP_INIT",
        "JSON", "STORAGE", "LUA_REGISTER", "CAP_START", "LUA_PATH",
    )
    offsets = iter(phases)
    board, tail = s.split("uint32_t loom_platform_init(", 1)
    board, count = re.subn(
        r'(    if \(err != ESP_OK\) \{\n)(        ESP_LOGE\(TAG,)',
        lambda m: m[1] + f"        loom_diag_note_esp(failure, LOOM_PHASE_{next(offsets)}, err);\n" + m[2],
        board)
    if count != len(phases):
        raise ValueError("board startup path changed")
    board = replace(board, "        return s_baseline_ready ? LOOM_OK : LOOM_NOT_READY;",
                    "        if (!s_baseline_ready)\n"
                    "            loom_diag_note(failure, LOOM_PHASE_PRESENTER, LOOM_REASON_STATE, 0);\n"
                    "        return s_baseline_ready ? LOOM_OK : LOOM_NOT_READY;")
    board = replace(board, "    if (err != ESP_OK || presenter == NULL || generation == 0) {",
                    "    if (err != ESP_OK || presenter == NULL || generation == 0) {\n"
                    "        loom_diag_note_esp(failure, LOOM_PHASE_PRESENTER, err);\n"
                    "        loom_diag_note(failure, LOOM_PHASE_PRESENTER, LOOM_REASON_MISSING, 0);")
    board = replace(board, "    if (touch == NULL) {",
                    "    if (touch == NULL) {\n"
                    "        loom_diag_note(failure, LOOM_PHASE_BASELINE_TOUCH, LOOM_REASON_MISSING, 0);")
    tail = replace(tail, """    int board_result = start_board_display();
    *boot = (loom_diag_status_t){.state = LOOM_DIAG_FAILED, .result = board_result};""",
                   """    *boot = (loom_diag_status_t){.state = LOOM_DIAG_FAILED};
    int board_result = start_board_display(&boot->failure);
    boot->result = (uint8_t)board_result;""")
    tail = replace(tail, """    if (loom_display_status(&report) != LOOM_OK || result != LOOM_OK) {""",
                   """    const int status_result = loom_display_status(&report);
    if (status_result != LOOM_OK || result != LOOM_OK) {
        boot->failure = report.init_failure;
        loom_diag_note(&boot->failure,
                       result != LOOM_OK ? LOOM_PHASE_OWNER_INIT : LOOM_PHASE_OWNER_STATUS,
                       LOOM_REASON_STATE, 0);""")
    return board + "uint32_t loom_platform_init(" + tail


def display_owner(s):
    s = replace(s, """    report.result = result;
    return leave(result);
}

static int inspect_info""", """    if (init && result != LOOM_OK)
        loom_diag_note(&report.init_failure, LOOM_PHASE_OWNER_INIT,
                       result == LOOM_EXPIRED ? LOOM_REASON_DEADLINE :
                       timed != LOOM_OK ? LOOM_REASON_CLOCK : LOOM_REASON_STATE, 0);
    report.result = result;
    return leave(result);
}

static int inspect_info""")
    s = replace(s, "static int inspect_info(void)", """static int init_check(uint8_t phase, esp_err_t error)
{
    loom_diag_note_esp(&report.init_failure, phase, error);
    int result = checked(error);
    if (result != LOOM_OK)
        loom_diag_note(&report.init_failure, phase,
                       result == LOOM_EXPIRED ? LOOM_REASON_DEADLINE : LOOM_REASON_CLOCK, 0);
    return result;
}

static int inspect_info(bool initializing)""")
    s = replace(s, """    int result = checked(display_service_session_get_info(session, &info));
    if (result != LOOM_OK) return result;
    if (!info.width || !info.height || !info.touch_available) return LOOM_UNSUPPORTED;""",
                """    esp_err_t error = display_service_session_get_info(session, &info);
    int result = initializing ? init_check(LOOM_PHASE_DISPLAY_INFO, error) : checked(error);
    if (result != LOOM_OK) return result;
    if (!info.width || !info.height || !info.touch_available) {
        if (initializing)
            loom_diag_note(&report.init_failure, LOOM_PHASE_DISPLAY_INFO, LOOM_REASON_MISSING, 0);
        return LOOM_UNSUPPORTED;
    }""")
    s = replace(s, """    result = checked(display_service_lvgl_touch_registered(&registered));
    if (result != LOOM_OK) return result;
    return registered ? LOOM_OK : LOOM_UNSUPPORTED;""",
                """    error = display_service_lvgl_touch_registered(&registered);
    result = initializing ? init_check(LOOM_PHASE_TOUCH_REGISTERED, error) : checked(error);
    if (result != LOOM_OK) return result;
    if (initializing && !registered)
        loom_diag_note(&report.init_failure, LOOM_PHASE_TOUCH_REGISTERED, LOOM_REASON_MISSING, 0);
    return registered ? LOOM_OK : LOOM_UNSUPPORTED;""")
    before, rest = s.split("int loom_display_init(", 1)
    init, after = rest.split('#include "loom_diag_render.inc"', 1)
    init = replace(init, """    if (clock_ms(&now) != LOOM_OK) return leave(report.result = LOOM_FAILED);""",
                   """    if (clock_ms(&now) != LOOM_OK) {
        loom_diag_note(&report.init_failure, LOOM_PHASE_OWNER_INIT, LOOM_REASON_CLOCK, 0);
        return leave(report.result = LOOM_FAILED);
    }""")
    init = replace(init, """    result = check_time();
    if (result != LOOM_OK) return finish(result, true);
    if (!started) return finish(LOOM_NOT_READY, true);""",
                   """    result = init_check(LOOM_PHASE_BASELINE_CHECK, ESP_OK);
    if (result != LOOM_OK) return finish(result, true);
    if (!started) {
        loom_diag_note(&report.init_failure, LOOM_PHASE_BASELINE_CHECK, LOOM_REASON_MISSING, 0);
        return finish(LOOM_NOT_READY, true);
    }""")
    init = replace(init, """        result = checked(error);
        return finish(result == LOOM_OK ? LOOM_FAILED : result, true);
    }
    result = checked(error);
    if (result == LOOM_OK) result = inspect_info();
    return finish(result, true);""",
                   """        if (error == ESP_OK)
            loom_diag_note(&report.init_failure, LOOM_PHASE_DISPLAY_OPEN, LOOM_REASON_MISSING, 0);
        result = init_check(LOOM_PHASE_DISPLAY_OPEN, error);
        return finish(result == LOOM_OK ? LOOM_FAILED : result, true);
    }
    result = init_check(LOOM_PHASE_DISPLAY_OPEN, error);
    if (result == LOOM_OK) result = inspect_info(true);
    return finish(result, true);""")
    return before + "int loom_display_init(" + init + '#include "loom_diag_render.inc"' + replace(
        after, "    result = inspect_info();", "    result = inspect_info(false);")


def source_set(stage):
    raw = (BASE / "PREPARED.json").read_bytes()
    if sha256(raw).hexdigest() != BASE_SEAL:
        raise ValueError("492 source seal changed")
    state = json.loads(raw)

    def fixed(rel):
        body = (BASE / rel).read_bytes()
        if state["files"][rel] != {"bytes": len(body), "sha256": sha256(body).hexdigest()}:
            raise ValueError("492 source changed: " + rel)
        return body.decode()

    diag_include = ADAPTER + "/include/"
    contract = diag_include + "loom_diag_contract.h"
    changes = {
        GEN: replace(fixed(GEN), str(BASE / "boards/esp_mosaico"),
                     str(stage / "boards/esp_mosaico")),
        contract: replace(replace(replace(fixed(contract), "#include <stdint.h>",
                                          '#include <stdint.h>\n#include "loom_diag_failure.h"'),
                                  "    uint8_t result;\n",
                                  "    uint8_t result;\n    loom_diag_failure_t failure;\n"),
                          "&& !s->result && s->generation",
                          "&& !s->result && !s->failure.phase && s->generation")
                  + '\n#include "loom_diag_readout.inc"\n',
        "main/loom_platform_display.c": board_platform(fixed("main/loom_platform_display.c")),
        "main/main.c": replace(fixed("main/main.c"), """        if (r->payload_size || capacity < LOOM_DIAG_WIRE_SIZE) {
            result = ESP_ERR_INVALID_SIZE;
        } else {
            loom_diag_encode(&diagnostic, out);
            *size = LOOM_DIAG_WIRE_SIZE;
            result = ESP_OK;
        }""", """        *size = loom_diag_readout(&diagnostic, r->payload, r->payload_size, out, capacity);
        result = *size ? ESP_OK : ESP_ERR_INVALID_SIZE;"""),
        DISPLAY + "/include/loom_display.h": replace(
            replace(fixed(DISPLAY + "/include/loom_display.h"),
                    '\n#include "loom_diag_contract.h"', ""),
            '#include "loom_owner.h"', '#include "loom_owner.h"\n#include "loom_diag_contract.h"'),
        DISPLAY + "/loom_display.c": display_owner(fixed(DISPLAY + "/loom_display.c")),
    }
    header = DISPLAY + "/include/loom_display.h"
    changes[header] = replace(changes[header], "    const char *last_stage;",
                              "    const char *last_stage;\n    loom_diag_failure_t init_failure;")
    lvgl = ADAPTER + "/src/display/lvgl_present_display.c"
    changes[lvgl] = replace(replace(replace(fixed(lvgl),
        "    if (result != ESP_OK) loom_diag_cancel(node);",
        "    if (result != ESP_OK) loom_diag_cancel(node, LOOM_PHASE_FRAME_FLUSH, result);"),
        "        loom_diag_cancel(node);\n        ESP_LOGE",
        "        loom_diag_cancel(node, LOOM_PHASE_FRAME_PREPARE, ret);\n        ESP_LOGE"),
        "        loom_diag_cancel(node);\n        on_refresh_finish",
        "        loom_diag_cancel(node, LOOM_PHASE_FRAME_RASTER, ESP_OK);\n        on_refresh_finish")
    for target in (diag_include + "loom_diag_failure.h", diag_include + "loom_diag_readout.inc",
                   DISPLAY + "/loom_diag_render.inc", ADAPTER + "/src/display/loom_diag_lvgl.inc"):
        if target in state["files"]:
            fixed(target)
        changes[target] = (HERE / Path(target).name).read_text()
    return state, {name: body.encode() for name, body in changes.items()}
