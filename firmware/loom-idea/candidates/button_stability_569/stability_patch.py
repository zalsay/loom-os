"""Remove geometry changes from shared Loom kit clicks, without changing scroll."""
from pathlib import Path

CAND = Path(__file__).resolve().parent
STABLE = "loom_stationary_press_569.inc"
NATIVE_PIN = "22e77e62fd754d18352afa5a941efb069984703a78f8f040a30cf62f28abbadb"
WIDGET = "lua_lvgl_core_widgets.c"


def patch(raw, old, new):
    old = old.encode()
    if raw.count(old) != 1:
        raise ValueError("unexpected 568 anchor: " + old[:82].decode())
    return raw.replace(old, new.encode(), 1)


def ui_kit(raw):
    raw = patch(raw, "target = 56, footer = 68, travel = 8, duration = 120,",
                "target = 56, footer = 68, body_bottom_inset = 8, fade_start = 214, duration = 120,")
    raw = patch(raw, "local page, modal, pending, slide",
                "local page, modal, pending, fade")
    raw = patch(raw, 'text = spec.label, x = x, y = y, w = w, h = h, loom_font_px = t.body,',
                'text = spec.label, x = x, y = y, w = w, h = h, loom_font_px = t.body,\n'
                '            loom_stationary_press = true,')
    raw = patch(raw, '''        local offset = old and motion and t.travel or 0
        local nextPage = stage(function(layer)
            body = box(layer, 0, offset, g.w, g.h - t.travel, t.bg, 0, 0)''',
                '''        local animate = old and motion
        local nextPage = stage(function(layer)
            body = box(layer, 0, 0, g.w, g.h - t.body_bottom_inset, t.bg, 0, 0)
            if animate then assert(body:set_style({opa = t.fade_start})) end''')
    raw = patch(raw, '''        page, pending, slide = nextPage, nil, nil
        if old then old:delete() end
        if offset > 0 then
            slide = {body = body, elapsed = 0}''',
                '''        page, pending, fade = nextPage, nil, nil
        if old then old:delete() end
        if animate then
            fade = {body = body, elapsed = 0}''')
    raw = patch(raw, '''            if not motion and slide then
                assert(slide.body:set_pos(0, 0))
                slide = nil
            end''',
                '''            if not motion and fade then
                assert(fade.body:set_style({opa = 255}))
                fade = nil
            end''')
    raw = patch(raw, '''        if slide then
            slide.elapsed = math.min(t.duration, slide.elapsed + ms)
            local remaining = 1 - slide.elapsed / t.duration
            assert(slide.body:set_pos(0, math.floor(t.travel * remaining * remaining + 0.5)))
            if slide.elapsed == t.duration then slide = nil end
        end''',
                '''        if fade then
            fade.elapsed = math.min(t.duration, fade.elapsed + ms)
            local opacity = t.fade_start + math.floor((255 - t.fade_start) * fade.elapsed / t.duration + 0.5)
            assert(fade.body:set_style({opa = opacity}))
            if fade.elapsed == t.duration then fade = nil end
        end''')
    return patch(raw, "        return slide ~= nil or pending ~= nil",
                 "        return fade ~= nil or pending ~= nil")


def widget(raw):
    raw = patch(raw, '#include "lua_lvgl_private.h"',
                f'#include "lua_lvgl_private.h"\n#include "{STABLE}"')
    raw = patch(raw, "    lua_lvgl_parse_opts(L, 2, &opts);",
                """    lua_lvgl_parse_opts(L, 2, &opts);
    const bool stationary_press = type == LUA_LVGL_OBJ_BUTTON && opts.has_opts &&
        lua_lvgl_get_opt_bool_field(L, 2, "loom_stationary_press", false);""")
    return patch(raw, '''        lua_lvgl_apply_style_opts_locked(L, 2, obj);
    }

    created_ud''',
                 '''        lua_lvgl_apply_style_opts_locked(L, 2, obj);
        if (stationary_press) {
            loom_stationary_press_569(obj);
        }
    }

    created_ud''')
