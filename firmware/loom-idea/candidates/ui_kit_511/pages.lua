-- Page content and navigation only. Widget creation belongs to api.ui.
local function pages(view, nav, demo, exit, display)
    local back = {label = "Back to Loom", onPress = nav.back}

    local function home()
        view.show {
            title = "Loom", badge = "IDEA",
            card = {
                title = "Local Demo", detail = "Runtime self-test",
                action = {label = "Run self-test", primary = true,
                          onPress = function() nav.open(demo) end},
            },
            actions = {
                {label = "Settings", onPress = nav.settings},
                {label = "Exit to IDEA", onPress = function() nav.open(exit) end},
            },
        }
    end

    local function settings()
        view.show {
            title = "Settings", badge = "IDEA",
            rows = {
                {label = "Display", value = display},
                {label = "Page motion", enabled = view.motion(), onChange = view.motion},
                {label = "About Loom", onPress = function()
                    view.dialog {
                        title = "Loom", detail = "IDEA 511  /  UI Kit",
                        note = "Motion resets on exit.",
                    }
                end},
            },
            actions = {back},
        }
    end

    local function result(passed)
        local card
        if passed == nil then
            card = {title = "Running", tone = "accent",
                    detail = "Checking the timer", note = "and service cleanup."}
        elseif passed then
            card = {title = "Passed", tone = "positive",
                    detail = "Timer fired.", note = "Service stopped."}
        else
            card = {title = "Failed", tone = "negative",
                    detail = "Self-test did not finish.", note = "No pass was recorded."}
        end
        view.show {
            title = "Local Demo", badge = "IDEA", card = card,
            actions = passed ~= nil and {back} or nil,
        }
    end

    return {home = home, demo = result, settings = settings}
end
