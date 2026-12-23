"""Static require graph for the fixed SYSTEM image."""
import re
from typing import Iterable, Set

REQUIRE = re.compile(
    r"""(?:\brequire\s*\(|\bpcall\s*\(\s*require\s*,)\s*['"]([a-zA-Z0-9_.]+)['"]\s*\)"""
)
BOOT_MODULES = {"storage", "json", "lvgl", "loom_touch"}
OPTIONAL_MODULES = {"board_manager", "gpio", "system", "capability", "thread", "http_server", "loom_security"}
NATIVE_MODULES = BOOT_MODULES | OPTIONAL_MODULES


def references(source: bytes) -> Set[str]:
    return set(REQUIRE.findall(source.decode("utf-8-sig")))


def missing(files: Iterable[str], sources: dict) -> dict:
    assets = {name[:-4].replace("/", ".") for name in files if name.endswith(".lua")}
    result = {}
    for name, source in sources.items():
        unknown = sorted(references(source) - assets - NATIVE_MODULES)
        if unknown:
            result[name] = unknown
    return result
