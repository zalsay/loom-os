import concurrent.futures
import http.client
import json
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import patch
import mosaico_sim_pointer_v2 as sim

def command(id_=1, module='sim_input', action='tap', params=None):
    return dict(id=id_, module=module, action=action, params={'x':240,'y':160} if params is None else params)

class PointerTests(unittest.TestCase):
    def test_explicit_surface_and_strict_types(self):
        for module, action in sim.SURFACE:
            sim.validate_command(command(module=module,action=action,params={'x':0,'y':479} if action=='tap' else {}))
        for v in [command(True),command(0),command(params={'x':True,'y':0}),command(params={'x':480,'y':0}),
                  command(params={'x':0,'y':0,'hold_ms':251}),command(module='os'),
                  command(params={'x':0,'y':0,'eval':'bad'}),command(params={'x':0.1,'y':0})]:
            with self.assertRaises(ValueError):sim.validate_command(v)

    def test_fixed_bundle_and_no_firmware_mock(self):
        data,m=sim.build()
        self.assertIn(b'POINTER_SIM READY',data)
        self.assertIn(b'require_touch = true',data)
        self.assertNotIn(b'package.preload["loom_touch"]',data)
        self.assertFalse(m['production_entry_included']);self.assertFalse(m['native_touch_emulated'])
        self.assertEqual(set(m['inputs']),set(sim.MODULES.values())|{sim.ENTRY})

    def test_delivery_once_and_replay(self):
        b=sim.Mailbox();b.claim('b')
        with concurrent.futures.ThreadPoolExecutor() as p:
            f=p.submit(b.submit,command())
            until=time.monotonic()+1
            while b.pending is None and time.monotonic()<until:time.sleep(.001)
            self.assertEqual(b.next('b')['command']['id'],1)
            self.assertIsNone(b.next('b')['command'])
            r=dict(id=1,ok=True,generation=1,scope='application_simulation_only')
            with self.assertRaises(ValueError):b.finish('b',1,{**r,'id':2})
            b.finish('b',1,r);self.assertEqual(f.result(1),r)
        with self.assertRaises(PermissionError):b.submit(command())

    def test_timeout_poison_and_close(self):
        b=sim.Mailbox();b.claim('b')
        with self.assertRaises(TimeoutError):b.submit(command(),timeout=.001)
        with self.assertRaises(RuntimeError):b.submit(command(2))
        b.close();self.assertTrue(b.next('b')['closed'])

    def test_no_browser_wrong_browser_and_budget(self):
        b=sim.Mailbox()
        with self.assertRaises(RuntimeError):b.submit(command())
        b.claim('b')
        with self.assertRaises(PermissionError):b.next('x')
        for budget in [0,901,True]:
            with self.assertRaises(ValueError):sim.Mailbox(budget)

    def test_strict_json(self):
        for raw in [b'{"x":NaN}',b'{"x":1,"x":2}',b'{"x":Infinity}']:
            with self.assertRaises(ValueError):sim.strict_json(raw)

class HttpTests(unittest.TestCase):
    def setUp(self):
        self.html=b'<html><body>Module.canvas.setPointerCapture?.(t.pointerId);Module.canvas.releasePointerCapture?.(t.pointerId)</body></html>'
        assets={'esp_claw_sim.html':self.html,'esp_claw_sim.js':b'js','esp_claw_sim.wasm':b'wasm','esp_claw_sim.data':b'data'}
        with patch.object(sim,'verify',return_value=({},assets)):
            self.s=sim.make_server(Path('unused'),port=0)
        self.t=threading.Thread(target=self.s.serve_forever,daemon=True);self.t.start()
    def tearDown(self):
        self.s.mailbox.close();self.s.shutdown();self.s.server_close();self.t.join(2)
    def req(self,method,path,data=None,key=None,headers=None):
        c=http.client.HTTPConnection('127.0.0.1',self.s.server_port,timeout=6)
        h={'Content-Type':'application/json'}
        if key:h['Authorization']='Bearer '+key
        h.update(headers or {})
        c.request(method,path,json.dumps(data) if data is not None else None,h)
        r=c.getresponse();status,body=r.status,r.read();c.close();return status,body
    def test_derived_html_no_wasm_change_and_allowlist(self):
        status,body=self.req('GET','/runtime/esp_claw_sim.html')
        self.assertEqual(status,200);self.assertEqual(body.count(b't.isTrusted&&Module.canvas.'),2)
        self.assertIn(b'loom_pointer_bridge.js',body)
        self.assertEqual(self.req('GET','/runtime/esp_claw_sim.wasm'),(200,b'wasm'))
        self.assertEqual(self.s.bundle_manifest['html_derivation']['guards'],2)
        for route in ['/api/restart','/runtime/../AGENTS.md','/runtime/esp_claw_sim.html?x=1']:
            self.assertIn(self.req('GET',route)[0],[403,404])
    def test_unknown_shell_fail_closed(self):
        with patch.object(sim,'verify',return_value=({}, {'esp_claw_sim.html':b'<body></body>'})):
            with self.assertRaises(ValueError):sim.make_server(Path('unused'),port=0)
    def test_auth_roles_origin_and_host(self):
        b=self.s.mailbox
        for key in ['bad',b.control_key]:
            self.assertEqual(self.req('POST','/bridge/hello',{'client':'b'},key)[0],401)
        for h in [{'Origin':'https://example.test'},{'Host':'evil.test'},{'Sec-Fetch-Site':'cross-site'}]:
            self.assertEqual(self.req('GET','/runtime/esp_claw_sim.html',headers=h)[0],403)
    def test_actual_http_mailbox_exchange(self):
        b=self.s.mailbox
        self.assertEqual(self.req('POST','/bridge/hello',{'client':'b'},b.browser_key)[0],200)
        with concurrent.futures.ThreadPoolExecutor() as p:
            f=p.submit(self.req,'POST','/api/sim/control',command(),b.control_key)
            until=time.monotonic()+1
            while b.pending is None and time.monotonic()<until:time.sleep(.001)
            r=json.loads(self.req('POST','/bridge/next',{'client':'b'},b.browser_key)[1])
            self.assertEqual(r['command'],command())
            v=dict(id=1,ok=True,generation=1,scope='application_simulation_only')
            self.assertEqual(self.req('POST','/bridge/result',{'client':'b','id':1,'value':v},b.browser_key)[0],200)
            self.assertEqual(f.result(2),(200,json.dumps(v).encode()))
        self.assertEqual(self.req('POST','/api/sim/control',command(),b.control_key)[0],403)

if __name__=='__main__':unittest.main()

