"""Keep a direct Install action when the user returns from a Lua App."""

def edit(raw,before,after):
    before,after=before.encode(),after.encode()
    if raw.count(before)!=1:
        raise ValueError("baseline layout is no longer the reviewed one")
    return raw.replace(before,after,1)


def launcher(raw):
    return edit(raw, '''            actions[2] = action("Manage", function()
''', '''            -- Keep Install discoverable in the right-hand slot. Manage
            -- remains available and does not change any App or package data.
            actions[3] = actions[2]
            actions[2] = action("Manage", function()
''')


def kit(raw):
    return edit(raw, '''            assert(#actions <= 2, "footer supports up to two actions")
            local w = #actions == 2 and math.floor((g.width - t.gap) / 2) or g.width''',
        '''            local count = #actions
            assert(count <= 3, "footer supports up to three actions")
            local w = count > 1 and math.floor((g.width - (count - 1) * t.gap) / count) or g.width''')
