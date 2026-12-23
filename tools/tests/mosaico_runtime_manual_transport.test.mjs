import test, {before, after} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {prepareManualCheck} from '../mosaico_runtime_manual_check.mjs';
import {loadBundle,uploadBundle,manualReceiver,strictJSON} from '../mosaico_runtime_manual_transport.mjs';

let session,bundle,manifest;
const enc = v=>Buffer.from(JSON.stringify(v));
before(()=>{
  // macOS /var is an alias of /private/var. Keep the production canonical-path
  // guard intact and canonicalize only this newly owned temporary fixture.
  session=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'loom-runtime-wire-test-')));
  prepareManualCheck(session); bundle=loadBundle(session);
  manifest=JSON.parse(fs.readFileSync(path.join(session,'代码证据/runtime-manifest.json')));
});
after(()=>fs.rmSync(session,{recursive:true,force:true}));

function mock() {
  const m={dirs:new Set(['/nand','/nand/apps','/nand/inbox']),files:new Map(),calls:[],journal:[],time:0};
  m.options=mode=>({authorization:'runtime_manual_'+mode,monotonicNow:()=>m.time,
    guard:async()=>true,journal:async row=>{m.journal.push(row);return true;},
    exchange:async q=>{
      m.calls.push(q); assert.equal(q.host,'10.0.0.129');assert.equal(q.port,80);
      assert.ok(q.timeoutMs>0 && q.timeoutMs<=5000); assert.ok(q.signal instanceof AbortSignal);
      const injected=m.inject?.(q); if(injected) return injected;
      if(q.url==='/api/status')return {status:200,body:enc({wifi_connected:true,ip:'10.0.0.129',storage_base_path:'/nand'})};
      if(q.url.startsWith('/api/files?path=')) {
        const rel=decodeURIComponent(q.url.split('=')[1]); const dir='/nand'+(rel==='/'?'':rel);
        if(!m.dirs.has(dir))return {status:404,body:Buffer.alloc(0)};
        const entries=[];
        for(const [p,is_dir] of [...m.dirs].map(p=>[p,true]).concat([...m.files.keys()].map(p=>[p,false]))) {
          if(path.posix.dirname(p)===dir && p!==dir)entries.push({name:path.posix.basename(p),path:p.slice(5),is_dir});
        }
        return {status:200,body:enc({path:rel,entries})};
      }
      if(q.method==='POST') {
        if(q.url==='/api/files/mkdir') {
          const {path:p,recursive}=JSON.parse(q.body); assert.equal(recursive,false);
          assert.ok(!m.dirs.has('/nand'+p)); m.dirs.add('/nand'+p);
        } else {
          assert.ok(q.url.startsWith('/api/files/upload?path='));
          const p='/nand'+decodeURIComponent(q.url.split('=')[1]);
          assert.ok(!m.files.has(p)); m.files.set(p,Buffer.from(q.body));
        }
        return {status:200,body:enc({ok:true})};
      }
      assert.ok(q.url.startsWith('/files/'));
      const b=m.files.get('/nand'+q.url.slice(6));
      return {status:b?200:404,body:b||Buffer.alloc(0)};
    }});
  return m;
}
function reports(m, mutate=()=>{}) {
  const root=manifest.runtime_root;
  const report={nonce:manifest.id,runtime_root:root,source_root:root,validator_path:root+'/v.lua',
    files_count:73,syntax:manifest.files.map(f=>({path:f.path,ok:true})),
    requires:manifest.require_modules.map(module=>({module,ok:true})),
    boot_started:false,status:'COMPILE_REQUIRE_ONLY',marker:`LOOM ${manifest.id} COMPILE_REQUIRE_ONLY`,
    compile_ok:true,require_ok:true,lvgl_initialized:false,indev_registered:false,touch_function_tested:false,
    ui_gate:{code:'READY_FOR_SEPARATE_UI_TEST',touch_availability:'available',
      lvgl_initialized:false,indev_registered:false,touch_function_tested:false}};
  mutate(report);
  m.files.set(root+'/manual-check.json',enc({schema:1,nonce:manifest.id,state:'COMPLETED',code:'validator_returned',
    runtime_boot_requested:false,install_requested:false,autostart_requested:false}));
  m.files.set(root+'/started.json',enc({nonce:manifest.id,phase:'started',boot_started:false}));
  m.files.set(root+'/result.json',enc(report));
}
const receipt=()=>({nonce:manifest.id,kind:'user_confirmed_single_click',receipt_sha256:'a'.repeat(64)});
async function ready() {
  const m=mock(); await uploadBundle(bundle,m.options('upload')); m.calls=[];
  const receiver=manualReceiver(bundle,m.options('receive')); await receiver.baseline();
  return {m,receiver};
}

