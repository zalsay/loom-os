"""Rebuild only C members reached by the measured STA graph with -Oz, in temp archives."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess

# Limit the experiment to higher-level code. Keep boot/recovery, pairing
# crypto, ROM, HAL, logging and vendor prebuilt Wi-Fi blobs unchanged.
ALLOWED = frozenset({
    "liblvgl__lvgl.a", "libgeorgik__lua.a", "liblwip.a", "libwpa_supplicant.a",
    "libesp_new_jpeg.a", "liblua_module_lvgl.a", "libespressif__esp_display_present.a",
    "libdisplay_service.a", "libesp_lvgl_present.a",
    "libesp_netif.a", "libesp_wifi.a", "libesp_http_server.a", "libhttp_parser.a",
    "libcap_lua.a", "liblua_module_json.a", "libespressif__cjson.a", "libclaw_core.a",
})


def package_members(map_content):
    graph = re.split(r"\n(?:Discarded input sections|Allocating common symbols|Memory Configuration)", map_content, maxsplit=1)[0]
    hits = re.findall(r"\/((?:lib)[a-zA-Z_0-9]+\.a)\(([^()]+\.c\.obj)\)", graph)
    return set((archive, member) for archive, member in hits if archive in ALLOWED)


def relink_args(argv, build_dir, work, original_map, scoped_overlays):
    original = tuple(argv)
    by_name = {}
    for item in original:
        if not item.endswith(".a"):
            continue
        name = Path(item).name
        if name in ALLOWED:
            if name in by_name and by_name[name] != item:
                raise ValueError("ambiguous source archive " + name)
            by_name[name] = item
    requested = package_members(Path(original_map).read_text(errors="strict"))
    wanted = requested & set((a, n) for a,n in requested if a in by_name)
    compile_db = json.loads((build_dir / "compile_commands.json").read_bytes())
    candidates = {}
    overlaps = {Path(path).name + ".obj" for path in scoped_overlays}
    overlaps.add("lv_font_montserrat_36.c.obj")  # retained override adds the font compile definition

    for row in compile_db:
        args = shlex.split(row["command"])
        if len(args) < 6 or args[-4] != "-o" or args[-2:] != ["-c", row["file"]] or not row["file"].endswith(".c"):
            continue
        obj = Path(args[-3])
        if len(obj.parts)<3 or obj.parts[0]!="esp-idf":
            continue
        archive, member = "lib" + obj.parts[1] + ".a", obj.name
        key = (archive, member)
        if (key not in wanted and archive not in {"libesp_http_server.a","libhttp_parser.a"}) or member in overlaps or "-Og" not in args:
            continue
        if key in candidates:
            raise ValueError("ambiguous C archive member: " + repr(key))
        candidates[key] = (args, Path(row["directory"]))
    if not 190 <= len(candidates) <= 440:
        raise ValueError("unexpected sizing recompile scope: " + str(len(candidates)))
    root = work / "oz-experiment"
    root.mkdir()
    for name in by_name:
        (root / name[:-2]).mkdir()

    def compile(row):
        (archive, member), (args, directory) = row
        dst = root / archive[:-2] / member
        actual = ["-Oz" if item=="-Og" else item for item in args]
        actual[-3] = str(dst)
        subprocess.run(actual, cwd=directory, check=True, timeout=70, capture_output=True)
        if dst.read_bytes()[18:20] != b"\xf3\x00":
            raise ValueError("not S31: " + str(dst))
        return archive, dst

    with ThreadPoolExecutor(max_workers=6) as threads:
        inputs = defaultdict(list)
        for name, path in threads.map(compile, sorted(candidates.items())):
            inputs[name].append(path)

    compiler = Path(original[0])
    ar = compiler.with_name("riscv32-esp-elf-ar")
    rewritten = {}
    for archive, objects in inputs.items():
        argument = by_name[archive]
        src = Path(argument)
        if not src.is_absolute():
            src = build_dir / src
        target = root / archive
        shutil.copyfile(src, target)
        names = subprocess.check_output([ar, "t", target], timeout=8, text=True).splitlines()
        if any(names.count(p.name) != 1 for p in objects) or not original.count(argument):
            raise ValueError("verified archive member missing or overwritten")
        subprocess.run([ar, "r", target, *objects], timeout=15, check=True)
        rewritten[argument] = str(target)
    progress = {name:len(paths) for name, paths in inputs.items()}
    (work / "OPT-SCOPE.json").write_text(json.dumps(progress, indent=2) + "\n")
    print("PASS optimized graph, unchanged source/config/archives:", progress, flush=True)
    return [rewritten.get(token, token) for token in original]
