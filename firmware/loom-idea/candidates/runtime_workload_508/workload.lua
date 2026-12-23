-- Fixed Launcher self-test. The caller is the admitted Launcher owner, not Iris.
-- Use a private virtual clock in this VM: this tests the scheduler, not wall time.
local M = {}

function M.run()
    local timers = require("core.timers")
    local services = require("core.service_runner")
    local resources = require("core.resources")
    local app_timer = require("api.timer")
    local id, now = "loom_idea_fixed_workload", 0
    local ran_once, ran_late, stopped = 0, 0, 0

    if timers.count() ~= 0 or services.exists(id) then return false end
    local registry = assert(resources.new(1))
    local api = assert(app_timer.new(registry))
    local service
    local ok, passed = pcall(function()
        assert(timers.set_clock(function() return now end))
        service = assert(services.start(id, {
            resources = registry,
            on_start = function()
                assert(api.after(10, function() ran_once = ran_once + 1 end))
                assert(api.after(30, function() ran_late = ran_late + 1 end))
            end,
            on_stop = function() stopped = stopped + 1 end,
        }))
        local function tick(at, want)
            now = at
            local count, errors = timers.tick(2)
            assert(count == want and #errors == 0)
        end
        assert(service.state == "RUNNING" and services.status(id) == service)
        tick(9, 0)
        tick(10, 1)
        assert(ran_once == 1 and ran_late == 0 and timers.count() == 1)
        assert(services.stop(id))
        tick(30, 0)
        return ran_once == 1 and ran_late == 0 and stopped == 1
            and service.state == "STOPPED" and not registry:is_active()
            and not services.exists(id) and timers.count() == 0
    end)
    -- Restore state even after a failed assertion; do not expose Lua diagnostics.
    if service and services.status(id) == service then services.stop(id) end
    local released = registry:release_all()
    timers.reset_clock()
    return ok and passed == true and released == true
end

return M
