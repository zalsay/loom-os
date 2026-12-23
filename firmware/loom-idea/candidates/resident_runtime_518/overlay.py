"""Add a single package inbox to the resident Runtime's USB-only Iris session."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

CAND = Path(__file__).resolve().parent
PARENT = CAND.with_name("resident_runtime_517")
spec = spec_from_file_location("resident_517", PARENT / "overlay.py")
parent = module_from_spec(spec)
spec.loader.exec_module(parent)
PROJECT, ROOT, load = parent.PROJECT, parent.ROOT, parent.load
MAIN = "main/main.c"


def patches():
    base, stock, files = parent.patches()
    source = files[MAIN].decode()
    changes = {
        '#include "esp_log.h"\n': (CAND / "loom_packages.inc").read_text(),
        '    iris_ota_support_start();\n': None,
        '    const bool complete = loom_diag_has_receipt(&boot);\n':
            '    if (loom_package_publish(complete && inbox == ESP_OK) != ESP_OK)\n'
            '        ESP_LOGE("loom_idea", "Package inbox unavailable (register=%d)", (int)inbox);\n',
    }
    for marker, after in changes.items():
        if source.count(marker) != 1:
            raise ValueError("missing or ambiguous 517 entry: " + marker)
        if after is None:
            replacement = '    const esp_err_t inbox = loom_package_register();\n' + marker
        else:
            replacement = marker + after
        source = source.replace(marker, replacement, 1)
    files[MAIN] = source.encode()
    return base, stock, files
