"""Append-only NAND startup detail on top of the sealed IDEA 493 sources."""
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / ".deps/display-build-493"
BASE_SEAL = "4891ca5cc437b66f6ff6924e4eaae78a13e92cf3cff2e9f5d4d8fe87baac5d59"
GEN = "components/gen_bmgr_codes/CMakeLists.txt"
BOARD = "boards/esp_mosaico/"
NAND = BOARD + "setup_nand_flash.c"
ADAPTER = "components/esp_lvgl_present"
DIAG = ADAPTER + "/include/loom_diag_failure.h"
PLATFORM = "main/loom_platform_display.c"

# Existing phases 1–29 are unchanged. The board translation unit does not
# depend on the display component; both use the IDs emitted from this tuple.
NAMES = (
    "NAND_ARGUMENT", "NAND_ALLOCATE", "NAND_CONTROL_PINS", "NAND_BOOTSTRAP_SPI",
    "NAND_BOOTSTRAP_ID_QE", "NAND_BOOTSTRAP_RELEASE", "NAND_SPI",
    "NAND_WL_BDL", "NAND_LITTLEFS_MOUNT",
)


def replace(s, old, new):
    if s.count(old) != 1:
        raise ValueError("unexpected 493 anchor: " + old)
    return s.replace(old, new, 1)


def assignments():
    return "".join(f"    LOOM_PHASE_{name} = {i},\n" for i, name in enumerate(NAMES, 30))


def nand_detail(s):
    s = replace(s, 'static const char *TAG = "MOSAICO_NAND";',
                'static const char *TAG = "MOSAICO_NAND";\n\n'
                'enum {\n' + assignments() + '};\n'
                '#include "loom_nand_first_error.inc"')
    for result, condition, message, phase in (
        ("ESP_ERR_INVALID_ARG", "config != NULL && device_handle != NULL",
         '"invalid NAND flash config"', "ARGUMENT"),
        ("ESP_ERR_INVALID_SIZE", "cfg_size == sizeof(dev_custom_nand_flash_config_t)",
         '"invalid NAND flash config size: %d", cfg_size', "ARGUMENT"),
        ("ESP_ERR_NO_MEM", "handle != NULL", '"failed to allocate NAND flash handle"', "ALLOCATE"),
    ):
        line = f"    ESP_RETURN_ON_FALSE({condition}, {result}, TAG, {message});"
        s = replace(s, line, f"    if (!({condition}))\n"
                    f"        remember_nand_failure(LOOM_PHASE_NAND_{phase}, {result});\n" + line)
    for anchor, value in (
        ("    ret = nand_flash_release_control_pin(NAND_FLASH_PIN_HD);",
         "uint8_t phase = LOOM_PHASE_NAND_CONTROL_PINS;"),
        ("        ret = spi_bus_initialize(NAND_FLASH_HOST_ID, &bootstrap_bus_config,",
         "phase = LOOM_PHASE_NAND_BOOTSTRAP_SPI;"),
        ("        ret = nand_flash_enable_quad_bootstrap(handle->spi);",
         "phase = LOOM_PHASE_NAND_BOOTSTRAP_ID_QE;"),
        ("        ret = spi_bus_remove_device(handle->spi);",
         "phase = LOOM_PHASE_NAND_BOOTSTRAP_RELEASE;"),
        ("    ret = spi_bus_initialize(NAND_FLASH_HOST_ID, &bus_config, NAND_FLASH_DMA_CHAN);",
         "phase = LOOM_PHASE_NAND_SPI;"),
        ("    ret = spi_nand_flash_init_with_layers(", "phase = LOOM_PHASE_NAND_WL_BDL;"),
        ("    ret = esp_vfs_littlefs_register(&mount_config);",
         "phase = LOOM_PHASE_NAND_LITTLEFS_MOUNT;"),
    ):
        # The bootstrap removal differs from cleanup/deinit assignments.
        s = replace(s, "\n" + anchor, "\n" + anchor[:len(anchor)-len(anchor.lstrip())]
                    + value + "\n" + anchor)
    return replace(s, "fail:\n    nand_flash_cleanup_partial(handle, true);",
                   "fail:\n    remember_nand_failure(phase, ret);\n"
                   "    nand_flash_cleanup_partial(handle, true);")


def platform_detail(s):
    s = replace(s, 'static const char *TAG = "loom_idea_display";',
                'extern int32_t mosaico_nand_flash_first_init_error(uint8_t *phase);\n\n'
                'static const char *TAG = "loom_idea_display";')
    return replace(s, "        loom_diag_note_esp(failure, LOOM_PHASE_NAND_OWNER, err);",
                   "        uint8_t phase = 0;\n"
                   "        int32_t first = mosaico_nand_flash_first_init_error(&phase);\n"
                   "        loom_diag_note_esp(failure, phase, first);\n"
                   "        loom_diag_note_esp(failure, LOOM_PHASE_NAND_OWNER, err);")


def source_set(stage):
    raw = (BASE / "PREPARED.json").read_bytes()
    if sha256(raw).hexdigest() != BASE_SEAL:
        raise ValueError("493 source seal changed")
    state = json.loads(raw)

    def fixed(name):
        content = (BASE / name).read_bytes()
        if dict(bytes=len(content), sha256=sha256(content).hexdigest()) != state["files"][name]:
            raise ValueError("493 source changed: " + name)
        return content.decode()

    changes = {
        GEN: replace(fixed(GEN), str(BASE / BOARD.rstrip("/")), str(stage / BOARD.rstrip("/"))),
        NAND: nand_detail(fixed(NAND)),
        BOARD + "loom_nand_first_error.inc": (HERE / "loom_nand_first_error.inc").read_text(),
        DIAG: replace(fixed(DIAG), "    LOOM_PHASE_FRAME_COMMIT,\n",
                      "    LOOM_PHASE_FRAME_COMMIT,\n" + assignments()),
        PLATFORM: platform_detail(fixed(PLATFORM)),
    }
    return state, {name: body.encode() for name, body in changes.items()}
