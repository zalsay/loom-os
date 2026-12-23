"""The exact module-name contract shared by the 515 native Lua searcher."""
import re
from typing import Optional

_NAME = re.compile(r"[a-z0-9_]+(?:\.[a-z0-9_]+)*\Z")


def module_path(name: str) -> Optional[str]:
    if (not isinstance(name, str) or name.endswith(".lua")
            or not _NAME.fullmatch(name)):
        return None
    path = "/system/" + name.replace(".", "/") + ".lua"
    if len(path) > 191:
        return None
    return path


def search(name: str, assets: set) -> Optional[str]:
    path = module_path(name)
    if path is None:
        return None
    relative = path.removeprefix("/system/")
    return path if relative in assets else None
