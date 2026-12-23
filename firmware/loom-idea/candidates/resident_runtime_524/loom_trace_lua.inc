/* Read only an existing string (no coercion or traceback allocation). A Lua
 * error can imitate a source prefix: this is a location hint, not proof. */
#include "loom_launcher_trace.h"
static void loom_trace_lua(lua_State *vm, uint64_t job, enum loom_trace_stage point, int status)
{
    if (job != 1) return;
    const int top = lua_gettop(vm);
    loom_trace_t sample = {.stage = point, .lua_status = status, .top = top,
                           .type = top ? lua_type(vm, -1) : LUA_TNONE};
    if (sample.type == LUA_TSTRING) {
        static const char *const prefixes[] = {
#include "loom_trace_modules.inc"
        };
        size_t len;
        const char *s = lua_tolstring(vm, -1, &len);
        for (size_t i = 0; i < sizeof(prefixes)/sizeof(prefixes[0]); ++i) {
            size_t n = strlen(prefixes[i]);
            if (len <= n || memcmp(s, prefixes[i], n)) continue;
            uint32_t line = 0;
            while (n < len && s[n] >= '0' && s[n] <= '9' && line <= 6553)
                line = line * 10 + (unsigned)(s[n++] - '0');
            if (n < len && s[n] == ':' && line && line <= 65535) {
                sample.module = (uint32_t)i + 1;
                sample.line = line;
            }
            break;
        }
    }
    loom_trace_record(job, sample);
}
