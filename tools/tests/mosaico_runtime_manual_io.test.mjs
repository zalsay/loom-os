import test,{before,after} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import {EventEmitter} from 'node:events';
import {prepareManualCheck} from '../mosaico_runtime_manual_check.mjs';
import {loadBundle,uploadBundle} from '../mosaico_runtime_manual_transport.mjs';
import {createFixedHttpExchange,createDurableJournal,createRecordingGuard,offlineTestOnly as seams} from '../mosaico_runtime_manual_io.mjs';
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
let temp,bundle,index=0;
before(()=>{temp=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'loom-io-')));prepareManualCheck(temp);bundle=loadBundle(temp);});
after(()=>fs.rmSync(temp,{recursive:true,force:true}));
const query=(extras={})=>({host:'10.0.0.129',port:80,method:'GET',url:'/api/status',responseLimit:1024,timeoutMs:200,signal:new AbortController().signal,...extras});
function wire(action) {
  const calls=[];
  const request=(options,callback)=>{
    const req=new EventEmitter();req.destroy=()=>{req.destroyed=true;};
    req.end=body=>{calls.push({options,body,req});queueMicrotask(()=>{
      const res=new EventEmitter();Object.assign(res,{statusCode:200,httpVersion:'1.1',rawHeaders:['Content-Length','2'],rawTrailers:[],complete:true,readableEnded:false});
      res.destroy=()=>{res.destroyed=true;};calls.at(-1).res=res;
      const emit=(chunks=[Buffer.from('{}')])=>{callback(res);chunks.forEach(b=>res.emit('data',b));res.readableEnded=true;res.emit('end');res.emit('close');};
      action? action({req,res,emit,callback,body,options}):emit();
    });};return req;
  };
  return {calls,exchange:seams.httpExchange(bundle,request)};
}
test('production factories are inert until explicitly invoked; import/factory opens no socket',()=>{
  assert.equal(typeof createFixedHttpExchange(bundle),'function');assert.equal(typeof createRecordingGuard,'function');
});
test('fixed request bypasses env proxy, disables pooling and transmits POST bytes once',async()=>{
  const w=wire();assert.equal((await w.exchange(query())).body.toString(),'{}');
  assert.equal(w.calls[0].options.hostname,'10.0.0.129');assert.equal(w.calls[0].options.port,80);
  assert.equal(w.calls[0].options.agent,false);assert.equal(w.calls[0].options.headers.Connection,'close');
  assert.equal(w.calls[0].options.headers['Accept-Encoding'],'identity');
  const f=bundle.files.at(-1),body=Buffer.from(JSON.stringify({path:bundle.directories[0].slice(5),recursive:false})+'\n');
  await w.exchange(query({method:'POST',url:'/api/files/mkdir',body}));
  assert.deepEqual(w.calls[1].body,body);assert.equal(w.calls[1].options.headers['Content-Length'],String(body.length));
  assert.ok(f.path.endsWith('launcher.json'));assert.equal(w.calls.length,2);
});
test('route, host, method, body and budgets reject before the transport is invoked',async()=>{
  const w=wire();
  for(const q of [query({host:'localhost'}),query({port:81}),query({url:'http://10.0.0.129/api/status'}),query({url:'/api/restart'}),
    query({url:'/files/inbox/../private'}),query({url:'/files/inbox/r_'+bundle.nonce+'/result.json?x=1'}),
    query({method:'DELETE'}),query({body:Buffer.alloc(0)}),query({timeoutMs:5001}),query({responseLimit:0}),
    query({method:'POST',url:'/api/files/mkdir',body:Buffer.from('{}')}),
    query({method:'POST',url:'/api/files/upload?path='+encodeURIComponent(bundle.files[0].path.slice(5)),body:Buffer.from('wrong')})])await assert.rejects(w.exchange(q));
  assert.equal(w.calls.length,0);
});
test('response accepts chunked and bounded close-delimited bodies without text decoding',async()=>{
  for(const headers of [['Transfer-Encoding','chunked'],[]]){
    const w=wire(({res,emit})=>{res.rawHeaders=headers;emit([Buffer.from([0,255]),Buffer.from([1])]);});
    assert.deepEqual((await w.exchange(query())).body,Buffer.from([0,255,1]));
  }
});
test('duplicate/conflicting framing, compression, oversized/truncated body, auth and redirects stop permanently',async()=>{
  const mutations=[r=>r.rawHeaders=['Content-Length','2','content-length','2'],
    r=>r.rawHeaders=['Content-Length','2','Transfer-Encoding','chunked'],r=>r.rawHeaders=['Transfer-Encoding','gzip, chunked'],
    r=>r.rawHeaders=['Content-Encoding','gzip'],r=>r.rawHeaders=['Content-Length','3'],r=>r.rawHeaders=['Content-Length','1'],
    r=>r.rawHeaders=['Content-Length','99999'],r=>r.rawHeaders=['Content-Length','02'],r=>r.rawHeaders=['Trailer','x'],
    r=>r.rawHeaders=['X-Test','x'.repeat(16385)],r=>r.complete=false,r=>r.statusCode=302,r=>r.statusCode=401,
    r=>r.statusCode=403,r=>r.httpVersion='2.0',r=>r.rawTrailers=['x','y']];
  for(const mutate of mutations){const w=wire(({res,emit})=>{mutate(res);emit();});await assert.rejects(w.exchange(query()));
    await assert.rejects(w.exchange(query()),/http_unavailable/);assert.equal(w.calls.length,1);assert.equal(w.calls[0].req.destroyed,true);}
  const w=wire(({res,emit})=>{res.rawHeaders=[];emit([Buffer.alloc(1025)]);});await assert.rejects(w.exchange(query()));
});
test('absolute timeout, abort before/during request, premature close and transport errors do not retry',async()=>{
  for(const mode of ['timeout','abort','close','error','aborted','information','throw']) {
    const controller=new AbortController();
    const w=wire(({req,res,callback})=>{
      if(mode==='abort')controller.abort();
      if(mode==='error')req.emit('error',Error('SECRET transport detail must not leak'));
      if(mode==='close'){callback(res);res.complete=false;res.emit('close');}
      if(mode==='aborted'){callback(res);res.emit('aborted');}
      if(mode==='information')req.emit('information',{});
    });
    const exchange=mode==='throw'?seams.httpExchange(bundle,()=>{throw Error('SECRET');}):w.exchange;
    await assert.rejects(exchange(query({signal:controller.signal,timeoutMs:10})),e=>!e.message.includes('SECRET'));
    await assert.rejects(exchange(query()),/http_unavailable/);assert.ok(w.calls.length<=1);
  }
  const c=new AbortController();c.abort();const w=wire();await assert.rejects(w.exchange(query({signal:c.signal})),/http_aborted/);assert.equal(w.calls.length,0);
});
test('parallel requests cannot interleave a single exchange',async()=>{
  const w=wire();const a=w.exchange(query());await assert.rejects(w.exchange(query()),/http_unavailable/);await a;assert.equal(w.calls.length,1);
});
const row=()=>({seq:1,method:'GET',url:'/api/status',state:'attempted_unknown',bytes:0,sha256:null});
const response=()=>({seq:1,method:'GET',url:'/api/status',state:'response',status:200,bytes:2,sha256:sha('{}')});
function journal(io=fs){return seams.durableJournal(temp,'journal-'+index++ +'.jsonl',io);}
test('journal is exclusive 0600, fsyncs before true, and exact bytes are independently readable',()=>{
  const calls=[],j=journal({...fs,fsyncSync:fd=>{calls.push(fd);fs.fsyncSync(fd);}}),prior=calls.length;
  assert.equal(j.append(row()),true);assert.equal(calls.length,prior+1);assert.equal(j.append(response()),true);j.close();j.close();
  const name=path.join(temp,'journal-'+(index-1)+'.jsonl');assert.equal(fs.statSync(name).mode&0o777,0o600);
  assert.equal(fs.readFileSync(name,'utf8'),JSON.stringify(row())+'\n'+JSON.stringify(response())+'\n');
  assert.throws(()=>createDurableJournal(temp,path.basename(name)),/EEXIST/);assert.throws(()=>j.append(row()),/journal_unavailable/);
});
test('journal rejects secret/extra fields, ordering errors, duplicate attempts and poisoned fsync',()=>{
  for(const r of [{...row(),body:'secret'},{...row(),seq:2},{...row(),bytes:1},response()]){
    const j=journal();assert.throws(()=>j.append(r));assert.throws(()=>j.append(row()),/journal_unavailable/);j.close();
  }
  const j=journal();j.append(row());assert.throws(()=>j.append(row()));j.close();
  let bad=false;const k=journal({...fs,fsyncSync:fd=>{if(bad)throw Error('fsync_failed');fs.fsyncSync(fd);}});
  bad=true;assert.throws(()=>k.append(row()),/fsync_failed/);assert.throws(()=>k.append(response()),/journal_unavailable/);k.close();
});
test('journal detects replacement, hardlink, permissions and same-size content tampering',()=>{
  for(const mode of ['replacement','hardlink','permissions','content']){
    const j=journal(),name=path.join(temp,'journal-'+(index-1)+'.jsonl');j.append(row());
    if(mode==='replacement'){fs.renameSync(name,name+'.old');fs.writeFileSync(name,fs.readFileSync(name+'.old'),{mode:0o600});}
    if(mode==='hardlink')fs.linkSync(name,name+'.link');
    if(mode==='permissions')fs.chmodSync(name,0o644);
    if(mode==='content'){const b=fs.readFileSync(name);b[0]=32;fs.writeFileSync(name,b);}
    assert.throws(()=>j.append(response()));j.close();
  }
  fs.symlinkSync(temp,path.join(temp,'alias'));assert.throws(()=>createDurableJournal(path.join(temp,'alias'),'new'),/io_directory/);
  assert.throws(()=>createDurableJournal(temp,'../escape'),/io_path/);
});
function fixture() {
  const session=fs.mkdtempSync(path.join(temp,'recording-')),c={audio:false,device_requests_allowed:false,seconds:90,
    camera_source:'quicktime_window',camera_window_owner:'QuickTime Player',camera_window_title:'录影',camera_name:'FaceTime高清相机',
    window_id:123,camera_window_id:124,window_title:'Loom IO Test'},now=Date.now();
  const f={screen_pid:10001,camera_pid:10002,screen_launch_at:new Date(now-3000).toISOString(),
    camera_launch_at:new Date(now-3000).toISOString(),both_ready_at:new Date(now-2000).toISOString(),task_started_at:new Date(now-1000).toISOString()};
  const s={status:'recording',session_id:path.basename(session),config:c,recordings:{formal:f,preflight:{screen:{decode:'PASS'},camera:{decode:'PASS'}}}};
  const state={allowed:true,windows:[{kCGWindowNumber:123,kCGWindowOwnerName:'Otty',kCGWindowName:c.window_title,kCGWindowLayer:0},
    {kCGWindowNumber:124,kCGWindowOwnerName:'QuickTime Player',kCGWindowName:'录影',kCGWindowLayer:0}]};
  const write=()=>{fs.writeFileSync(path.join(session,'session.json'),JSON.stringify(s));};write();
  fs.writeFileSync(path.join(session,'setup.json'),JSON.stringify(c));for(const flag of ['SETUP.READY','PREFLIGHT.OK'])fs.writeFileSync(path.join(session,flag),'START\n');
  const pin='pin-'+index++;fs.writeFileSync(path.join(temp,pin),'frozen');
  const o={root:temp,session,pins:[{path:pin,sha256:sha('frozen')}],setupSha256:sha(JSON.stringify(c)),purpose:'offline_validation',inspect:async()=>state};
  const deps={now:()=>now,monotonic:()=>100,alive:()=>{}};
  return {session,c,s,f,state,write,o,deps,pin,guard:()=>seams.recordingGuard(o,deps)};
}
test('recording guard requires frozen setup, real flags, both preflight passes and fresh two-window inspection',async()=>{
  const v=fixture();let calls=0;v.o.inspect=async()=>{calls++;return v.state;};const g=v.guard();assert.equal(await g(),true);assert.equal(await g(),true);assert.equal(calls,2);
});
test('guard rechecks pins, setup, both PIDs, timestamps and window identity every request and fails closed',async()=>{
  for(const mode of ['pin','setup','status','config','ready','preflight','dead','pidchange','samepid','window','permission','duplicate','clock','expired','flag']){
    const v=fixture(),g=v.guard();await g();
    if(mode==='pin')fs.writeFileSync(path.join(temp,v.pin),'change');
    if(mode==='setup')fs.appendFileSync(path.join(v.session,'setup.json'),' ');
    if(mode==='status')v.s.status='media-validated';
    if(mode==='config')v.s.config.audio=true;
    if(mode==='ready')v.f.both_ready_at=new Date(Date.now()+100000).toISOString();
    if(mode==='preflight')v.s.recordings.preflight.screen.decode='FAIL';
    if(mode==='dead')v.deps.alive=()=>{throw Error('ESRCH');};
    if(mode==='pidchange')v.f.camera_pid=10003;
    if(mode==='samepid')v.f.camera_pid=v.f.screen_pid;
    if(mode==='window')v.state.windows[1].kCGWindowOwnerName='Other';
    if(mode==='permission')v.state.allowed=false;
    if(mode==='duplicate')v.state.windows.push(v.state.windows[0]);
    if(mode==='clock')v.deps.now=()=>Date.now()+5000;
    if(mode==='expired'){v.deps.now=()=>Date.now()+100000;v.deps.monotonic=()=>100100;}
    if(mode==='flag')fs.writeFileSync(path.join(v.session,'PREFLIGHT.OK'),'WRONG\n');
    v.write();await assert.rejects(g(),undefined,mode);await assert.rejects(g(),/gate_unavailable/);
  }
});
test('guard rechecks after asynchronous window inspection; missing approvals and unsafe inputs never authorize IO',async()=>{
  const v=fixture();v.o.inspect=async()=>{v.s.status='finished';v.write();return v.state;};await assert.rejects(v.guard()());
  for(const mode of ['preserve','network','scope','hash','symlink']){
    const x=fixture();
    if(mode==='preserve')x.c.preserve_screen_source=true;
    if(mode==='network')x.c.device_requests_allowed=true;
    if(mode==='scope')x.o.purpose='anything';
    if(mode==='hash')x.o.pins[0].sha256='0'.repeat(64);
    if(mode==='symlink'){fs.unlinkSync(path.join(x.session,'setup.json'));fs.symlinkSync(path.join(temp,x.pin),path.join(x.session,'setup.json'));}
    else {fs.writeFileSync(path.join(x.session,'setup.json'),JSON.stringify(x.c));x.o.setupSha256=sha(JSON.stringify(x.c));}
    assert.throws(()=>x.guard());
  }
});
test('upload integration journals attempt durably before one HTTP call; ambiguity prevents second request',async()=>{
  const j=journal(),w=wire(({req})=>req.emit('error',Error('lost response'))),seen=[];
  await assert.rejects(uploadBundle(bundle,{authorization:'runtime_manual_upload',guard:async()=>true,
    journal:r=>{seen.push(r.state);return j.append(r);},exchange:q=>{assert.equal(seen.at(-1),'attempted_unknown');return w.exchange(q);}}),/http_request_error/);
  assert.deepEqual(seen,['attempted_unknown']);assert.equal(w.calls.length,1);j.close();
});
test('complete mock upload composes real HTTP framing, fsynced journal and fresh recording guard for all 77 files',async()=>{
  const v=fixture(),guard=v.guard(),j=journal(),dirs=new Set(['/nand','/nand/apps','/nand/inbox']),files=new Map(),calls=[];
  const exchange=seams.httpExchange(bundle,(options,callback)=>{
    const req=new EventEmitter();req.destroy=()=>{};
    req.end=body=>queueMicrotask(()=>{
      calls.push(options.path);let status=200,value;
      if(options.path==='/api/status')value={wifi_connected:true,ip:'10.0.0.129',storage_base_path:'/nand'};
      else if(options.path.startsWith('/api/files?path=')){
        const p=decodeURIComponent(options.path.split('=')[1]),base='/nand'+(p==='/'?'':p),entries=[];
        for(const [name,is_dir]of [...dirs].map(n=>[n,true]).concat([...files.keys()].map(n=>[n,false])))
          if(path.posix.dirname(name)===base&&name!==base)entries.push({name:path.posix.basename(name),path:name.slice(5),is_dir});
        value={path:p,entries};
      }else if(options.method==='POST'){
        if(options.path==='/api/files/mkdir')dirs.add('/nand'+JSON.parse(body).path);
        else files.set('/nand'+decodeURIComponent(options.path.split('=')[1]),Buffer.from(body));value={ok:true};
      }else {value=files.get('/nand'+options.path.slice(6));if(!value){status=404;value=Buffer.alloc(0);}}
      const bytes=Buffer.isBuffer(value)?value:Buffer.from(JSON.stringify(value));
      const res=new EventEmitter();Object.assign(res,{statusCode:status,httpVersion:'1.1',rawHeaders:['Content-Length',String(bytes.length)],rawTrailers:[],complete:true});
      res.destroy=()=>{};callback(res);res.emit('data',bytes);res.readableEnded=true;res.emit('end');
    });return req;
  });
  try {const r=await uploadBundle(bundle,{authorization:'runtime_manual_upload',guard,journal:j.append,exchange});
    assert.equal(r.files_verified,77);assert.equal(r.requests,calls.length);assert.equal(files.size,77);
    assert.equal(calls.at(-1),'/files'+bundle.files.at(-1).path.slice(5));
    for(const f of bundle.files)assert.equal(sha(files.get(f.path)),f.sha256);
  }finally{j.close();}
});
