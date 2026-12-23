"""Host-only negative tests; fake replies are never browser evidence."""
import copy
import unittest
from mosaico_sim_pointer_sequence import run, SCOPE, EVENTS


class SequenceTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.calls = []
        self.stages = []
        self.replies = {}
        counter = total = 0
        stage = 'home'
        for id_ in range(1, 14):
            g = 2 if id_ >= 11 else 1
            if id_ == 11:
                counter = total = 0
            v = dict(id=0 if id_ in (1, 11) else id_, generation=g, scope=SCOPE, ok=True)
            if id_ in (1, 2, 3, 4, 5, 6, 7, 11, 12):
                target = {4:'counter', 5:'counter', 6:'settings', 7:'home', 12:'counter'}.get(id_)
                if target:
                    total += 1
                    counter += int(target == 'counter')
                stage = 'settings' if id_ == 6 else 'home'
                r = dict(state=dict(stage=stage, counter=counter, **{e:total for e in EVENTS}))
                if id_ in (1, 11):
                    r['ready'] = True
                elif id_ != 2:
                    r.update(delta={e:int(target is not None) for e in EVENTS},
                        trace=','.join(target+':'+e for e in EVENTS) if target else '',
                        completion='lvgl_events_observed' if target else 'no_target_event_observed',
                        input_kind='synthetic_DOM_PointerEvent_not_loom_touch')
                    v['stage'] = stage
                v['result'] = r
            elif id_ == 8:
                v['result'] = dict(available=False)
            elif id_ == 9:
                v.update(ok=False, error=dict(code='E_UNSUPPORTED'))
            else:
                v['exit_code'] = 1
            self.replies[id_] = v

    def call(self, id_, module, action, params):
        self.calls.append((id_, module, action, params))
        self.now += .1
        return copy.deepcopy(self.replies[id_])

    def sleep(self, seconds):
        self.now += seconds

    def execute(self, **kwargs):
        return run(self.call, self.stages.append, clock=lambda:self.now, sleep=self.sleep, **kwargs)

    def test_complete_order_remains_visual_pending(self):
        r = self.execute()
        self.assertEqual(r['status'], 'http_sequence_pass_visual_pending')
        self.assertEqual([v[0] for v in self.calls], list(range(1,14)))
        self.assertEqual([v['name'] for v in self.stages],
            ['counter2','settings','home','generation2_counter1','cleanup'])
        for v in self.stages:
            self.assertAlmostEqual(v['end_monotonic']-v['start_monotonic'],4)
        self.assertEqual(self.calls[2][3], dict(x=450,y=440,hold_ms=80))
        self.assertEqual(r['physical_device_operations'], 0)

    def test_wrong_event_or_counter_stops_no_retry(self):
        for key, val in [('trace','counter:clicked'), ('delta',dict(pressed=2,released=1,clicked=1))]:
            with self.subTest(key=key):
                self.setUp(); self.replies[4]['result'][key] = val
                with self.assertRaises(AssertionError): self.execute()
                self.assertEqual([c[0] for c in self.calls], [1,2,3,4])

    def test_second_state_must_reset_and_generation_must_match(self):
        self.replies[11]['result']['state']['counter'] = 2
        with self.assertRaises(AssertionError): self.execute()
        self.assertEqual(self.calls[-1][0], 11)
        self.setUp(); self.replies[12]['generation'] = 1
        with self.assertRaises(AssertionError): self.execute()
        self.assertEqual(self.calls[-1][0], 12)

    def test_native_rejection_and_cancel_code_are_exact(self):
        for id_, key, val in [(9,'error',dict(code='E_IO')), (10,'exit_code',0)]:
            self.setUp(); self.replies[id_][key] = val
            with self.assertRaises(AssertionError): self.execute()
            self.assertEqual(self.calls[-1][0], id_)

    def test_transport_failure_is_not_retried(self):
        def failed(*args):
            self.calls.append(args)
            raise TimeoutError('unknown_execution')
        with self.assertRaises(TimeoutError): run(failed,self.stages.append)
        self.assertEqual(len(self.calls),1)

    def test_deadline_during_call_and_dwell(self):
        with self.assertRaises(TimeoutError): self.execute(budget=1)
        self.assertLess(len(self.calls),13)
        self.setUp()
        def slow(*args):
            self.now += 2
            return self.call(*args)
        with self.assertRaises(TimeoutError):
            run(slow,self.stages.append,budget=1,clock=lambda:self.now,sleep=self.sleep)
        self.assertEqual(len(self.calls),1)

    def test_invalid_budgets_and_stage_sink_failure(self):
        for kw in [dict(budget=True),dict(budget=91),dict(budget=float('nan')),
                   dict(dwell=-1),dict(dwell=6),dict(dwell=True)]:
            with self.assertRaises(ValueError): self.execute(**kw)
        def broken(_): raise OSError('evidence unavailable')
        with self.assertRaises(OSError):
            run(self.call,broken,clock=lambda:self.now,sleep=self.sleep)
        self.assertEqual(self.calls[-1][0],5)


if __name__ == '__main__': unittest.main()
