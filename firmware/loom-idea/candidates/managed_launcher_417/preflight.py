"""Read-only link preflight after 416. No object, link, recording or device dispatch."""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[4]
ARCHIVES = (ROOT / "copis/宣传计划/05-Mosaico实机纪录/"
            "EP04-LoomRuntime上传与验证/执行记录")
RUN_416 = ARCHIVES / "2026-11-25-ep04-idea-launcher-transfer-receipt-416"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def plan():
    base = runpy.run_path(str(RUN_416 / "task.py"))
    pins, files, compiles, archives, argv = base["check_ready"]()
    matching = base["matching"]
    predecessor = matching(RUN_416 / "result.json",
                           "8957228fa59cd5e85b09e3234d8ae9f3c1503b0036a2da4f05b0963bfdecdde6")
    result = base["read"](RUN_416 / "result.json")
    require(not result["passed"] and result["host_cases"] == 21 and
            result["target_objects"] == 8 and not result["elf_linked"] and
            result["pinned_inputs"] == pins, "416 assumptions drift")
    build, prev, stage = (base[k] for k in ("BUILD", "PREV", "STAGE"))
    fence_dir = stage / "integration/display_first_frame"
    wrapper = fence_dir / "presenter_overlay.c"
    bindings = {
        str(fence_dir / name): matching(fence_dir / name, digest) for name, digest in {
            "presenter_overlay.c": "50b1a41c88b3f90ffa32e11319b982d25298e86868237735ea6e1e88a1179762",
            "fence.h": "79a89c54b626ba25762064ba9d6e6b4f53f43a6978cde9817398c342b9b8e462",
            "fence_impl.inc": "c694a087fc091284d3fd29debab56a43430ee17ba3c426d23ae731f1aa5280c2",
        }.items()
    }
    require(wrapper.read_text().splitlines()[-2:] ==
            ['#include "esp_display_presenter.c"', '#include "fence_impl.inc"'],
            "386 wrapper structure changed")
    old_text = files["presenter.c"].decode()
    require(old_text.encode() == (RUN_416 / "验收/presenter.c").read_bytes(), "416 overlay output drift")
    needle = '''    const bool watch_te = out_ticket != NULL &&
                          presenter->endpoint_ops != NULL &&
                          strcmp(presenter->endpoint_ops->name, "te_compose") == 0;
    const uint64_t before = watch_te ? presenter->endpoint_ops->completed_transfer(
                                          presenter->mode_ctx) : 0;'''
    require(old_text.count(needle) == 1, "416 TE witness splice drift")
    # Inherit the already compiled native full-frame fence's endpoint guards
    # without coercing LVGL PARTITION/AREAS into the fence's FULL-only API.
    revised = old_text.replace(needle, '''    const bool watch_te = out_ticket != NULL && supports_exact_te(presenter) &&
                          esp_display_present_tracker_get_producer_task(presenter->tracker) ==
                          xTaskGetCurrentTaskHandle();
    const uint64_t before = watch_te ? presenter->endpoint_ops->last_submitted(
                                          presenter->mode_ctx) : 0;''')
    start = "esp_err_t loom416_commit_observed(\n"
    require(revised.count(start) == 1, "416 commit definition drift")
    files["esp_display_presenter.c"] = revised.replace(
        start, "static bool supports_exact_te(const esp_display_presenter_t *p);\n\n" + start).encode()
    del files["presenter.c"]
    files[wrapper.name] = wrapper.read_bytes()
    db = build / "compile_commands.json"
    bindings[str(db)] = matching(db, "f500592f81bf61d2a6db249a2b2815d90cc713ea18303ab179a5884bf3968556")
    row, = (r for r in base["read"](db) if r["file"] == str(wrapper))
    cmd = shlex.split(row["command"])
    require(Path(row["directory"]) == build and cmd[0] == compiles["presenter.c"][0][0] and
            cmd[-4] == "-o" and cmd[-2:] == ["-c", str(wrapper)] and
            Path(cmd[-3]).name == "presenter_overlay.c.obj", "386 compile row changed")
    compiles[wrapper.name] = (cmd[:-4] + ["-iquote", str(fence_dir),
                                        "-I" + str(base["SOURCE"]), "-fdiagnostics-color=never"],
                             "presenter_overlay.c.obj")
    del compiles["presenter.c"]
    require(archives[base["PA"]] == ["esp_display_presenter.c.obj"], "416 presenter member expectation drift")
    archives[base["PA"]] = ["presenter_overlay.c.obj"]
    ar = Path(argv[0]).with_name("riscv32-esp-elf-ar")
    inventory = {}
    link_map = (prev / "验收/loom_managed_415.map").read_text().split("Cross Reference Table")[-1]
    definitions = {
        base["PA"]: {"esp_display_presenter_commit_frame": "presenter_overlay.c.obj",
                     "loom_presenter_commit_exact": "presenter_overlay.c.obj",
                     "loom_presenter_require_te": "presenter_overlay.c.obj"},
        base["LA"]: {"lvgl_present_display_register": "lvgl_present_display.c.obj"},
        base["DS"]: {"display_service_session_begin_close_internal": "display_service.c.obj",
                     "display_present_lease_begin_handoff": "display_present_lease.c.obj"},
        base["LU"]: {"lua_lvgl_deinit_runtime": "lua_lvgl_runtime.c.obj"},
    }
    for archive, members in archives.items():
        before = subprocess.check_output([ar, "t", build / archive], text=True, timeout=10).splitlines()
        require(all(before.count(m) == 1 for m in members), f"archive replacement is ambiguous: {archive}")
        inventory[archive] = dict(replace=members, unchanged=len(before) - len(members))
        for symbol, member in definitions[archive].items():
            row = re.search(r"(?m)^" + re.escape(symbol) + r"[ \t]+(\S[^\n]*)$", link_map)
            require(row and row[1].strip() == f"{archive}({member})",
                    f"unexpected linked symbol provider: {symbol}")
    return files, compiles, build, inventory, bindings, predecessor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--syntax", action="store_true")
    args = parser.parse_args()
    files, compiles, build, inventory, bindings, predecessor = plan()
    report = dict(archive_origin_check="PASS", archives=inventory, dependencies=bindings,
                  predecessor=predecessor, syntax="not-run", object_compiled=False, elf_linked=False,
                  deployment_ready=False, device_requests=0)
    if args.syntax:
        src = "presenter_overlay.c"
        with tempfile.TemporaryDirectory(prefix="loom417-syntax-") as folder:
            d = Path(folder)
            for name in (src, "esp_display_presenter.c"):
                (d / name).write_bytes(files[name])
            cmd, _ = compiles[src]
            env = {**os.environ, "TMPDIR": folder}
            deps = subprocess.check_output([*cmd, "-M", str(d / src)], cwd=build, env=env,
                                           text=True, timeout=20)
            require(str(d / "esp_display_presenter.c") in deps and
                    all(p in deps for p in bindings if p.endswith(("fence.h", "fence_impl.inc"))),
                    "corrected wrapper did not resolve the generated presenter and both original fence files")
            subprocess.run([*cmd, "-fsyntax-only", str(d / src)], cwd=build, env=env,
                           check=True, timeout=20)
        report["syntax"] = "PASS"
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
