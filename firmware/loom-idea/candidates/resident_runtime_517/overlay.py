"""Boot the pinned SYSTEM main.lua in the resident 512 display owner."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

CAND = Path(__file__).resolve().parent
PROJECT = CAND.parents[1]
ROOT = PROJECT.parents[1]
RUNNER = "main/loom_launcher_runner.inc"
ENTRY = "main/loom_launcher_entry_499.inc"
CONTROL = "main/loom_launcher_control.inc"


def load(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


owner = load("stable_512", CAND.with_name("stable_pages_512") / "overlay.py")
loader = load("loader_515", CAND.with_name("runtime_loader_515") / "overlay.py")


def patches():
    base, stock, files, _, _ = owner.patches()
    runner = files[RUNNER].decode()
    begin = runner.index("static int lua_launcher_system_search(")
    base_start = runner.index("static void lua_launcher_base(", begin)
    execute = runner.index("static int lua_launcher_execute(", base_start)
    end = runner.index("static esp_err_t launcher_native_release(", execute)
    runtime = loader.SEARCHER + "\n" + runner[base_start:execute] + (CAND / "execute.inc").read_text()
    files[ENTRY] = runtime.encode()
    include = '#include "loom_launcher_entry_499.inc"\n'
    files[RUNNER] = (runner[:begin].replace(include, '', 1) + include + '\n' + runner[end:]).encode()
    control = files[CONTROL]
    old = b"if (action == LOOM506_OPEN_DEMO || action == LOOM506_EXIT)"
    assert control.count(old) == 1
    files[CONTROL] = control.replace(old, b"if (action == LOOM506_EXIT)")
    return base, stock, files