test('strict JSON rejects duplicate keys, malformed UTF8, depth, trailing and nonfinite values',()=>{
  for(const s of ['{"a":1,"\\u0061":2}','[1,]','{"a":1,}','01','true false','1e999',
    '['.repeat(26)+'0'+']'.repeat(26),'"bad\nstring"']) assert.throws(()=>strictJSON(Buffer.from(s)));
  assert.throws(()=>strictJSON(Buffer.from([0xff]))); assert.throws(()=>strictJSON(Buffer.alloc(5),4));
  assert.equal(strictJSON(enc({schema:1})).schema,1);
});

test('bundle is immutable, 77 verified files; altered artifact and symlink are rejected',()=>{
  assert.equal(bundle.files.length,77);assert.ok(Object.isFrozen(bundle.files[0]));
  const file=path.join(session,'代码证据/manual-artifacts/launcher.json'), original=fs.readFileSync(file);
  fs.appendFileSync(file,' ');assert.throws(()=>loadBundle(session),/manual_artifact_changed/);
  fs.writeFileSync(file,original);
  const link=path.join(session,'alias');fs.symlinkSync(path.join(session,'代码证据'),link);
  assert.throws(()=>loadBundle(link),/local_session/);
  fs.unlinkSync(link);
});

test('missing drivers/auth and fabricated bundles stop before any exchange',async()=>{
  const m=mock();
  await assert.rejects(uploadBundle({},m.options('upload')),/unverified_bundle/);
  await assert.rejects(uploadBundle(bundle,{}),/driver_required/);
  await assert.rejects(uploadBundle(bundle,m.options('receive')),/authorization_required/);
  assert.equal(m.calls.length,0);
});

test('upload uses only owned paths, verifies all bytes and uploads launcher LAST within hard request budget',async()=>{
  const m=mock(),result=await uploadBundle(bundle,m.options('upload'));
  assert.equal(result.files_verified,77);assert.equal(result.runtime,'not_run');assert.ok(result.requests<400);
  const posts=m.calls.filter(q=>q.method==='POST');
  assert.equal(posts.length,77+bundle.directories.length);
  assert.equal(decodeURIComponent(posts.at(-1).url.split('=')[1]),bundle.files.at(-1).path.slice(5));
  assert.equal(m.calls.at(-1).url,'/files'+bundle.files.at(-1).path.slice(5));
  assert.equal(new Set(posts.map(q=>q.url+q.body.toString())).size,posts.length);
  for(const q of m.calls) {
    assert.doesNotMatch(q.url,/restart|execute|chat|webim|backup|binding|source-export|lua\/|config|delete/);
    if(q.url.startsWith('/files'))assert.ok(bundle.files.some(f=>'/files'+f.path.slice(5)===q.url));
  }
});

test('namespace collision, wrong identity, malformed listing and directory race stop without retry',async()=>{
  for(const mode of ['collision','identity','listing','race']) {
    const m=mock();
    if(mode==='collision')m.dirs.add(manifest.runtime_root);
    m.inject=q=>{
      if(mode==='identity' && q.url==='/api/status')return {status:200,body:enc({wifi_connected:true,ip:'wrong',storage_base_path:'/nand'})};
      if(mode==='listing' && q.url.startsWith('/api/files?'))return {status:200,body:enc({path:'/',entries:[{name:'../x',path:'/../x',is_dir:true}]})};
      if(mode==='race' && q.method==='POST')return {status:409,body:enc({ok:false})};
    };
    await assert.rejects(uploadBundle(bundle,m.options('upload')));
    assert.ok(m.calls.filter(q=>q.method==='POST').length<2);
  }
});

test('failure at every one of 77 upload POST positions is final; launcher never advances past failure',async()=>{
  for(let index=0;index<77;index++) {
    const m=mock();let uploads=0;
    m.inject=q=>{if(q.method==='POST' && q.url.includes('/upload?') && uploads++===index)throw new Error('ambiguous_post');};
    await assert.rejects(uploadBundle(bundle,m.options('upload')),/ambiguous_post/);
    assert.equal(uploads,index+1); assert.equal(m.calls.filter(q=>q.url===m.calls.at(-1).url && q.method==='POST').length,1);
    assert.equal(m.journal.at(-1).state,'attempted_unknown');
  }
});

test('each of 77 byte readbacks can halt the upload; no next file is posted',async()=>{
  for(let index=0;index<77;index++) {
    const m=mock(),target='/files'+bundle.files[index].path.slice(5);
    m.inject=q=>q.url===target?{status:200,body:Buffer.alloc(0)}:undefined;
    await assert.rejects(uploadBundle(bundle,m.options('upload')),/readback_mismatch/);
    assert.equal(m.calls.filter(q=>q.method==='POST' && q.url.includes('/upload?')).length,index+1);
  }
});

test('recording/input guard, durable journal, total deadline and response bounds fail closed',async()=>{
  for(const mode of ['guard','journal','deadline','oversize','redirect']) {
    const m=mock(),o=m.options('upload');
    if(mode==='guard')o.guard=async()=>false;
    if(mode==='journal')o.journal=async()=>false;
    m.inject=q=>{
      if(mode==='deadline')m.time=240001;
      if(mode==='oversize')return {status:200,body:Buffer.alloc(q.responseLimit+1)};
      if(mode==='redirect')return {status:302,body:enc({})};
    };
    await assert.rejects(uploadBundle(bundle,o));assert.ok(m.calls.length<=1);
  }
});

