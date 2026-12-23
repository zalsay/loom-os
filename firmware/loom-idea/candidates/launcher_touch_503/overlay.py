"""Apply only the touch IRQ bridge on top of the sealed 502 overlay."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

CAND = Path(__file__).resolve().parent
SEED = CAND.with_name("launcher_manual_502")


def load(path, digest, name):
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"sealed 502 input changed: {path}")
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


seed = load(SEED / "overlay.py", "5e047b63ee413a741c78d864359ba689734703a7335bde721ba16297cb99a39d",
            "loom_overlay_502")
BASE, FONT, LUA_FONT, PREVIOUS = seed.BASE, seed.FONT, seed.LUA_FONT, seed.PREVIOUS


def replace(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"unexpected 502 touch anchor: {old!r}")
    return source.replace(old, new, 1)


def patches():
    stock, changes = seed.patches()
    platform = changes[stock.PLATFORM]
    platform = replace(platform, b'#include "esp_err.h"', b'#include "esp_err.h"\n#include "esp_attr.h"')
    platform = replace(platform, b"static int start_board_display(",
                       b'#include "loom_touch_irq.inc"\n\nstatic int start_board_display(')
    platform = replace(platform, b"    s_baseline_ready = true;", b"""    /* The driver is initialized but callback-free in this standalone app.
     * Attach before the LVGL display session starts consuming IRQ samples. */
    err = loom_touch_attach(touch);
    if (err != ESP_OK) {
        loom_diag_note_esp(failure, LOOM_PHASE_TOUCH_REGISTERED, err);
        ESP_LOGE(TAG, "Loom touch IRQ registration failed: %s", esp_err_to_name(err));
        return LOOM_FAILED;
    }
    ESP_LOGI(TAG, "Loom touch IRQ forwarding registered");
    s_baseline_ready = true;""")
    platform = replace(platform, b"    if (!loom_display_take_manual()) return;",
                       b'    if (!loom_display_take_manual()) return;\n'
                       b'    ESP_LOGI(TAG, "manual Launcher: local click accepted");')
    changes[stock.PLATFORM] = platform
    changes["main/loom_touch_irq.inc"] = (CAND / "loom_touch_irq.inc").read_bytes()
    return stock, changes
