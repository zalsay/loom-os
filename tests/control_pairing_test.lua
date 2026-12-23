package.path = "./?.lua;./?/init.lua;" .. package.path

local files, json_values, json_id = {}, {}, 0
local write_failure, rename_failure

package.preload.storage = function()
    return {
        join_path = function(parent, child) return parent .. "/" .. child end,
        get_root_dir = function() return "/pairing-test-root" end,
        exists = function(path) return files[path] ~= nil end,
        mkdir = function(path) files[path] = files[path] or "<directory>"; return true end,
        read_file = function(path) return files[path] end,
        remove = function(path) files[path] = nil; return true end,
        write_file = function(path, body)
            if write_failure then files[path] = "partial"; return nil end
            files[path] = body
            return true
        end,
        rename = function(old_path, new_path)
            if rename_failure then return nil end
            assert(files[old_path] ~= nil)
            files[new_path], files[old_path] = files[old_path], nil
            return true
        end,
    }
end

package.preload.json = function()
    return {
        encode = function(value)
            json_id = json_id + 1
            local key = "@pairing-json:" .. json_id
            json_values[key] = value
            return key
        end,
        decode = function(text) return assert(json_values[text], "invalid JSON fixture") end,
    }
end
local json = require("json")

local root = "/pairing-test-root"
local config_path = root .. "/loom-os-runtime/control.json"
local temp_path = config_path .. ".tmp"
local clock = 100
local random_queue = {}
local function queue_random(bytes) random_queue[#random_queue + 1] = bytes end
local function random_bytes(n)
    local bytes = table.remove(random_queue, 1)
    assert(bytes and #bytes == n, "unexpected secure random request")
    return bytes
end

local pairing = require("core.control_pairing")
local ok, err = pairing.configure({
    data_root = root,
    random_bytes = random_bytes,
    millis = function() return clock end,
})
assert(ok and err == nil)
assert(pairing.configure({ data_root = "/wrong-root", random_bytes = random_bytes }) == nil)
assert(pairing.configure({ data_root = root, random_bytes = random_bytes,
    millis = function() return clock end }))

-- First pairing enables the local control endpoint without persisting the code.
queue_random("\0\7")
local started = assert(pairing.begin())
assert(started.code == "0007" and started.expires_in_ms == 120000 and started.attempts_left == 5)
local duplicate_start = assert(pairing.begin())
assert(duplicate_start.code == started.code and #random_queue == 0)
assert(files[config_path] and files[temp_path] == nil)
local initial = assert(json_values[files[config_path]])
assert(initial.schema == 1 and initial.enabled == true and initial.token == nil and initial.epoch == 0)
assert(not files[config_path]:find(started.code, 1, true))
local status = assert(pairing.status())
assert(status.active and not status.paired and status.remaining_ms == 120000 and status.attempts_left == 5)
for key in pairs(status) do
    assert(key == "paired" or key == "active" or key == "remaining_ms" or
        key == "attempts_left" or key == "available")
end

-- Invalid formats and wrong guesses share the same five-attempt global budget.
assert(pairing.finish("7") == nil)
assert(pairing.status().attempts_left == 4)
assert(pairing.finish("9999") == nil)
assert(pairing.status().attempts_left == 3)
assert(pairing.finish("9999") == nil)
assert(pairing.finish("9999") == nil)
assert(pairing.finish("9999") == nil)
assert(pairing.status().active == false)
assert(pairing.finish("0007") == nil)

-- Expiration consumes the code.
clock = clock + 1
queue_random("\0\0")
local expiring = assert(pairing.begin())
clock = clock + 120000
local expired, expired_err = pairing.finish(expiring.code)
assert(expired == nil and expired_err.code == "E_TIMEOUT")
assert(pairing.status().active == false)

-- Token generation rejects byte values outside the largest multiple of 62,
-- then uniformly maps each accepted byte into the case-sensitive alphabet.
-- Successful exchange persists four characters and consumes the code once.
clock = clock + 1
queue_random("\0\9")
local successful = assert(pairing.begin())
queue_random(string.char(248, 0, 0, 0)) -- 248 is rejected rather than biased modulo 62.
queue_random(string.char(0, 26, 52, 61))
assert(pairing.finish(successful.code) == true)
local first_token = assert(pairing.credential())
assert(first_token == "Aa09" and #first_token == 4)
local authenticated, first_epoch = pairing.authenticate(first_token)
assert(authenticated == true and first_epoch == 1)
assert(pairing.authenticate("aA09") == false) -- Token comparison is case-sensitive.
assert(pairing.authenticate("AAA") == false and pairing.authenticate("AA!A") == false)
assert(pairing.authenticate(string.rep("0", 64)) == false) -- Legacy token is never accepted.
assert(pairing.finish(successful.code) == nil)
assert(not files[config_path]:find(successful.code, 1, true))
assert(not files[config_path]:find(first_token, 1, true))
local persisted = json_values[files[config_path]]
assert(persisted.schema == 1 and persisted.enabled == true and persisted.token == first_token and persisted.epoch == 1)

-- Starting re-pairing leaves the old credential active; collision retries are bounded.
clock = clock + 1
queue_random("\0\10")
local replacing = assert(pairing.begin())
assert(pairing.credential() == first_token and pairing.authenticate(first_token))
queue_random(string.char(0, 26, 52, 61)) -- Same candidate is rejected.
queue_random(string.char(247, 0, 0, 0)) -- 247 maps to the final alphabet character, '9'.
assert(pairing.finish(replacing.code) == true)
local replacement = assert(pairing.credential())
assert(replacement == "9AAA" and replacement ~= first_token)
assert(pairing.epoch() == 2)
assert(not pairing.authenticate(first_token) and pairing.authenticate(replacement))

clock = clock + 1
queue_random("\0\13")
local exhausted_collision = assert(pairing.begin())
for _ = 1, 16 do queue_random(string.char(247, 0, 0, 0)) end
local collision_result, collision_err = pairing.finish(exhausted_collision.code)
assert(collision_result == nil and collision_err.code == "E_IO")
assert(not pairing.status().active and pairing.credential() == replacement)

-- A failed atomic commit consumes its code; the prior token remains authoritative.
clock = clock + 1
queue_random("\0\11")
local failed_commit = assert(pairing.begin())
queue_random(string.rep("\1", 4))
rename_failure = true
local committed, commit_err = pairing.finish(failed_commit.code)
assert(committed == nil and commit_err.code == "E_IO")
rename_failure = nil
assert(files[temp_path] == nil)
assert(pairing.finish(failed_commit.code) == nil)
assert(pairing.credential() == replacement)

-- Revoke atomically disables authentication and removes the persisted credential.
assert(pairing.revoke() == true)
assert(pairing.credential() == nil)
assert(pairing.authenticate(replacement) == false)
local revoked = json_values[files[config_path]]
assert(revoked.schema == 1 and revoked.enabled == false and revoked.token == nil and revoked.epoch == 3)

-- Write failures also consume the code, preventing retries with the same PIN.
clock = clock + 1
queue_random("\0\12")
local failed_write_start = assert(pairing.begin())
queue_random(string.rep("\2", 4))
write_failure = true
local written, write_err = pairing.finish(failed_write_start.code)
assert(written == nil and write_err.code == "E_IO")
write_failure = nil
assert(files[temp_path] == nil)
assert(pairing.finish(failed_write_start.code) == nil)

-- Exercise the owning Runtime's pair queue contract: the code crosses into the
-- main Lua state, while only an acknowledgement (never the token) crosses back.
package.preload.loom_security = function() return { random_bytes = random_bytes } end
package.loaded.loom_security = { random_bytes = random_bytes }
package.preload.system = function()
    return { millis = function() clock = clock + 1; return clock end }
end
local queues, started_args = {}, nil
package.preload.thread = function()
    local sync = {}
    function sync.queue_create(name) assert(not queues[name]); queues[name] = {}; return true end
    function sync.queue_send(name, body)
        if not queues[name] then return nil end
        queues[name][#queues[name] + 1] = body
        return true
    end
    function sync.queue_recv(name)
        local q = queues[name]
        if not q or #q == 0 then return nil end
        return table.remove(q, 1)
    end
    function sync.queue_delete(name) queues[name] = nil; return true end
    return {
        sync = sync,
        start = function(_, args)
            started_args = args
            sync.queue_send(args.response_queue, json.encode({ kind = "ready" }))
            return true
        end,
        stop = function() return true end,
    }
end
local http_control = require("core.http_control")
assert(http_control.configure({ paths = { data_root = root }, release_root = "/release",
    dispatch = function() return { ok = true } end }))
queue_random("\0\21")
local pairing_ui = assert(http_control.begin_pairing())
assert(started_args and pairing_ui.code == "0021")
queue_random(string.rep("\3", 4))
assert(require("thread").sync.queue_send(started_args.request_queue,
    json.encode({ kind = "pair", id = "p1", code = pairing_ui.code })))
assert(http_control.poll() == 1)
local pair_ack = json_values[require("thread").sync.queue_recv(started_args.response_queue)]
assert(pair_ack.id == "p1" and pair_ack.response.ok and pair_ack.response.result.accepted)
local runtime_token = assert(pairing.credential())
assert(runtime_token == "DDDD")
assert(pairing.epoch() == 4)
assert(pair_ack.response.result.token == nil)
assert(pairing.authenticate(runtime_token))

queue_random("\0\22")
local replacement_ui = assert(http_control.begin_pairing())
assert(replacement_ui.code == "0022" and pairing.authenticate(runtime_token))
queue_random(string.rep("\4", 4))
assert(require("thread").sync.queue_send(started_args.request_queue,
    json.encode({ kind = "pair", id = "p2", code = replacement_ui.code })))
assert(http_control.poll() == 1)
local replacement_ack = json_values[require("thread").sync.queue_recv(started_args.response_queue)]
assert(replacement_ack.response.ok and replacement_ack.response.result.token == nil)
local new_runtime_token = assert(pairing.credential())
assert(new_runtime_token == "EEEE")
assert(pairing.epoch() == 5)
assert(not pairing.authenticate(runtime_token) and pairing.authenticate(new_runtime_token))
assert(http_control.revoke_pairing())
assert(not pairing.authenticate(new_runtime_token))
assert(http_control.stop())

-- A legacy 64-hex config is disabled in memory, but can be replaced locally.
files[config_path] = json.encode({ schema = 1, enabled = true,
    token = string.rep("a", 64), epoch = 7 })
assert(pairing.credential() == nil and pairing.authenticate(string.rep("a", 64)) == false)
assert(pairing.epoch() == nil)
assert(http_control.start() == true and not http_control.status().enabled)
queue_random("\0\41")
local legacy_pairing = assert(http_control.begin_pairing())
assert(legacy_pairing.code == "0041" and http_control.status().enabled)
queue_random(string.rep("\5", 4))
assert(require("thread").sync.queue_send(started_args.request_queue,
    json.encode({ kind = "pair", id = "p3", code = legacy_pairing.code })))
assert(http_control.poll() == 1)
local legacy_ack = json_values[require("thread").sync.queue_recv(started_args.response_queue)]
assert(legacy_ack.response.ok and legacy_ack.response.result.accepted)
assert(pairing.credential() == "FFFF" and pairing.epoch() == 8)
assert(http_control.stop())

-- No platform security RNG means fail-closed; no math.random fallback exists.
package.loaded.loom_security = nil
package.preload.loom_security = function() error("security RNG unavailable") end
package.loaded["core.control_pairing"] = nil
local no_rng = require("core.control_pairing")
assert(no_rng.configure({ data_root = root, millis = function() return clock end }))
local unavailable, unavailable_err = no_rng.begin()
assert(unavailable == nil and unavailable_err.code == "E_UNSUPPORTED")
assert(no_rng.status().available == false)

print("control_pairing_test: PASS")
