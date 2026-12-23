"""Only the IDEA owner logo shifts; the shared dynamic status retains its alignment."""
TITLE_PX = 24
PREVIOUS_PX = 8


def replace(raw, old, new):
    old = old.encode()
    if raw.count(old) != 1:
        raise ValueError("566 title layout proof anchor changed: " + old[:70].decode())
    return raw.replace(old, new.encode(), 1)


def entry(raw):
    return replace(raw, '    system_bar_background = not owner,',
                   '    system_bar_background = not owner,\n'
                   f'    loom_home_title_x = owner and {TITLE_PX} or nil,')


def runtime(raw):
    raw = replace(raw, '''        text = "Loom OS",
        align = "left_mid",
        x = 8,''', '''        text = "Loom OS",
        align = "left_mid",
        x = options.loom_home_title_x or 8,''')
    raw = replace(raw, '        title = title,', '        title = title,\n'
                  '        loom_home_title_x = options.loom_home_title_x,')
    return replace(raw, '''        state.title:set_text(text or "Loom OS")''', '''        local new_title = text or "Loom OS"
        if state.loom_home_title_x then
            state.title:set_pos(new_title == "Loom OS" and state.loom_home_title_x or 8, 0)
        end
        state.title:set_text(new_title)''')