test('fresh receiver rechecks all 77 files plus PENDING and absence of both new reports; GET only',async()=>{
  const {m,receiver}=await ready();
  assert.equal(m.calls.length,80); assert.ok(m.calls.every(q=>q.method==='GET'));
  await assert.rejects(receiver.baseline(),/baseline_once/);
  await assert.rejects(receiver.receive(),/confirmation_required/);
});

test('nonPENDING, changed source, or an existing report prevent manual-click readiness',async()=>{
  for(const key of ['source','manual','started','result']) {
    const m=mock(); await uploadBundle(bundle,m.options('upload'));m.calls=[];
    const p=key==='source'?bundle.files[0].path:manifest.runtime_root+'/'+({manual:'manual-check',started:'started',result:'result'}[key])+'.json';
    m.files.set(p,enc({state:'STARTED'}));
    const r=manualReceiver(bundle,m.options('receive'));await assert.rejects(r.baseline());
    assert.ok(m.calls.every(q=>q.method==='GET'));await assert.rejects(r.receive(),/confirmation_required/);
  }
});

test('wrong, absent, reused and expired confirmations cannot unlock report reception',async()=>{
  for(const mode of ['wrong','missing','expired','reused']) {
    const {m,receiver}=await ready();let r=receipt();
    if(mode==='wrong')r.nonce='000000000000';
    if(mode==='missing')r={nonce:manifest.id};
    if(mode==='expired')m.time+=120001;
    if(mode==='reused')await receiver.confirmClick(r);
    await assert.rejects(receiver.confirmClick(r),/confirmation_rejected/);
    await assert.rejects(receiver.receive(),/confirmation_required/);assert.equal(m.calls.length,80);
  }
});

test('settle is measured AFTER accepted confirmation; complete evidence remains compile/require only',async()=>{
  const {m,receiver}=await ready();await receiver.confirmClick(receipt());
  reports(m);await assert.rejects(receiver.receive(),/settle_not_elapsed/);assert.equal(m.calls.length,80);
  m.time+=35000;const result=await receiver.receive();
  assert.equal(result.phase,'compile_require_verified');assert.equal(result.requests,83);
  assert.equal(result.runtime,'not_run');assert.equal(result.touch_function_tested,false);
  await assert.rejects(receiver.receive(),/confirmation_required/);assert.equal(m.calls.length,83);
});

test('BLOCKED touch availability is not UI or touch success',async()=>{
  const {m,receiver}=await ready();await receiver.confirmClick(receipt());m.time+=35000;
  reports(m,r=>{r.ui_gate.code='BLOCKED';r.ui_gate.touch_availability='unknown';});
  const r=await receiver.receive();assert.equal(r.ui_gate,'BLOCKED');assert.equal(r.touch_function_tested,false);
});

test('COMPLETED alone cannot pass: reject wrong nonce/paths/counts/order/flags/failed compile or require',async()=>{
  const mutations=[r=>r.nonce='other',r=>r.source_root='/old',r=>r.syntax.pop(),r=>r.requires.pop(),
    r=>r.syntax.reverse(),r=>r.requires.reverse(),r=>r.syntax[0].ok=false,r=>r.requires[0].ok=false,
    r=>r.compile_ok=false,r=>r.require_ok=false,r=>r.boot_started=true,r=>r.lvgl_initialized=true,
    r=>r.ui_gate.touch_function_tested=true,r=>r.ui_gate.touch_availability='unknown',r=>r.files_count='73'];
  for(const mutate of mutations) {
    const {m,receiver}=await ready();await receiver.confirmClick(receipt());m.time+=35000;reports(m,mutate);
    await assert.rejects(receiver.receive(),/validator_report_rejected/);
    await assert.rejects(receiver.receive(),/confirmation_required/);assert.equal(m.calls.length,83);
  }
});

test('manual and started reports reject extra fields, error, wrong owner, duplicate keys and oversize',async()=>{
  for(const mode of ['extra','error','owner','duplicate','oversize','started']) {
    const {m,receiver}=await ready();await receiver.confirmClick(receipt());m.time+=35000;reports(m);
    const p=manifest.runtime_root+'/'+(mode==='started'?'started':'manual-check')+'.json';
    let r=JSON.parse(m.files.get(p));
    if(mode==='extra')r.extra=true;if(mode==='error')r.state='ERROR';if(mode==='owner')r.nonce='other';
    if(mode==='started')r.boot_started=true;
    m.files.set(p,mode==='oversize'?Buffer.alloc(1025):mode==='duplicate'?Buffer.from('{"schema":1,"schema":1}'):enc(r));
    await assert.rejects(receiver.receive());await assert.rejects(receiver.receive(),/confirmation_required/);
    assert.ok(m.calls.length<=82);
  }
});
