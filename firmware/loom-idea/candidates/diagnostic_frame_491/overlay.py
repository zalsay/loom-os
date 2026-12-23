"""Pinned source overlay for the diagnostic-only stock-layout candidate."""
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
BASE = PROJECT / ".deps/display-build-489"
SEAL = "052b7f502b61c649aa5eb440a28f7801a6235cdefe9a16b7fa0c52416e92d54a"
PRESENTER = "vendor/loom_frozen_components/espressif__esp_display_present"
ADAPTER = "components/esp_lvgl_present"
LOOM_DISPLAY = "components/loom_display"
GEN = "components/gen_bmgr_codes/CMakeLists.txt"


def replace(source, old, new):
    if source.count(old) != 1:
        raise ValueError("491 source anchor absent or ambiguous: " + old)
    return source.replace(old, new)


def relocate(source, stage):
    return replace(source, str(BASE / "boards/esp_mosaico"),
                   str(stage / "boards/esp_mosaico"))


def source_set(stage):
    """Read the baseline; never write it. Return byte deltas for a new stage."""
    raw = (BASE / "PREPARED.json").read_bytes()
    if sha256(raw).hexdigest() != SEAL:
        raise ValueError("489 source seal changed")
    state = json.loads(raw)

    def fixed(rel):
        path = BASE / rel
        data = path.read_bytes()
        expected = {"bytes": len(data), "sha256": sha256(data).hexdigest()}
        if path.is_symlink() or state["files"].get(rel) != expected:
            raise ValueError("489 source differs from its seal: " + rel)
        return data.decode("utf-8")

    changed = {GEN: relocate(fixed(GEN), stage)}

    rel = PRESENTER + "/src/esp_display_presenter.c"
    changed[rel] = fixed(rel) + '\n#include "loom_diag_present.inc"\n'
    rel = ADAPTER + "/src/display/lvgl_present_display.c"
    src = fixed(rel)
    src = replace(src, "static void lvgl_present_destroy_node(esp_lv_adapter_display_node_t *node);",
                  'static void lvgl_present_destroy_node(esp_lv_adapter_display_node_t *node);\n'
                  '#include "loom_diag_lvgl.inc"')
    src = replace(src, "    append_area(node->coverage, &node->coverage_count, node->area_capacity, area);",
                  "    loom_diag_region(node, area);\n"
                  "    append_area(node->coverage, &node->coverage_count, node->area_capacity, area);")
    src = replace(src, "        result = present_commit_frame(node, node->coverage, node->coverage_count);",
                  "        if (!loom_diag_commit(node, &result))\n"
                  "            result = present_commit_frame(node, node->coverage, node->coverage_count);")
    src = replace(src, "ready:\n    lv_display_flush_ready(node->lv_disp);",
                  "ready:\n    if (result != ESP_OK) loom_diag_cancel(node);\n"
                  "    lv_display_flush_ready(node->lv_disp);")
    src = replace(src, "    esp_err_t ret = on_refresh_start(node, disp);",
                  "    loom_diag_begin(node);\n    esp_err_t ret = on_refresh_start(node, disp);")
    src = replace(src, '        ESP_LOGE(TAG, "prepare present refresh failed: %s", esp_err_to_name(ret));',
                  '        loom_diag_cancel(node);\n'
                  '        ESP_LOGE(TAG, "prepare present refresh failed: %s", esp_err_to_name(ret));')
    changed[rel] = replace(src, "        on_refresh_finish(node);",
                           "        loom_diag_cancel(node);\n        on_refresh_finish(node);")

    rel = LOOM_DISPLAY + "/loom_display.c"
    src = fixed(rel)
    start = src.index("int loom_display_render_diagnostic(")
    end = src.index("int loom_display_probe(", start)
    changed[rel] = src[:start] + '#include "loom_diag_render.inc"\n\n' + src[end:]
    rel = LOOM_DISPLAY + "/include/loom_display.h"
    src = fixed(rel)
    changed[rel] = replace(src, "int loom_display_render_diagnostic(uint32_t budget_ms);",
                           '#include "loom_diag_contract.h"\n'
                           "int loom_display_render_diagnostic(uint32_t budget_ms, loom_diag_status_t *out);")
    rel = LOOM_DISPLAY + "/CMakeLists.txt"
    changed[rel] = replace(fixed(rel), "display_service freertos", "display_service esp_lvgl_present freertos")

    rel = "main/loom_platform.h"
    changed[rel] = replace(fixed(rel), "uint32_t loom_platform_init(void);",
                           '#include "loom_diag_contract.h"\n'
                           "uint32_t loom_platform_init(loom_diag_status_t *boot);")
    rel = "main/loom_platform_display.c"
    src = replace(fixed(rel), "uint32_t loom_platform_init(void)\n{\n"
                  "    if (start_board_display() != LOOM_OK) {",
                  "uint32_t loom_platform_init(loom_diag_status_t *boot)\n{\n"
                  "    int board_result = start_board_display();\n"
                  "    *boot = (loom_diag_status_t){.state = LOOM_DIAG_FAILED, .result = board_result};\n"
                  "    if (board_result != LOOM_OK) {")
    src = replace(src, "        ESP_LOGE(TAG, \"Loom display owner init failed:",
                  "        boot->result = (uint8_t)(result == LOOM_OK ? LOOM_FAILED : result);\n"
                  "        boot->state = boot->result == LOOM_EXPIRED ? LOOM_DIAG_TIMEOUT : LOOM_DIAG_FAILED;\n"
                  "        ESP_LOGE(TAG, \"Loom display owner init failed:")
    changed[rel] = replace(src, "    result = loom_display_render_diagnostic(8000);",
                           "    result = loom_display_render_diagnostic(8000, boot);")

    rel = "main/main.c"
    src = replace(fixed(rel), "static loom_control_t control;",
                  "static loom_control_t control;\n"
                  "enum { LOOM_RPC_DIAGNOSTIC_STATUS = LOOM_RPC_RESULT + 1 };\n"
                  "static loom_diag_status_t diagnostic = {.state = LOOM_DIAG_INITIALIZING,"
                  " .result = LOOM_NOT_READY};")
    src = replace(src, "    (void)ctx;\n    *size = 0;",
                  "    (void)ctx;\n    if (!r || !out || !size) return ESP_ERR_INVALID_ARG;\n    *size = 0;")
    src = replace(src, "    esp_err_t result = loom_rpc_dispatch(&control, r, now_ms(), out, capacity, size);",
                  "    esp_err_t result;\n"
                  "    if (r->method_id == LOOM_RPC_DIAGNOSTIC_STATUS && r->service_id == LOOM_IRIS_SERVICE) {\n"
                  "        if (r->payload_size || capacity < LOOM_DIAG_WIRE_SIZE) {\n"
                  "            result = ESP_ERR_INVALID_SIZE;\n"
                  "        } else {\n"
                  "            loom_diag_encode(&diagnostic, out);\n"
                  "            *size = LOOM_DIAG_WIRE_SIZE;\n"
                  "            result = ESP_OK;\n"
                  "        }\n"
                  "    } else {\n"
                  "        result = loom_rpc_dispatch(&control, r, now_ms(), out, capacity, size);\n"
                  "    }")
    src = replace(src, "    loom_control_init(&control, loom_platform_init());\n"
                  "    loom_control_set_diagnostic_start(&control, loom_platform_start_allowed());\n"
                  "    for (uint16_t method = LOOM_RPC_STATUS; method <= LOOM_RPC_RESULT; ++method)",
                  "    loom_control_init(&control, 0);\n"
                  "    for (uint16_t method = LOOM_RPC_STATUS; method <= LOOM_RPC_DIAGNOSTIC_STATUS; ++method)")
    src = replace(src, "    iris_ota_support_start();\n",
                  "    iris_ota_support_start();\n"
                  "    loom_diag_status_t boot = {.state = LOOM_DIAG_FAILED, .result = LOOM_FAILED};\n"
                  "    const uint32_t caps = loom_platform_init(&boot);\n"
                  "    const bool complete = loom_diag_has_receipt(&boot);\n"
                  "    const bool start_allowed = complete && loom_platform_start_allowed();\n"
                  "    xSemaphoreTake(lock, portMAX_DELAY);\n"
                  "    diagnostic = boot;\n"
                  "    control.capabilities = complete ?\n"
                  "        caps & (LOOM_CAP_DISPLAY | LOOM_CAP_TOUCH) : 0;\n"
                  "    loom_control_set_diagnostic_start(&control, start_allowed);\n"
                  "    xSemaphoreGive(lock);\n")
    changed[rel] = src
    rel = "main/CMakeLists.txt"
    changed[rel] = replace(fixed(rel), 'SRCS "main.c"', 'SRCS "loom_diag_ota_deny.c" "main.c"')
    changed[rel] += (
        '\n# Reject all calls through the linked Iris platform confirmation seam.\n'
        'target_link_libraries(${COMPONENT_LIB} INTERFACE '
        '"-Wl,--wrap=esp_iris_platform_mark_healthy" '
        '"-u __wrap_esp_iris_platform_mark_healthy")\n'
    )
    copies = {
        PRESENTER + "/src/loom_diag_present.inc": "loom_diag_present.inc",
        PRESENTER + "/include/loom_diag_present.h": "loom_diag_present.h",
        PRESENTER + "/src/loom_diag_contract.h": "loom_diag_contract.h",
        ADAPTER + "/src/display/loom_diag_lvgl.inc": "loom_diag_lvgl.inc",
        ADAPTER + "/include/loom_diag_lvgl.h": "loom_diag_lvgl.h",
        ADAPTER + "/include/loom_diag_contract.h": "loom_diag_contract.h",
        LOOM_DISPLAY + "/loom_diag_render.inc": "loom_diag_render.inc",
        "main/loom_diag_ota_deny.c": "loom_diag_ota_deny.c",
    }
    if state["files"].keys() & copies.keys():
        raise ValueError("491 added path collides with 489")
    return state, {**{k: v.encode() for k, v in changed.items()},
                   **{k: (HERE / value).read_bytes() for k, value in copies.items()}}
