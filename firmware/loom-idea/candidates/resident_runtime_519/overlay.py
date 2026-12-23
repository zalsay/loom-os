"""519 offline diagnostic overlay: classify resident Launcher failure stage."""
from pathlib import Path
from importlib.util import module_from_spec, spec_from_file_location

def load(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec); spec.loader.exec_module(module)
    return module
CAND = Path(__file__).resolve().parent
PARENT = CAND.with_name('resident_runtime_518')
spec = spec_from_file_location('resident_runtime_518_overlay', PARENT/'overlay.py')
parent = module_from_spec(spec); spec.loader.exec_module(parent)
PROJECT, ROOT = parent.PROJECT, parent.ROOT
MAIN = 'main/main.c'

def patches():
    base, stock, files = parent.patches()
    name='main/loom_launcher_runner.inc'
    source=files[name].decode()
    marker='''    s_resident_launcher.outcome = LOOM_LAUNCHER_SCRIPT_FAILED;\n    esp_err_t bind = loom_borrow_lvgl_bind(vm, s_resident_launcher.display);\n'''
    repl='''    s_resident_launcher.outcome = LOOM_LAUNCHER_SCRIPT_FAILED;\n    ESP_LOGI(TAG, "Launcher diagnostic stage=bind");\n    esp_err_t bind = loom_borrow_lvgl_bind(vm, s_resident_launcher.display);\n'''
    if source.count(marker)!=1: raise ValueError('bind marker mismatch')
    source=source.replace(marker,repl,1)
    old='''        out->lua_status = lua_pcall(vm, 0, 1, 0);\n        if (out->lua_status == LUA_OK && !launcher_first_frame(vm, job == 1)) {\n            ESP_LOGE(TAG, "Launcher first frame not admitted; no installation confirmation");\n            out->lua_status = LUA_ERRRUN;\n        }\n'''
    new='''        out->lua_status = lua_pcall(vm, 0, 1, 0);\n        if (out->lua_status != LUA_OK) {\n            const int top = lua_gettop(vm);\n            ESP_LOGE(TAG, "Launcher diagnostic stage=lua_pcall status=%d top=%d type=%d",\n                     out->lua_status, top, top > 0 ? lua_type(vm, -1) : LUA_TNONE);\n        }\n        if (out->lua_status == LUA_OK && !launcher_first_frame(vm, job == 1)) {\n            ESP_LOGE(TAG, "Launcher diagnostic stage=first_frame result=not_admitted");\n            out->lua_status = LUA_ERRRUN;\n        }\n'''
    if source.count(old)!=1: raise ValueError('pcall marker mismatch')
    files[name]=source.replace(old,new,1).encode()
    return base, stock, files
