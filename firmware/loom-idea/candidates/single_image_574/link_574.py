"""S31 offline-only experiment: one image, no NAND bundle and no device I/O."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from shutil import copyfile

CAND = Path(__file__).resolve().parent
BUDGET = CAND.with_name("idea_sta_budget_571")
OLD_569 = CAND.with_name("button_stability_569") / "build_569.py"
SOURCES = {
    OLD_569: "710b7d23fa0f78df26bc6098c67f3fbca251783c3a5504e0d926041bfe3e78a3",
    BUDGET/"optimize_link.py": "3703b58217708e44dc80278d72f95f05983837ec99907ab4631ab5741cf2ac91",
    BUDGET/"measure_opt.py": "15eceb8a7c99187ebcddd9a73e7943d1766b0e70cc6683e9aa5ab622dc614ce3",
}
EXTRAS = {"libespressif__esp_lv_eaf_player.a", "libloom_display.a", "liblua_module_storage.a"}
LTO_SCOPE = {"liblvgl__lvgl.a", "libgeorgik__lua.a", "liblua_module_json.a",
             "libespressif__cjson.a"}

def pinned(path):
    data=path.read_bytes()
    if sha256(data).hexdigest()!=SOURCES[path]:
        raise ValueError("sealed experiment source changed: " + path.name)
    return data.decode()

def splice(text,anchor,rep):
    if text.count(anchor)!=1:
        raise ValueError("sealed experiment anchor changed")
    return text.replace(anchor,rep,1)

def recover_569(out):
    src=pinned(OLD_569)
    out.mkdir(mode=0o700)
    src=splice(src,'        elf = work / "s31" / (recipe.NAME + ".elf")',
        '        elf = work / "s31" / (recipe.NAME + ".elf")\n'
        '        copyfile(work / "s31" / "504.map", MAP_OUTPUT / "569.map")')
    ns={"__file__":str(OLD_569),"__name__":"restore569_map_only","MAP_OUTPUT":out,"copyfile":copyfile}
    sys.path.insert(0, str(OLD_569.parent))
    try:
        exec(compile(src,OLD_569,"exec"),ns)
        with TemporaryDirectory(prefix="loom574-original-569-") as scratch:
            image=Path(scratch)/"one-use"
            ns["build"](image)
            copyfile(image/"RESULT.json",out/"569.json")
    finally:
        sys.path.remove(str(OLD_569.parent))

def measure(board_map,out,mode):
    optimizer_path=BUDGET/"optimize_link.py"
    raw=pinned(optimizer_path)
    raw=splice(raw,'    "libcap_lua.a", "liblua_module_json.a", "libespressif__cjson.a", "libclaw_core.a",',
            '    "libcap_lua.a", "liblua_module_json.a", "libespressif__cjson.a", "libclaw_core.a",\n    '+
            ', '.join(repr(n) for n in sorted(EXTRAS)) + ',')
    if mode=="lto":
        select=repr(sorted(LTO_SCOPE))
        raw=splice(raw,
            '        actual = ["-Oz" if item=="-Og" else item for item in args]',
            f'''        do_lto = archive in {select}
        if do_lto and args.count("-fno-lto") != 1:
            raise ValueError("missing stock no-LTO flag")
        actual = ["-Oz" if item=="-Og" else "-flto=4" if do_lto and item=="-fno-lto"
                  else item for item in args]
        if do_lto:
            actual.insert(1, "-ffat-lto-objects")''')
        raw=splice(raw,'    ar = compiler.with_name("riscv32-esp-elf-ar")',
                   '    ar = compiler.with_name("riscv32-esp-elf-gcc-ar")')
        raw=splice(raw,'    return [rewritten.get(token, token) for token in original]',
            '''    final = [rewritten.get(token, token) for token in original]
    final = ["-flto=4" if a=="-fno-lto" else a for a in final]
    if "-flto=4" not in final:
        final.insert(1, "-flto=4")
    final.insert(2, "-Werror=lto-type-mismatch")
    return final''')
    recipe=BUDGET/"measure_opt.py"
    code=pinned(recipe)
    with TemporaryDirectory(prefix="loom574-opt-") as tmp:
        patch=Path(tmp)/("574_"+mode+".py")
        patch.write_text(raw)
        code=splice(code,"                script = str(optimize_link.__file__)",f"                script = {str(patch)!r}")
        ns={"__file__":str(recipe),"__name__":"measure_single_main_574"}
        sys.path.insert(0,str(BUDGET))
        try:
            exec(compile(code,recipe,"exec"),ns)
            ns["measure"](out,board_map,True,True,True,True)
        finally:
            sys.path.remove(str(BUDGET))

if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["map569","extra-oz","lto"])
    parser.add_argument("output",type=Path)
    parser.add_argument("--sta-map",type=Path)
    a=parser.parse_args()
    if a.mode=="map569":
        recover_569(a.output.absolute())
    else:
        if a.sta_map is None:
            parser.error("--sta-map required")
        measure(a.sta_map.absolute(), a.output.absolute(),a.mode)
