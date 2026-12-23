"""Reapply the frame-first rule and retain the new observer in the same owner unit."""


def wiring(source):
    includes = '#include "freertos/task.h"\n'
    click = '    const uint32_t ticket = loom431_touch(&trial, owner, source, true, true);\n'
    anchor = 'static const void *loaded_vm;\n'
    if any(source.count(s) != 1 for s in (includes, click, anchor)):
        raise ValueError("471 wiring anchor drift")
    return (source.replace(includes, includes + '#include "esp_timer.h"\n')
            .replace(anchor, anchor + '#include "observer.inc"\n')
            .replace(click, '    const uint32_t ticket = loom471_touch_ticket(owner, source);\n'))
