"""Prepare an isolated, build-only Mosaico legacy source tree.

No flash/serial/HTTP commands. The fixed native-control source, SDK, and old
artifacts remain untouched. The live caller owns recording gates and budgets.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil

from tools import mosaico_legacy_layout as layout

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "firmware/.build-cache/builds/2026-10-27-native-control-01"
OVERLAY = ROOT / "tools/mosaico_legacy_profile"
BUILDS = ROOT / "firmware/.build-cache/builds"
PATCH_NAMES = ("CMakeLists.txt", "main/app_recovery.c", "main/app_fs.c",
               "boards/esp_mosaico/setup_nand_flash.c", "components/app_claw/app_claw_cli.c")


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def once(text, before, after):
    if text.count(before) != 1:
        raise ValueError("source contract changed; do not guess a patch location")
    return text.replace(before, after, 1)


def transform(name, text):
    if ("Legacy preservation: automatic NAND seed recovery disabled" in text or
            "No test/sysmeta partition or recovery boot intent in the legacy layout" in text):
        raise ValueError("legacy patch already applied")
    if name == "CMakeLists.txt":
        text = once(text, 'include("${CMAKE_SOURCE_DIR}/tools/cmake/flash_partition_defaults.cmake")',
                    'set(EDGE_AGENT_PARTITION_TABLE "partitions.legacy.csv")\n'
                    'include("${CMAKE_SOURCE_DIR}/tools/cmake/flash_partition_defaults.cmake")')
        return once(text, 'include("${CMAKE_SOURCE_DIR}/tools/cmake/retained_recovery.cmake")',
                    'include("${CMAKE_SOURCE_DIR}/tools/cmake/legacy_layout.cmake")')
    if name == "boards/esp_mosaico/setup_nand_flash.c":
        return once(text,
                    '// Recover from an unreadable or incompatible filesystem by recreating it.\n'
                    '        // This intentionally discards the existing NAND contents on mount failure.\n'
                    '        .format_if_mount_failed = true,',
                    '// Legacy preservation: fail mount instead of formatting existing NAND.\n'
                    '        .format_if_mount_failed = false,')
    if name == "main/app_fs.c":
        text = once(text, 'static esp_err_t run_recovery(void)\n{',
                    'static esp_err_t run_recovery(void)\n{\n'
                    '    // No copying defaults or changing recovery receipts on legacy first boot.\n'
                    '    ESP_LOGW(TAG, "Legacy preservation: automatic NAND seed recovery disabled");\n'
                    '    return ESP_OK;')
        return once(text, 'esp_err_t app_fs_factory_reset(void)\n{',
                    'esp_err_t app_fs_factory_reset(void)\n{\n'
                    '    // Never erase old DATA through this compatibility build.\n'
                    '    return ESP_ERR_NOT_SUPPORTED;')
    if name == "components/app_claw/app_claw_cli.c":
        return once(text, 'static esp_err_t request_vibe_mode(void)\n{',
                    'static esp_err_t request_vibe_mode(void)\n{\n'
                    '    // No test/sysmeta partition or recovery boot intent in the legacy layout.\n'
                    '    return ESP_ERR_NOT_SUPPORTED;')
    raise ValueError("unreviewed patch target")


def rewrite_config(text):
    values = {"CONFIG_PARTITION_TABLE_CUSTOM_FILENAME": '"partitions.legacy.csv"',
              "CONFIG_PARTITION_TABLE_FILENAME": '"partitions.legacy.csv"',
              "CONFIG_PARTITION_TABLE_OFFSET": "0x9000"}
    for key, value in values.items():
        text, count = re.subn(r"^" + key + r"=.*$", key + "=" + value, text, flags=re.M)
        if count != 1:
            raise ValueError("sdkconfig contract changed")
    return text


def prepare(destination, metadata_path, prior_pins):
    """Called only after live readiness. Refuses adoption/overwrite of a tree."""
    destination = Path(os.path.abspath(destination))
    if (destination.name != "source" or destination.parent.parent != BUILDS or
            not re.fullmatch(r"\d{4}-\d{2}-\d{2}-legacy-build-\d+", destination.parent.name)):
        raise ValueError("destination must be a new legacy build under the isolated cache")
    for parent in (BUILDS, *BUILDS.parents):
        if parent.is_symlink():
            raise ValueError("symlink build parent")
    if destination.parent.exists() or destination.parent.is_symlink():
        raise ValueError("fresh isolated destination required")
    source = NATIVE / "source"
    rows = layout.load_field_table(metadata_path)
    for name in PATCH_NAMES:
        relative = "firmware/esp-mosaico-claw/" + name
        if digest(source / name) != prior_pins[relative]:
            raise ValueError("native source no longer matches the reviewed snapshot")
    originals = {name: digest(source / name) for name in PATCH_NAMES}
    # Validate every write target, including parents, before copying or editing.
    writable = (*PATCH_NAMES, "sdkconfig", "tools/cmake/retained_recovery.cmake",
                "components/gen_bmgr_codes/CMakeLists.txt", "components/gen_bmgr_codes/idf_component.yml",
                "dependencies.lock")
    for name in writable:
        layout.regular_file(source / name, 16 * 1024 * 1024)
    transformed = {name: (OVERLAY / "app_recovery.c").read_text() if name == "main/app_recovery.c"
                   else transform(name, (source / name).read_text()) for name in PATCH_NAMES}
    rewritten_config = rewrite_config((source / "sdkconfig").read_text())
    for name in ("tools/cmake/legacy_layout.cmake", "partitions.legacy.csv"):
        if (source / name).exists() or (source / name).is_symlink():
            raise ValueError("new overlay target already exists in original source")
    destination.parent.mkdir()  # Exclusive parent owns both source and report.
    # Copy, never hardlink. Do not inherit an old CMake/build cache or git worktree.
    shutil.copytree(source, destination, symlinks=True,
                    ignore=shutil.ignore_patterns("build", ".git", "__pycache__", ".DS_Store"))
    changed = {}
    for name in PATCH_NAMES:
        path = destination / name
        if path.is_symlink():
            raise ValueError("patch target is a symlink")
        path.write_text(transformed[name])
        changed[name] = {"before": originals[name], "after": digest(path)}
    (destination / "tools/cmake/legacy_layout.cmake").write_text((OVERLAY / "legacy_layout.cmake").read_text())
    (destination / "partitions.legacy.csv").write_text(layout.csv_text(rows))
    config = destination / "sdkconfig"
    config.write_text(rewritten_config)
    # Board-manager generated text records its old absolute source path.
    relocated = []
    for name in ("components/gen_bmgr_codes/CMakeLists.txt", "components/gen_bmgr_codes/idf_component.yml", "dependencies.lock"):
        path = destination / name
        text = path.read_text()
        if str(source) in text:
            path.write_text(text.replace(str(source), str(destination)))
            relocated.append(name)
    if any(digest(source / name) != expected for name, expected in originals.items()):
        raise ValueError("original source changed during staging")
    report = {"schema": 1, "stage": "isolated_source_prepared_not_built", "changes": changed,
              "relocated_text": relocated, "original_source_unchanged": True,
              "flash_targets": "blocked_by_failed_dependency", "deployment_ready": False,
              "nand_no_autoformat": True, "nand_no_seed_overwrite": True,
              "factory_reset": "unsupported", "vibe": "unsupported"}
    with (destination.parent / "LEGACY.SOURCE.json").open("x") as stream:
        stream.write(json.dumps(report, indent=2) + "\n")
    return report


def build_environment():
    env = dict(os.environ)
    env.update(IDF_PATH=str(NATIVE / "esp-idf"),
               IDF_TOOLS_PATH=str(ROOT / "firmware/.build-cache/idf-tools"),
               IDF_PYTHON_ENV_PATH=str(ROOT / "firmware/.build-cache/idf-tools/python_env/idf6.2_py3.12_env"),
               IDF_COMPONENT_CACHE_PATH=str(ROOT / "firmware/.build-cache/idf-component-cache"),
               PYTHONDONTWRITEBYTECODE="1", IDF_CCACHE_ENABLE="1",
               IDF_COMPONENT_CHECK_NEW_VERSION="0")
    env["PATH"] = str(Path(env["IDF_PYTHON_ENV_PATH"]) / "bin") + os.pathsep + env.get("PATH", "/usr/bin:/bin")
    return env


def build_argv():
    # Fixed target, no pass-through user options, flash/monitor/serial actions.
    # OS-enforced network denial, including component-manager subprocesses.
    # Do not rely on the unsupported IDF_COMPONENT_MANAGER_OFFLINE variable.
    return ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)",
            "/bin/bash", "--noprofile", "--norc", "-c",
            'source "$IDF_PATH/export.sh" && idf.py reconfigure && exec ninja -C build -j4 loom_legacy_images']
