"""Bounded SIMULATION-ONLY replay; HTTP evidence stays visual-pending.

No GUI gates, retries, native input emulation or physical device calls. The
caller owns the authenticated loopback transport and exclusive evidence files.
"""
import time

SCOPE = 'application_simulation_only'
EVENTS = ('pressed', 'released', 'clicked')


def run(call, record_stage, *, budget=75, dwell=4, clock=time.monotonic, sleep=time.sleep):
    if type(budget) not in (int, float) or not 1 <= budget <= 90:
        raise ValueError('finite sequence budget required')
    if type(dwell) not in (int, float) or not 0 <= dwell <= 5:
        raise ValueError('bounded visual dwell required')
    deadline = clock() + budget
    completed = 0

    def check():
        if clock() >= deadline:
            raise TimeoutError('sequence deadline; do not retry')

    def request(id_, module, action, params=None, *, generation=1, rejected=False):
        nonlocal completed
        check()
        value = call(id_, module, action, params or {})
        check()
        assert value['scope'] == SCOPE and value['generation'] == generation, value
        assert value['id'] == (0 if (module, action) == ('simulator', 'start') else id_), value
        assert value['ok'] is (not rejected), value
        completed += 1
        return value

    def state(value, stage, total, counter):
        actual = value['result']['state']
        assert actual == dict(stage=stage, counter=counter, **{e: total for e in EVENTS}), value

    def mark(name, generation):
        check()
        start = clock()
        sleep(dwell)
        check()
        record_stage(dict(name=name, generation=generation, start_monotonic=start,
                          end_monotonic=clock(), visual_review='pending'))

    def tap(id_, x, y, target, stage, total, counter, generation=1):
        value = request(id_, 'sim_input', 'tap', dict(x=x, y=y, hold_ms=80), generation=generation)
        r = value['result']
        assert r['delta'] == {e: int(target is not None) for e in EVENTS}, value
        assert r['trace'] == (','.join(target + ':' + e for e in EVENTS) if target else ''), value
        assert r['input_kind'] == 'synthetic_DOM_PointerEvent_not_loom_touch', value
        assert r['completion'] == ('lvgl_events_observed' if target else 'no_target_event_observed'), value
        assert value['stage'] == stage, value
        state(value, stage, total, counter)

    first = request(1, 'simulator', 'start')
    assert first['result']['ready'] is True
    state(first, 'home', 0, 0)
    state(request(2, 'sim_input', 'status'), 'home', 0, 0)
    tap(3, 450, 440, None, 'home', 0, 0)
    tap(4, 240, 160, 'counter', 'home', 1, 1)
    tap(5, 240, 160, 'counter', 'home', 2, 2)
    mark('counter2', 1)
    tap(6, 240, 270, 'settings', 'settings', 3, 2)
    mark('settings', 1)
    tap(7, 240, 270, 'home', 'home', 4, 2)
    mark('home', 1)
    assert request(8, 'input', 'status')['result']['available'] is False
    rejected = request(9, 'input', 'tap', dict(x=240, y=160), rejected=True)
    assert rejected['error']['code'] == 'E_UNSUPPORTED', rejected
    assert request(10, 'simulator', 'stop')['exit_code'] == 1
    second = request(11, 'simulator', 'start', generation=2)
    assert second['result']['ready'] is True
    state(second, 'home', 0, 0)
    tap(12, 240, 160, 'counter', 'home', 1, 1, generation=2)
    mark('generation2_counter1', 2)
    assert request(13, 'simulator', 'stop', generation=2)['exit_code'] == 1
    mark('cleanup', 2)
    return dict(status='http_sequence_pass_visual_pending', http_commands=completed,
                synthetic_taps=6, native_input='E_UNSUPPORTED', generations=2,
                physical_device_operations=0, visual_review='pending')
