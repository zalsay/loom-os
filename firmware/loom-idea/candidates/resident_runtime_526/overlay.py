"""526: narrow heap change over 524 r2, with a compatible diagnostic extension."""
from pathlib import Path
from importlib.util import module_from_spec, spec_from_file_location

CAND = Path(__file__).resolve().parent
PREVIOUS = CAND.with_name("resident_runtime_524")
spec = spec_from_file_location("resident_524", PREVIOUS / "overlay.py")
prior = module_from_spec(spec)
spec.loader.exec_module(prior)
PROJECT, ROOT, load = prior.PROJECT, prior.ROOT, prior.load
PARENT = prior.PARENT
RUNNER, MAIN, PLATFORM = prior.RUNNER, prior.MAIN, prior.PLATFORM
modules = prior.modules


def patches():
    base, stock, files = prior.patches()
    files["main/loom_launcher_heap.inc"] = (CAND / "loom_launcher_heap.inc").read_bytes()

    def patch(path, old, new):
        raw = files[path]
        a, b = old.encode(), new.encode()
        if raw.count(a) != 1:
            raise ValueError(f"missing or ambiguous 524 r2 anchor in {path}: {old}")
        files[path] = raw.replace(a, b, 1)

    patch(RUNNER, '#include "loom_trace_lua.inc"', '#include "loom_launcher_heap.inc"\n#include "loom_trace_lua.inc"')
    patch(RUNNER, "lua_State *vm = luaL_newstate();", "lua_State *vm = loom_launcher_bootstrap();")
    patch(RUNNER, "LOOM_TRACE(job, TRACE_NO_VM, 0);", "loom_launcher_trace_no_vm(job);")
    patch("main/loom_trace_lua.inc", "    loom_trace_record(job, sample);",
          "    if (status == LUA_ERRMEM) loom_launcher_heap_sample(&sample);\n    loom_trace_record(job, sample);")
    patch("main/loom_launcher_trace.h", "#include <stdint.h>", "#include <stdbool.h>\n#include <stdint.h>")
    patch("main/loom_launcher_trace.h", "    uint32_t module, line;",
          "    uint32_t module, line;\n    bool has_heap;\n"
          "    uint32_t failed_bytes, internal_free, internal_largest, psram_free, psram_largest;")
    trace = "main/loom_launcher_trace.inc"
    patch(trace, "enum { LOOM_TRACE_SELECTOR = 3, LOOM_TRACE_BYTES = 36 };",
          "enum { LOOM_TRACE_SELECTOR = 3, LOOM_TRACE_BYTES = 36,\n"
          "       LOOM_HEAP_SELECTOR = 4, LOOM_HEAP_BYTES = 56 };\n"
          '_Static_assert(LOOM_HEAP_SELECTOR != (int)LOOM_DIAG_DETAIL_SELECTOR, "selector collision");')
    patch(trace, "r->payload[0] == LOOM_TRACE_SELECTOR;",
          "(r->payload[0] == LOOM_TRACE_SELECTOR || r->payload[0] == LOOM_HEAP_SELECTOR);")
    patch(trace, "    if (capacity < LOOM_TRACE_BYTES) return ESP_ERR_INVALID_SIZE;",
          "    const bool extended = r->payload[0] == LOOM_HEAP_SELECTOR;\n"
          "    const size_t wire_bytes = extended ? LOOM_HEAP_BYTES : LOOM_TRACE_BYTES;\n"
          "    if (capacity < wire_bytes) return ESP_ERR_INVALID_SIZE;")
    patch(trace, "    out[0] = 1;", "    out[0] = extended ? 2 : 1;")
    patch(trace, "    out[2] = out[3] = 0;", "    out[2] = extended && t.has_heap;\n    out[3] = 0;")
    patch(trace, "    *size = LOOM_TRACE_BYTES;",
          """    if (extended) {
        trace_put(out + 36, t.failed_bytes, 4);
        trace_put(out + 40, t.internal_free, 4);
        trace_put(out + 44, t.internal_largest, 4);
        trace_put(out + 48, t.psram_free, 4);
        trace_put(out + 52, t.psram_largest, 4);
    }
    *size = wire_bytes;""")
    return base, stock, files
