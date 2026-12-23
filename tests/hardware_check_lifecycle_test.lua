-- Real App, installer, sandbox, foreground runtime and UI Kit; fake board and filesystem.
local id = "org.loom-os.hardware-check"
local version = "1.0.0"
local source = assert(io.open("examples/" .. id .. "/main.lua", "rb"))
local contents = source:read("*a")
source:close()
local json_values = { package = { manifest = { id = id, name = "HW Check", schema = 1,
    api = "0.1", min_loom_os = "0.1.1", version = version, entry = "main.lua" },
    files = {{ path = "main.lua", content = contents }} } }
local packages = "/fixture/loom-os/packages"
local package_file = packages .. "/" .. id .. ".json"
local data = { ["/fixture"] = true, [packages] = true, [package_file] = "package" }
package.loaded.json = {
    encode = function(v)
        local key = tostring(v)
        json_values[key] = v
        return key
    end,
    decode = function(s) return assert(json_values[s], "unexpected JSON input") end,
}
local function descendants(path)
    local found = {}
    for p, v in pairs(data) do
        if p == path or p:sub(1, #path + 1) == path .. "/" then found[p] = v end
    end
    return found
end
package.loaded.storage = {
    get_root_dir = function() return "/fixture" end,
    join_path = function(...) return table.concat({...}, "/") end,
    exists = function(p) return data[p] ~= nil end,
    mkdir = function(p) data[p] = true; return true end,
    read_file = function(p) return assert(type(data[p]) == "string" and data[p]) end,
    write_file = function(p, v) data[p] = v; return true end,
    stat = function(p) if type(data[p]) == "string" then return { type = "file", size = #data[p] } end end,
    listdir = function(p)
        local entries = {}
        for path in pairs(descendants(p)) do
            local name = path:sub(#p + 2)
            if #name > 0 and not name:find("/", 1, true) then entries[#entries + 1] = name end
        end
        return entries
    end,
    rename = function(from, to)
        for p, v in pairs(descendants(from)) do data[to .. p:sub(#from + 1)], data[p] = v, nil end
        return true
    end,
    remove_tree = function(p)
        for path in pairs(descendants(p)) do data[path] = nil end
        return true
    end,
}
local host_loadfile = loadfile
_G.loadfile = function(path, mode, env)
    if path:sub(1, 9) ~= "/fixture/" then return host_loadfile(path, mode, env) end
    return load(assert(data[path]), "@" .. path, mode, env)
end

local clock, next_resource, held, calls = 0, 0, {}, {}
local function begin(kind)
    assert(not held[kind])
    calls[kind] = (calls[kind] or 0) + 1
    held[kind] = true
end
local function finish(kind) assert(held[kind]); held[kind] = nil end
local level, chip_id, volume = 0, 0xA5, 0
package.loaded.gpio = {
    set_direction = function(pin, mode) assert(pin == 11 and mode == "input"); begin("gpio") end,
    get_level = function(pin) assert(pin == 11 and held.gpio); return level end,
    close = function(pin) assert(pin == 11); finish("gpio") end,
    set_level = function() error("diagnostics must not write GPIO") end,
}
local imu = require("boards.mosaico_imu").provider({
    new = function(p)
        assert(p.device == "imu_sensor"); begin("imu")
        return { read = function()
            return { accel = {x=12,y=0,z=15230}, gyro = {x=2,y=3,z=-1} }
        end, close = function() finish("imu") end }
    end,
})
assert(require("boards.mosaico").register_sensors(require("core.sensors"), { imu = imu }))
local net = require("system.net.request")
local response
assert(net.set_adapter({
    start = function(opts)
        assert(opts.method == "GET" and opts.url == "https://fixture.invalid/check" and not opts.body)
        begin("https")
        next_resource = next_resource + 1
        return next_resource
    end,
    poll = function()
        if response then
            local status = response
            response = nil; finish("https")
            return true, { status = status, body = "do not display this body" }
        end
        return false
    end,
    cancel = function() finish("https") end,
}))

local methods = {}
local function widget(parent, props)
    local w = setmetatable({ children = {}, parent = parent, props = props or {}, live = true }, { __index = methods })
    if parent then parent.children[#parent.children + 1] = w end
    return w
end
function methods:set_scroll() return true end
function methods:set_style() return true end
function methods:add_flag() return true end
function methods:clear_flag() return true end
function methods:is_valid() return self.live end
function methods:on(name, fn) assert(name == "clicked"); self.activate = fn; return true end
function methods:clean() for _, item in ipairs(self.children) do if item.live then item:delete() end end end
function methods:delete() assert(self.live); self:clean(); self.live = false end
local layer = widget()
local function find(w, text)
    if not w.live then return end
    if w.props.text == text then return w end
    for _, child in ipairs(w.children) do
        local found = find(child, text)
        if found then return found end
    end
end
local runtime = require("core.app_runtime")
local timers = require("core.timers")
assert(timers.set_clock(function() return clock end))
local function see(text) assert(find(layer, text), "missing visible text: " .. text) end
local function tap(text)
    local obj = assert(find(layer, text), "missing tap target: " .. text)
    while obj and not obj.activate do obj = obj.parent end
    assert(obj, "not clickable: " .. text).activate()
    clock = clock + 20
    local _, failures = timers.tick()
    assert(#failures == 0)
end
local function check(label, action, status, detail)
    tap(label)
    tap(action)
    see(status)
    if detail then see(detail) end
    tap("Back")
end
assert(runtime.configure({ ui_state = {lvgl = {container = widget, label = widget, button = widget},
    app_layer = layer, app_width = 480, app_height = 432}, hardware = {
    expansion_gpio = {5, 10, 11}, i2c_port = 1,
    audio = { open_input = function(fmt)
        begin("mic")
        return { info = function() return fmt end, read = function(_, bytes)
            assert(bytes == 1280 and held.mic)
            return string.char(volume, 0):rep(640)
        end, close = function() finish("mic"); return true end }
    end },
    i2c = { new = function(port, sda, scl, freq)
        assert(port == 1 and sda == 5 and scl == 10 and freq == 100000); begin("i2c")
        return { device = function(_, addr)
            assert(addr == 0x40)
            return {read = function(_, n, reg)
                assert(n == 1 and reg == 0); return string.char(chip_id)
            end, close = function() end}
        end, close = function() finish("i2c") end }
    end },
} }))
local apps = require("core.apps")
assert(apps.scan())
local control = require("core.control_modules")
local nav = require("core.navigation")
assert(nav.set_handler(function(a)
    if a.type == "open" then return runtime.launch(a.app_id, a.args) end
    assert(a.type == "home")
    return runtime.stop(a.type)
end))
local installed = assert(control.dispatch("apps", "install", {app_id=id}))
assert(installed.app_id == id and installed.pending and runtime.current() == nil and next(calls) == nil)
local releases = "/fixture/loom-os/apps/" .. id
assert(data[releases .. "/releases/" .. version .. "/main.lua"] == contents)
local function open(args)
    assert(control.dispatch("apps", "open", {app_id=id, args=args}).accepted)
    assert(nav.process_next())
    assert(apps.get(id).pending_version == nil and runtime.current().id == id)
end

open()
assert(next(calls) == nil)
see("HW Check")
check("LVGL", "Run check", "PASS", "Touch action reached Loom.")
check("IMU", "Run check", "PASS", "A 12/0/15230")
check("Microphone", "Read 40 ms", "CHECK", "No signal in sample.")
assert(held.mic == nil)
tap("Next")
check("HTTPS", "Run check", "SKIP")
check("GPIO input", "Run check", "SKIP")
check("External I2C", "Run check", "SKIP")
assert(not calls.https and not calls.gpio and not calls.i2c)
tap("Loom Home")
assert(nav.process_next() and runtime.current() == nil)

open({ https_url="https://fixture.invalid/check", gpio_pin=11,
    i2c={sda=5,scl=10,address=0x40,reg=0,expected=0xA5} })
assert(not calls.https and not calls.gpio and not calls.i2c and calls.mic == 1)
volume = 21
check("Microphone", "Read 40 ms", "PASS", "640 frames, peak 21")
tap("Next")
check("GPIO input", "Run check", "CHECK", "Observed LOW.")
level = 1
check("GPIO input", "Run check", "PASS", "Observed LOW and HIGH.")
check("External I2C", "Run check", "PASS", "Read 0xA5, expected 0xA5")
chip_id = 0xA6
check("External I2C", "Run check", "FAIL", "Read 0xA6, expected 0xA5")
tap("HTTPS")
tap("Run check")
see("WAIT")
response = 204
net.poll()
see("PASS")
see("HTTPS 204")
assert(not find(layer, "do not display this body"))
tap("Run check")
see("WAIT")
assert(held.https)

local removed = assert(control.dispatch("apps", "uninstall", {app_id=id}))
assert(removed.removed and removed.running == false and runtime.current() == nil)
assert(apps.get(id) == nil and next(held) == nil and next(descendants(releases)) == nil)
assert(data[package_file] == "package" and not find(layer, "WAIT") and not find(layer, "HW Check"))
net.poll()
assert(not find(layer, "HTTPS 204"))
print("hardware_check_lifecycle_test: PASS (install, six checks, close, uninstall)")
