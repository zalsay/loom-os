-- An independent Loom App. Its launch count lives in App-private storage.
return {
    on_create = function(ctx)
        local previous, err = ctx.storage.read_text("visits.txt")
        assert(previous or err.code == "E_NOT_FOUND")
        local visits = (tonumber(previous) or 0) + 1
        assert(ctx.storage.write_text("visits.txt", tostring(visits)))
        ctx.ui.kit().show {
            title = "Hello", badge = "APP",
            card = {title = "Hello Loom OS", detail = "Opened " .. visits .. (visits == 1 and " time" or " times"),
                note = "Saved on this device."},
            actions = {{label = "Back to Loom", primary = true, onPress = ctx.nav.home}},
        }
    end,
}
