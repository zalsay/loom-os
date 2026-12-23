import test,{before,after} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import {EventEmitter} from 'node:events';
import {fileURLToPath} from 'node:url';
import {createLiveRun,requiredLiveInputs,offlineTestOnly as live} from '../mosaico_runtime_manual_live.mjs';
import {loadBundle,uploadBundle,manualReceiver} from '../mosaico_runtime_manual_transport.mjs';
import {createDurableJournal,offlineTestOnly as io} from '../mosaico_runtime_manual_io.mjs';
const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const enc=v=>Buffer.from(JSON.stringify(v)+'\n');
let temp,index=0;
before(()=>{temp=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'loom-live-OFFLINE-')));});
after(()=>fs.rmSync(temp,{recursive:true,force:true}));
function write(p,v){fs.mkdirSync(path.dirname(p),{recursive:true});fs.writeFileSync(p,Buffer.isBuffer(v)?v:enc(v),{mode:0o600});}
function fixture(mode='upload',fullGuard=false) {
  const root=path.join(temp,'case-'+index++),session=path.join(root,live.BASE,'2026-10-27-ep04-runtime-OFFLINE'.toLowerCase()+'-'+index);
  fs.mkdirSync(session,{recursive:true});
  const candidate=path.join(root,live.CANDIDATE),original=path.join(ROOT,live.CANDIDATE),m=JSON.parse(fs.readFileSync(path.join(original,'代码证据/runtime-manifest.json')));
  for(const p of ['runtime-manifest.json','runtime-validator.lua','manual-artifacts/manual.pending.json','manual-artifacts/scripts/check.lua','manual-artifacts/launcher.json',...m.files.map(f=>'runtime-source/'+f.path)])
    write(path.join(candidate,'代码证据',p),fs.readFileSync(path.join(original,'代码证据',p)));
  write(path.join(session,'代码证据/runtime-inspector'),Buffer.from('OFFLINE placeholder; never executed'));
  let now=Date.now(),mono=0;const launch=now-3000;
  const scope='runtime_manual_'+mode,c={audio:false,device_requests_allowed:true,operation_scope:scope,seconds:240,
    camera_source:'quicktime_window',camera_window_owner:'QuickTime Player',camera_window_title:'录影',camera_name:'FaceTime高清相机',
    window_id:703,camera_window_id:9001,window_title:'Loom OFFLINE live-driver test',
    task:[process.execPath,path.join(root,'tools/mosaico_runtime_manual_live.mjs'),scope,session]};
  write(path.join(session,'setup.json'),c);
  write(path.join(session,'USER.AUTHORIZED.json'),{schema:1,session_id:path.basename(session),nonce:live.NONCE,scope,actor:'user',
    observed_at:new Date(now).toISOString(),request:'SYNTHETIC OFFLINE FIXTURE, not live user authorization'});
  const f={screen_pid:10001,camera_pid:10002,screen_launch_at:new Date(launch).toISOString(),camera_launch_at:new Date(launch).toISOString(),
    both_ready_at:new Date(now-2000).toISOString(),task_started_at:new Date(now-1000).toISOString()};
  const s={status:'recording',session_id:path.basename(session),config:c,recordings:{formal:f,preflight:{screen:{decode:'PASS'},camera:{decode:'PASS'}}}};
  write(path.join(session,'session.json'),s);
  for(const flag of ['SETUP.READY','PREFLIGHT.OK'])write(path.join(session,flag),Buffer.from('START\n'));
  const windows=[{kCGWindowNumber:703,kCGWindowOwnerName:'Otty',kCGWindowName:c.window_title,kCGWindowLayer:0,kCGWindowOwnerPID:10003},
    {kCGWindowNumber:9001,kCGWindowOwnerName:'QuickTime Player',kCGWindowName:'录影',kCGWindowLayer:0,kCGWindowOwnerPID:10004}];
  const proc=(pid,executable)=>({pid,ppid:10000,start_sec:Math.floor(launch/1000),start_usec:(launch%1000)*1000,path:executable});
  const processes=[proc(10003,'/Applications/Otty.app/Contents/MacOS/otty'),proc(10004,'/System/Applications/QuickTime Player.app/Contents/MacOS/QuickTime Player'),
    ...[10001,10002].map((pid,i)=>({...proc(pid,'/usr/sbin/screencapture'),argv:['/usr/sbin/screencapture','-x','-l',String(i?9001:703),'-v','-V','240',path.join(session,'原始素材',i?'MAC-camera.mov':'OTTY-screen.mov')]}))];
  const state={allowed:true,windows,processes},required=requiredLiveInputs(root,session);
  for(const p of required)if(!fs.existsSync(path.join(root,p)))write(path.join(root,p),fs.readFileSync(path.join(ROOT,p)));
  let approval={schema:1,session_id:path.basename(session),nonce:live.NONCE,host:'10.0.0.129',port:80,operation_scope:scope,
    setup_sha256:sha(enc(c)),inputs:required.map(p=>({path:p,sha256:sha(fs.readFileSync(path.join(root,p)))}))};
  const approve=()=>{write(path.join(session,'LIVE-REVIEWED.json'),approval);write(path.join(session,'LIVE.APPROVED'),Buffer.from(sha(enc(approval))+'\n'));};approve();
  const files=new Map(),dirs=new Set(['/nand','/nand/apps','/nand/inbox']),calls=[];
  const exchange=async q=>{
    calls.push(q);if(v.inject)await v.inject(q);
    if(q.url==='/api/status')return {status:200,body:enc({wifi_connected:true,ip:'10.0.0.129',storage_base_path:'/nand'})};
    if(q.url.startsWith('/api/files?path=')){
      const p=decodeURIComponent(q.url.split('=')[1]),base='/nand'+(p==='/'?'':p),entries=[];
      for(const [name,is_dir]of [...dirs].map(n=>[n,true]).concat([...files.keys()].map(n=>[n,false])))
        if(path.posix.dirname(name)===base&&name!==base)entries.push({name:path.posix.basename(name),path:name.slice(5),is_dir});
      return {status:200,body:enc({path:p,entries})};
    }
    if(q.method==='POST'){
      if(q.url==='/api/files/mkdir')dirs.add('/nand'+JSON.parse(q.body).path);
      else files.set('/nand'+decodeURIComponent(q.url.split('=')[1]),Buffer.from(q.body));return {status:200,body:enc({ok:true})};
    }
    const b=files.get('/nand'+q.url.slice(6));return {status:b?200:404,body:b||Buffer.alloc(0)};
  };
  const deps={root,now:()=>now,mono:()=>mono,pause:async ms=>{now+=ms;mono+=ms;v.onPause?.();},load:loadBundle,http:()=>exchange,
    // Run the complete expensive per-file gate in the three composition/budget
    // tests. Focused receipt/process cases isolate the driver with a lightweight
    // mock gate instead of rereading ~160 files for every one of 80 baseline GETs.
    journal:createDurableJournal,gate:o=>fullGuard?io.recordingGuard(o,{now:()=>now,monotonic:()=>mono,alive:()=>{}}):async()=>{
      const r=await o.inspect();if(!r.allowed)throw Error('offline_permission');return true;
    },
    inspect:async()=>state,upload:uploadBundle,receiver:(b,o)=>manualReceiver(b,{...o,monotonicNow:()=>mono}),random:()=> 'a'.repeat(32)};
  const bundle=loadBundle(candidate);
  // Synthetic prior upload for GET-only reception, never a network operation.
  for(const f of bundle.files){let p;if(f.path.includes('/runtime/'))throw Error('unexpected fixture');
    const src=m.files.find(x=>f.path===m.runtime_root+'/'+x.path);
    if(src)p='runtime-source/'+src.path;
    else if(f.path.endsWith('/v.lua'))p='runtime-validator.lua';
    else if(f.path.endsWith('/manual-check.json'))p='manual-artifacts/manual.pending.json';
    else p='manual-artifacts/'+(f.path.endsWith('/launcher.json')?'launcher.json':'scripts/check.lua');
    if(mode==='receive')files.set(f.path,fs.readFileSync(path.join(candidate,'代码证据',p)));
  }
  const v={root,session,c,f,s,state,deps,files,dirs,calls,approval,approve,m,bundle,
    advance:ms=>{now+=ms;mono+=ms;},now:()=>now,open:()=>live.openRun(session,sha(enc(approval)),deps),
    feedback:(ready,extra={})=>write(path.join(session,'USER.CLICK.FEEDBACK.json'),{schema:1,session_id:path.basename(session),nonce:live.NONCE,
      challenge:ready.challenge,kind:'current_user_single_click_feedback',observed_at:new Date(now).toISOString(),feedback:'SYNTHETIC OFFLINE ONLY',...extra}),
    rows:()=>fs.readFileSync(path.join(session,'runtime-journal.jsonl'),'utf8').trim().split('\n').filter(Boolean).map(JSON.parse)};
  return v;
}
function reports(v){
  const m=v.m,root=m.runtime_root;
  v.files.set(root+'/manual-check.json',enc({schema:1,nonce:m.id,state:'COMPLETED',code:'validator_returned',runtime_boot_requested:false,install_requested:false,autostart_requested:false}));
  v.files.set(root+'/started.json',enc({nonce:m.id,phase:'started',boot_started:false}));
  v.files.set(root+'/result.json',enc({nonce:m.id,source_root:root,runtime_root:root,validator_path:root+'/v.lua',files_count:73,
    syntax:m.files.map(f=>({path:f.path,ok:true})),requires:m.require_modules.map(module=>({module,ok:true})),boot_started:false,
    status:'COMPILE_REQUIRE_ONLY',marker:`LOOM ${m.id} COMPILE_REQUIRE_ONLY`,compile_ok:true,require_ok:true,
    lvgl_initialized:false,indev_registered:false,touch_function_tested:false,
    ui_gate:{code:'READY_FOR_SEPARATE_UI_TEST',touch_availability:'available',lvgl_initialized:false,indev_registered:false,touch_function_tested:false}}));
}
test('production entry accepts no injected dependencies and import creates no journal or socket',()=>{
  assert.equal(typeof createLiveRun,'function');assert.throws(()=>createLiveRun('/no/session','a'.repeat(64),{}),/live_environment/);
});
test('exact required inputs include every frozen source, every current source, helper binary, capture code and authorization',()=>{
  const v=fixture();assert.ok(v.approval.inputs.length>155);
  for(const p of ['tools/mosaico_runtime_inspector.m','tools/live_capture.py','main.lua',path.relative(v.root,v.session)+'/USER.AUTHORIZED.json'])assert.ok(v.approval.inputs.some(x=>x.path===p));
  v.approval.inputs.pop();v.approve();assert.throws(v.open,/live_inputs/);assert.equal(v.calls.length,0);
});
test('wrong host, scope, changed hash, stale authorization and unsafe setup stop before journal/network',()=>{
  for(const mode of ['host','scope','hash','stale','setup','approvalMode']){
    const v=fixture();
    if(mode==='host')v.approval.host='localhost';
    if(mode==='scope')v.approval.operation_scope='runtime_run';
    if(mode==='hash')v.approval.inputs[0].sha256='0'.repeat(64);
    if(mode==='stale')v.advance(900001);
    if(mode==='setup'){v.c.task.push('--inject');write(path.join(v.session,'setup.json'),v.c);}
    v.approve();if(mode==='approvalMode')fs.chmodSync(path.join(v.session,'LIVE-REVIEWED.json'),0o644);
    assert.throws(v.open);assert.equal(v.calls.length,0);assert.equal(fs.existsSync(path.join(v.session,'runtime-journal.jsonl')),false);
  }
});
test('complete upload uses actual protocol, recording guard, process identity and durable journal, launcher last; never runs',async()=>{
  const v=fixture('upload',true),r=v.open();const result=await r.upload();
  assert.equal(result.files_verified,77);assert.equal(result.runtime,'not_run');assert.equal(v.files.size,77);
  assert.equal(v.calls.at(-1).url,'/files'+v.bundle.files.at(-1).path.slice(5));assert.ok(v.calls.length<400);
  assert.equal(v.rows().length,v.calls.length*2);assert.equal(JSON.parse(fs.readFileSync(path.join(v.session,'LIVE-RESULT.json'))).runtime,'not_run');
  await assert.rejects(r.upload());r.close();assert.throws(v.open,/EEXIST/);
});
test('GET-only receiver composes 80 baseline GETs, exclusive synthetic receipt, confirm before 35s settle, then exactly 3 report GETs',async()=>{
  const v=fixture('receive',true),r=v.open(),ready=await r.baseline();assert.equal(v.calls.length,80);
  assert.equal(fs.existsSync(path.join(v.session,'CLICKED.json')),false);v.feedback(ready);reports(v);
  await r.confirmUserFeedback();const receipt=JSON.parse(fs.readFileSync(path.join(v.session,'CLICKED.json')));
  assert.equal(receipt.physical_touch_at,'not_measured');assert.equal(receipt.session_id,path.basename(v.session));
  assert.equal(fs.statSync(path.join(v.session,'CLICKED.json')).mode&0o777,0o600);
  assert.equal(v.rows().at(-1).state,'click_confirmed');let paused=0;v.onPause=()=>{paused++;assert.equal(v.calls.length,80);};
  const result=await r.receive();assert.equal(paused,35);assert.equal(v.calls.length,83);assert.ok(v.calls.every(q=>q.method==='GET'));
  assert.equal(result.phase,'compile_require_verified');assert.equal(result.runtime,'not_run');assert.equal(result.touch_function_tested,false);r.close();
});
test('upload/receive scope misuse and second baseline poison the one-shot instance',async()=>{
  for(const mode of ['upload','receive']){const v=fixture(mode),r=v.open();await assert.rejects(mode==='upload'?r.baseline():r.upload(),/live_scope_or_state/);
    await assert.rejects(r.upload(),/live_unavailable/);assert.equal(v.calls.length,0);r.close();}
  const v=fixture('receive'),r=v.open();await r.baseline();await assert.rejects(r.baseline());assert.equal(v.calls.length,80);r.close();
});
test('no feedback, wrong nonce/challenge, old/future observation, extra fields and nonprivate feedback never produce a click receipt',async()=>{
  for(const mode of ['missing','nonce','challenge','old','future','extra','mode','symlink','hardlink']){
    const v=fixture('receive'),r=v.open(),ready=await r.baseline(),name=path.join(v.session,'USER.CLICK.FEEDBACK.json');
    const extra=mode==='nonce'?{nonce:'0'.repeat(12)}:mode==='challenge'?{challenge:'b'.repeat(32)}:
      mode==='old'?{observed_at:new Date(v.now()-1000).toISOString()}:mode==='future'?{observed_at:new Date(v.now()+1000).toISOString()}:mode==='extra'?{secret:'reject'}:{};
    if(mode!=='missing')v.feedback(ready,extra);
    if(mode==='mode')fs.chmodSync(name,0o644);
    if(mode==='symlink'){fs.renameSync(name,name+'.original');fs.symlinkSync(name+'.original',name);}
    if(mode==='hardlink')fs.linkSync(name,name+'.link');
    await assert.rejects(r.confirmUserFeedback());assert.equal(fs.existsSync(path.join(v.session,'CLICKED.json')),false);assert.equal(v.calls.length,80);r.close();
  }
});
test('late feedback is not backfilled; bounded wait expires with no new GET or receipt',async()=>{
  const v=fixture('receive'),r=v.open();await r.baseline();v.deps.pause=async()=>v.advance(120001);
  await assert.rejects(r.waitForFeedback(),/live_confirmation_expired/);assert.equal(v.calls.length,80);r.close();
});
test('existing receipt is never overwritten and session/journal cannot resume',async()=>{
  const v=fixture('receive'),r=v.open(),ready=await r.baseline();v.feedback(ready);
  const name=path.join(v.session,'CLICKED.json');write(name,{old:'OFFLINE OLD RECEIPT'});const original=fs.readFileSync(name);
  await assert.rejects(r.confirmUserFeedback(),/EEXIST/);assert.deepEqual(fs.readFileSync(name),original);assert.equal(v.calls.length,80);r.close();assert.throws(v.open,/EEXIST/);
});
test('receipt or feedback replacement during settle preserves files/journal and prevents report reads',async()=>{
  for(const name of ['CLICKED.json','USER.CLICK.FEEDBACK.json']){
    const v=fixture('receive'),r=v.open(),ready=await r.baseline();v.feedback(ready);await r.confirmUserFeedback();
    v.onPause=()=>{fs.appendFileSync(path.join(v.session,name),' ');};await assert.rejects(r.receive(),/live_handoff_changed/);
    assert.equal(v.calls.length,80);assert.equal(v.rows().at(-1).state,'click_confirmed');r.close();
  }
});
test('durable journal can consume the remaining recording budget: second guard prevents even the first socket',async()=>{
  const v=fixture('upload',true);v.deps.journal=(...args)=>{const j=createDurableJournal(...args);return {close:j.close,append:row=>{const ok=j.append(row);v.advance(230000);return ok;}};};
  const r=v.open();await assert.rejects(r.upload(),/gate_time/);assert.equal(v.calls.length,0);assert.equal(v.rows().length,1);assert.equal(v.rows()[0].state,'attempted_unknown');r.close();
});
test('journal error before exchange retains evidence and never opens a socket',async()=>{
  const v=fixture();v.deps.journal=(...args)=>{const j=createDurableJournal(...args);return {close:j.close,append:row=>{j.append(row);throw Error('offline_fsync_failure');}};};
  const r=v.open();await assert.rejects(r.upload(),/offline_fsync_failure/);assert.equal(v.calls.length,0);assert.equal(v.rows().length,1);r.close();
});
test('PID reuse after first check and recorder argv mismatches fail before transport',async()=>{
  for(const mode of ['reused','argv','path','started','owner','duplicate']){
    const v=fixture();let n=0;v.deps.inspect=async()=>{if(++n===2){const p=v.state.processes[2];
      if(mode==='reused')p.start_usec+=1;if(mode==='argv')p.argv[2]='-R';if(mode==='path')p.path='/bin/true';
      if(mode==='started')p.start_sec-=10;if(mode==='owner')v.state.windows[0].kCGWindowOwnerPID=1;if(mode==='duplicate')v.state.processes.push(p);}return v.state;};
    const r=v.open();await assert.rejects(r.upload());assert.equal(v.calls.length,0);assert.equal(v.rows().length,1);r.close();
  }
});
test('changed approvals during asynchronous inspection are rejected before journal or network',async()=>{
  const v=fixture();v.deps.inspect=async()=>{fs.appendFileSync(path.join(v.session,'LIVE.APPROVED'),' ');return v.state;};
  const r=v.open();await assert.rejects(r.upload(),/live_handoff_changed/);assert.equal(v.calls.length,0);assert.equal(v.rows().length,0);r.close();
});
test('ambiguous POST retains attempted_unknown and never retries, cleans or writes launcher afterwards',async()=>{
  const v=fixture();let posts=0;v.inject=q=>{if(q.method==='POST'){posts++;throw Error('ambiguous_offline_post');}};
  const r=v.open();await assert.rejects(r.upload(),/ambiguous_offline_post/);assert.equal(posts,1);assert.equal(v.rows().at(-1).state,'attempted_unknown');
  await assert.rejects(r.upload(),/live_unavailable/);assert.equal(posts,1);r.close();
});
function child(action) {
  const p=new EventEmitter();p.stdout=new EventEmitter();p.stderr=new EventEmitter();p.kill=signal=>{p.killed=signal;};
  return {p,spawn:()=>{queueMicrotask(()=>action?.(p));return p;}};
}
test('inspector timeout is asynchronous and kills its child; it does not block a parallel event-loop callback',async()=>{
  const c=child();let tick=false;setImmediate(()=>{tick=true;});
  await assert.rejects(live.inspectProcess('/OFFLINE',[],c.spawn,20),/live_inspection_timeout/);assert.equal(tick,true);assert.equal(c.p.killed,'SIGKILL');
});
test('inspector rejects stderr, oversize/duplicate JSON, exit error and child spawn failures without leaking details',async()=>{
  for(const mode of ['stderr','size','json','exit','error','throw']){
    const c=child(p=>{
      if(mode==='stderr')p.stderr.emit('data',Buffer.from('SECRET'));
      if(mode==='size')p.stdout.emit('data',Buffer.alloc(65537));
      if(mode==='json')p.stdout.emit('data',Buffer.from('{"a":1,"a":2}'));
      if(mode==='error')p.emit('error',Error('SECRET'));
      p.emit('close',mode==='exit'?1:0);
    });
    await assert.rejects(live.inspectProcess('/OFFLINE',[],mode==='throw'?()=>{throw Error('SECRET');}:c.spawn),e=>!e.message.includes('SECRET'));
  }
});
test('inspector uses no shell, no inherited preload and only explicit PID/window arguments',async()=>{
  const c=child(p=>{p.stdout.emit('data',enc({allowed:true,windows:[],processes:[]}));p.emit('close',0);});let seen;
  const r=await live.inspectProcess('/frozen/helper',[703,9001,10001,10002],(...args)=>{seen=args;return c.spawn();});
  assert.equal(r.allowed,true);assert.deepEqual(seen[1],['703','9001','10001','10002']);assert.equal(seen[2].shell,false);
  assert.deepEqual(Object.keys(seen[2].env).sort(),['LANG','PATH']);
});
