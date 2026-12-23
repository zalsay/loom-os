-- Isolated browser regression for a newly built simulator. No hardware/data.
local lvgl = require('lvgl')
for i = 1, 25 do
    assert(lvgl.init({ buffer_lines = 10, tick_ms = 5, task_period_ms = 10 }))
    local screen = lvgl.create_screen()
    screen:set_style({ bg_color = '#10283a' })
    lvgl.label(screen, {
        text = 'LIFECYCLE ' .. i .. '/25', align = 'center',
        text_color = '#ffffff',
    })
    screen:load()
    lvgl.process_events(20)
    assert(lvgl.deinit())
    assert(lvgl.deinit())
    print('LIFECYCLE_BROWSER_CYCLE ' .. i .. '/25 deinit=true')
end
print('LIFECYCLE_BROWSER_REPEAT_PASS 25/25; application-only')
