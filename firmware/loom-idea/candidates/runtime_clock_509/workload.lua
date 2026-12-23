-- One fixed task driven by samples from the Launcher owner's monotonic clock.
local M = {}
local FIRST, CANCELLED, LIMIT, MAX_STEPS = 120, 360, 750, 128
local active = false

function M.begin(clock)
    local timers = require("core.timers")
    local services = require("core.service_runner")
    local resources = require("core.resources")
    local app_timer = require("api.timer")
    local id = "loom_idea_clock_workload"
    if active or timers.count() ~= 0 or services.exists(id) then return nil end

    local function sample()
        local value = clock()
        assert(math.type(value) == "integer" and value >= 0 and value <= math.maxinteger - LIMIT)
        return value
    end

    local now = sample()
    local first, cancelled, deadline = now + FIRST, now + CANCELLED, now + LIMIT
    local registry = assert(resources.new(1))
    local api = assert(app_timer.new(registry))
    local service, done
    local fired, late, stopped, steps = 0, 0, 0, 0

    local function finish(passed)
        if done ~= nil then return done end
        if service and services.status(id) == service then services.stop(id) end
        local released = registry:release_all()
        timers.reset_clock()
        active = false
        done = passed and released == true and fired == 1 and late == 0 and stopped == 1
            and service ~= nil and service.state == "STOPPED" and not registry:is_active()
            and not services.exists(id) and timers.count() == 0
        return done
    end

    active = true
    local ok = pcall(function()
        assert(timers.set_clock(function() return now end))
        service = assert(services.start(id, {
            resources = registry,
            on_start = function()
                assert(api.after(FIRST, function() fired = fired + 1 end))
                assert(api.after(CANCELLED, function() late = late + 1 end))
            end,
            on_stop = function() stopped = stopped + 1 end,
        }))
        assert(service.state == "RUNNING" and timers.count() == 2)
    end)
    if not ok then finish(false); return nil end

    return {
        cancel = function() return finish(false) end,
        step = function()
            if done ~= nil then return done end
            local success, result = pcall(function()
                local next_sample = sample()
                steps = steps + 1
                assert(next_sample >= now and next_sample < deadline and steps <= MAX_STEPS)
                now = next_sample
                if fired == 0 then
                    -- A late event-loop iteration that crossed both deadlines
                    -- cannot prove cancellation; stop without running either.
                    assert(now < cancelled)
                    local count, errors = timers.tick(2)
                    local want = now < first and 0 or 1
                    assert(count == want and #errors == 0 and fired == want and late == 0)
                    if fired == 1 then
                        assert(timers.count() == 1 and services.stop(id))
                        assert(not registry:is_active() and timers.count() == 0)
                    end
                elseif now >= cancelled then
                    local count, errors = timers.tick(2)
                    assert(count == 0 and #errors == 0)
                    return true
                end
            end)
            if not success then return finish(false) end
            if result == true then return finish(true) end
            return nil
        end,
    }
end

return M
