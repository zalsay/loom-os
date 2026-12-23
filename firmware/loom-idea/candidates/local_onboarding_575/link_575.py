"""Candidate-only overlay: local Loom setup and one read-only web guide."""
from argparse import ArgumentParser
from hashlib import sha256
import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

CAND=Path(__file__).resolve().parent
OLD=CAND.with_name("single_image_574")/"link_574.py"
OLD_PIN="b529c3ef00e3b6477091f140dc76efae23d250fce37d0c8da77ea64d57d28f2c"
LINKDIR=CAND.with_name("idea_sta_budget_571")

def replace(raw,a,b):
    if raw.count(a)!=1: raise ValueError("onboarding overlay anchor drift: "+repr(a))
    return raw.replace(a,b,1)

def extra_native(files, assets, pack):
    bind="main/loom_launcher_control_lua.inc"
    a='static int l565_lua_begin(lua_State *vm)'
    files[bind]=replace(files[bind].decode(),a,
        '#pragma GCC push_options\n#pragma GCC optimize ("Oz")\n#include "ui_575.inc"\n'
        '#pragma GCC pop_options\n\n'+a).encode()
    a='{"pair_install_state", l565_lua_state},'
    files[bind]=replace(files[bind].decode(),a,
        '{"open_local_setup", m575_lua_settings}, '+a).encode()
    runner="main/loom_launcher_runner.inc"
    edge="    return loom_borrow_lvgl_release_locked(s_resident_launcher.vm, session, parking);"
    files[runner]=replace(files[runner].decode(),edge,"    m575_close_locked();\n"+edge).encode()
    for p in ("ui_575.inc","model_profile_575.h","model_profile_575.inc","model_store_575.inc","sta_575.inc"):
        files["main/"+p]=(CAND/p).read_bytes()
    patch_launcher(assets,pack)

def patch_launcher(assets,pack):
    lua=assets/"ui/launcher.lua"
    anchor='        view.show {title = "Settings", rows = rows, actions = {action("Back", home)}}'
    raw=replace(lua.read_text(),anchor,'''        local footer = {action("Back", home)}
        if owner and owner.open_local_setup then
            footer[2] = action("Wi-Fi", function() owner.open_local_setup(0) end)
            footer[3] = action("AI Model", function() owner.open_local_setup(1) end)
        end
        view.show {title = "Settings", rows = rows, actions = footer}
''').encode()
    lua.write_bytes(raw)
    pack.PINS=tuple((name,len(raw),sha256(raw).hexdigest()) if name=="ui/launcher.lua" else (name,n,d)
                    for name,n,d in pack.PINS)

def page_module(path):
    raw=(LINKDIR/"compact_route.py").read_text()
    path.write_text(raw.replace('CAND = Path(__file__).resolve().parent',
        f'CAND = Path({str(LINKDIR)!r})').replace('(ARCH / "index.html").read_bytes()',
        f'Path({str(CAND/"index.html")!r}).read_bytes()').replace(
        '72cbec890e175cf6e0db1dfb58082aee3dc2c265613f0149ca7dee924bc68fb9',
        sha256((CAND/"index.html").read_bytes()).hexdigest()).replace(
        'linked_only=True','linked_only=False'))

def build(where, oldmap):
    data=OLD.read_bytes()
    if sha256(data).hexdigest()!=OLD_PIN: raise ValueError("link recipe 574 changed")
    context={"__file__":str(OLD), "__name__":"sealed574_fork_575"}
    exec(compile(data,OLD,"exec"),context)
    original=context["pinned"]
    with TemporaryDirectory(prefix="loom575-fixed-public-page-") as tmp:
        compact=Path(tmp)/"compact_route_575.py"
        page_module(compact)
        def pinned(file):
            src=original(file)
            if file==LINKDIR/"measure_opt.py":
                src=replace(src,"import compact_route",
                    f"""from importlib.util import module_from_spec, spec_from_file_location
sp = spec_from_file_location("compact_575_local", {str(compact)!r})
compact_route = module_from_spec(sp)
sp.loader.exec_module(compact_route)""")
                header_hook = '                raw = probe.old.change.patch(raw, anchor, new)'
                new_headers = r"""
                original_headers = '        if font:\n            flags.append("-DLV_FONT_MONTSERRAT_36=1")'
                extra_headers = '''        if name == stock.PLATFORM:
            wifi = next(row for key, row in entries.items() if key.endswith("/esp_wifi/src/wifi_init.c"))
            flags.extend(token for token in shlex.split(wifi["command"]) if token.startswith("-I"))
''' + original_headers
                raw = probe.old.change.patch(raw, original_headers, extra_headers)
"""
                src=replace(src,header_hook,header_hook + new_headers)
                anchor="            previous(base, stock, files, work, source, overlay, pack)"
                src=replace(src,anchor,f'''            sp = spec_from_file_location("native_575_local", {str(Path(__file__).resolve())!r})
            mod = module_from_spec(sp)
            sp.loader.exec_module(mod)
            mod.extra_native(files, source, pack)
'''+anchor)
            return src
        context["pinned"]=pinned
        context["measure"](oldmap,where,"lto")

if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("old_sta_map",type=Path)
    p.add_argument("fresh_output",type=Path)
    a=p.parse_args()
    build(a.fresh_output.absolute(),a.old_sta_map.absolute())
