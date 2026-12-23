"""Produce the three private 438 replacement translation units."""


def edit(src, old, new):
    if src.count(old) != 1:
        raise ValueError(f"438 anchor drift: {old[:75]!r}")
    return src.replace(old, new, 1)


def service(src):
    start = "bool loom432_service_renderable("
    end = "bool display_service_is_started(void)"
    if src.count(start) != 1 or src.count(end) != 1:
        raise ValueError("438 service region drift")
    lo, hi = src.index(start), src.index(end)
    if lo >= hi:
        raise ValueError("438 service region order")
    return src[:lo] + '#include "service_guard.inc"\n\n' + src[hi:]


def event(src):
    src = '#include "guard.h"\n' + src
    src = edit(src, """            lv_display_get_screen_active(s_lvgl.display) != o.root ||
            !loom418_live_lease(o.session, o.display, &o.generation, &o.touch) || o.touch != source) return 0;""",
               """            lv_display_get_screen_active(s_lvgl.display) != o.root) return 0;""")
    return edit(src, "    return owned_target ? loom432_click(o, source) : 0;",
                """    return owned_target ? loom438_service_touch(o.vm, o.session, o.display, o.root, source) : 0;""")


def presenter(src):
    if src.count('#include "fence_impl.inc"') != 1:
        raise ValueError("438 presenter overlay drift")
    return src + '\n#include "presenter_guard.inc"\n'
