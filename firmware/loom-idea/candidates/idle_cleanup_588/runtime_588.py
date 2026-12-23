"""Apply the same focused Loom Lua edits to current source and sealed baseline assets."""
from hashlib import sha256

CHANGED = ("main.lua", "core/apps.lua", "core/timers.lua", "core/notifications.lua",
           "ui/notification_center.lua")


def once(body, old, new):
    if body.count(old) != 1:
        raise ValueError(f"expected one unchanged patch anchor: {old!r}")
    return body.replace(old, new, 1)


def edits_for(name):
    changes = {
        "main.lua": [
            ('local paths_mod = require("core.paths")\n', ''),
            ('''local paths, err = paths_mod.resolve()
assert(paths, err and err.message or "failed to resolve Loom OS paths")
assert(paths_mod.ensure_layout(paths))
assert(autostart.configure({ data_root = paths.data_root }))
local debug_ok, debug_err = remote_debug.configure(paths)
if not debug_ok then print("Loom OS remote debug disabled:", debug_err) end
remote_debug.write("INFO", "runtime", "boot", boot_context.version or "unknown")

local scan, scan_err = apps.scan()
assert(scan, scan_err and scan_err.message or "App scan failed")''',
             '''local scan, scan_err = apps.scan(nil, function(paths)
    assert(autostart.configure({ data_root = paths.data_root }))
    local debug_ok, debug_err = remote_debug.configure(paths)
    if not debug_ok then print("Loom OS remote debug disabled:", debug_err) end
    remote_debug.write("INFO", "runtime", "boot", boot_context.version or "unknown")
end)
assert(scan, scan_err and scan_err.message or "App scan failed")
local paths = scan.paths'''),
            ('launcher.show(ui, apps.list(), nav, apps, owner and exit_to_idea, voice',
             'launcher.show(ui, nil, nav, apps, owner and exit_to_idea, voice'),
            ('local _, timer_failures = timers.tick()',
             'local _, timer_failures = timers.tick(nil, true)'),
        ],
        "core/apps.lua": [
            ('function M.scan(options)', 'function M.scan(options, on_layout_ready)'),
            ('''    local entries
    entries, err = listdir(paths.apps)''', '''    -- Boot services need the initialized directories before discovery. Later
    -- independent scans repeat layout validation and do not run boot services.
    if on_layout_ready then on_layout_ready(paths) end

    local entries
    entries, err = listdir(paths.apps)'''),
        ],
        "core/timers.lua": [
            ('function M.tick(max_callbacks)', 'function M.tick(max_callbacks, omit_empty_failures)'),
            ('''    local due = {}
    for id, timer in pairs(timers) do
        if not timer.cancelled and timer.due_at <= now then
            due[#due + 1] = id
        end
    end

    table.sort(due, function(a, b)
        local ta, tb = timers[a], timers[b]
        if not ta then return false end
        if not tb then return true end
        if ta.due_at == tb.due_at then return a < b end
        return ta.due_at < tb.due_at
    end)

    local ran = 0
    local failures = {}''', '''    local due
    for id, timer in pairs(timers) do
        if not timer.cancelled and timer.due_at <= now then
            if not due then due = {} end
            due[#due + 1] = id
        end
    end

    -- Keep the default API's fresh empty result for existing callers. The
    -- event loop opts out; it handles nil and still receives every error.
    local failures = not omit_empty_failures and {} or nil
    if not due then return 0, failures end
    if #due > 1 then
        table.sort(due, function(a, b)
            local ta, tb = timers[a], timers[b]
            if not ta then return false end
            if not tb then return true end
            if ta.due_at == tb.due_at then return a < b end
            return ta.due_at < tb.due_at
        end)
    end

    local ran = 0'''),
            ('''            if not ok then
                failures[#failures + 1]''', '''            if not ok then
                if not failures then failures = {} end
                failures[#failures + 1]'''),
        ],
        "core/notifications.lua": [
            ('''function M.drain_actions(limit)
    local out = {}''', '''function M.drain_actions(limit, omit_empty)
    if omit_empty and #actions == 0 then return nil end
    local out = {}'''),
        ],
        "ui/notification_center.lua": [
            ('''    for _, action in ipairs(notifications.drain_actions()) do''', '''    local actions = notifications.drain_actions(nil, true)
    if not actions then return end
    for _, action in ipairs(actions) do'''),
        ],
    }
    return changes[name]


def edit(name, raw):
    body = raw.decode("utf-8")
    for old, new in edits_for(name):
        body = once(body, old, new)
    return body.encode()


def patch_files(folder, pack, sealed):
    """Bind exact 587 inputs and the five patched digests before staging."""
    pins = {name: (n, d) for name, n, d in pack.PINS}
    if len(pins) != len(pack.PINS) or set(pins) != set(sealed):
        raise ValueError("SYSTEM module set changed")
    for name, old in sealed.items():
        path = folder / name
        if path.is_symlink() or path.read_bytes() != old:
            raise ValueError("staged input differs from sealed 587: " + name)
        if pins[name] != (len(old), sha256(old).hexdigest()):
            raise ValueError("incorrect staged input digest: " + name)
    patched = {n: edit(n, sealed[n]) for n in CHANGED}
    for name, raw in patched.items():
        (folder / name).write_bytes(raw)
    pack.PINS = tuple((name, len(patched[name]), sha256(patched[name]).hexdigest()) if name in patched
                      else (name, n, d) for name, n, d in pack.PINS)
