"""Compile selected exact 496 C functions with minimal host-only stubs."""
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import tempfile

CAND = Path(__file__).resolve().parent
STAGE = CAND.parents[2] / ".deps/display-build-496-stable-display"
SERVICE = "components/display_service/src/"
LUA = "third-party/esp-claw/components/lua_modules/lua_module_lvgl/src/lua_lvgl_runtime.c"
RUNNER = "third-party/esp-claw/components/claw_capabilities/cap_lua/src/cap_lua_runtime.c"
SOURCES = {
    SERVICE + "display_service.c": "1cd3d1d09bfdd566349fe2ccb4d0c73a379c13ffcddc993727166bf094e03e3a",
    SERVICE + "display_service_lvgl.c": "2fca7ee0e4e67b9d585095ae453962c416dd14824538f77eac48093b69bf2e4d",
    SERVICE + "display_present_lease.c": "26184f7b4cf6cc39b6180e6622d374f4aa94ff3ae9691cdf35b0aaf31f7d8561",
    SERVICE + "display_present_lease.h": "18b2b7a79b8cf93bf22a873d69cb55bfa1494ad0d177800b4eede7e660a5e7f3",
    "main/loom_platform_display.c": "c511d39b45ac53003ba177edcdcdc6228db94f5bc33d4765a3eb5ffe8ceb8bb4",
    LUA: "b53edb2c84d03de3eaaf7e36f3c142178e5fb397f46dcb04272ab556b3ff487a",
    RUNNER: "d66d6054df20b269e4cb8be2658d889831b2d68cd18a1f4fe89f860ff4db54e7",
}
PATHS = {
    "main/loom_platform_display.c": ("baseline_quiesce", "baseline_activate"),
    SERVICE + "display_service.c": (
        "display_service_active_producer", "display_service_clear_exclusive_producer",
        "display_service_session_alloc_internal", "display_service_session_free_internal",
        "display_service_session_begin_close_internal", "display_service_session_abort_close_internal",
        "display_service_session_take_cleanup_internal", "display_service_handoff",
        "display_service_presenter_release",
    ),
    SERVICE + "display_service_lvgl.c": ("display_service_lvgl_prepare_close_internal",),
}


def check():
    source = {}
    for name, digest in SOURCES.items():
        raw = (STAGE / name).read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError("changed sealed input: " + name)
        source[name] = raw.decode()
    return source


def function(source, name):
    matches = list(re.finditer(r"^" + re.escape(name) + r"\(|^[a-z_][\w *]+\b" +
                              re.escape(name) + r"\(", source, re.M))
    matches = [m for m in matches if re.search(r"\)[\t \r\n]*\{",
        source[m.end():].split(";", 1)[0])]
    if len(matches) != 1:
        raise ValueError("unique definition missing: " + name)
    start = matches[0].start()
    if source[start:].startswith(name + "("):
        start = source.rindex("\n", 0, start - 1) + 1  # Return type on preceding line.
    match = re.search(r"^}", source[matches[0].end():], re.M)
    if match is None:
        raise ValueError("end of definition missing: " + name)
    return source[start:matches[0].end() + match.end()]


def run():
    sources = check()
    bodies = [function(sources[path], name) for path, names in PATHS.items() for name in names]
    bodies += [function(sources[SERVICE + "display_service.c"], "display_service_close")]
    bodies += [function(sources[LUA], name) for name in (
        "lua_lvgl_quiesce_runtime", "lua_lvgl_session_cleanup_cb", "lua_lvgl_deinit_runtime",
        "lua_lvgl_exit_cleanup")]
    if "    cap_lua_run_exit_cleanups(L);\n    lua_close(L);" not in sources[RUNNER]:
        raise ValueError("unconditional stock exit sequence no longer matches")
    baseline = bodies[1].split("{", 1)[1]
    if re.sub(r"/\*.*?\*/", "", baseline, flags=re.S).split() != [
            "(void)ctx;", "(void)presenter;", "(void)generation;", "return", "ESP_OK;", "}"]:
        raise ValueError("baseline producer is no longer the expected no-op")

    with tempfile.TemporaryDirectory(prefix="loom-496-native-") as name:
        tmp = Path(name)
        generated = tmp / "frozen_paths.inc"
        generated.write_text("\n\n".join(bodies) + "\n", encoding="utf-8")
        binary = tmp / "probe"
        subprocess.run(["/usr/bin/clang", "-std=c11", "-D_DARWIN_C_SOURCE", "-Wall", "-Wextra", "-Werror",
            "-fsanitize=address,undefined", "-g", "-I", str(CAND), "-I", str(tmp), "-I",
            str(STAGE / SERVICE), str(CAND / "probe.c"), str(STAGE / SERVICE / "display_present_lease.c"),
            "-o", str(binary)], check=True, timeout=12)
        for case in ("contention", "control", "cleanup_timeout"):
            subprocess.run([str(binary), case], check=True, timeout=4)
    check()
    print("SOURCE confirmed: stock cap_lua exit hooks are followed by unconditional lua_close", flush=True)
    return {"observations": 3, "frozen_functions": len(bodies), "sources": SOURCES,
            "launcher_handoff_safe": False, "new_image": False, "device_requests": 0}


if __name__ == "__main__":
    run()
