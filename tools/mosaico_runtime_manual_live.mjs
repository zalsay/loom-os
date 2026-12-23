// Explicit live entry point; importing is inert. NO legacy runner or Agent calls.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import {spawn} from 'node:child_process';
import {performance} from 'node:perf_hooks';
import {fileURLToPath} from 'node:url';
import {loadBundle,strictJSON,uploadBundle,manualReceiver} from './mosaico_runtime_manual_transport.mjs';
import {createFixedHttpExchange,createDurableJournal,createRecordingGuard} from './mosaico_runtime_manual_io.mjs';

const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const BASE='copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/';
const CANDIDATE=BASE+'2026-10-25-ep04-runtime-manual-prepare-149';
const NONCE='343a39c9b2f4', MANIFEST='38c343451a47554f55a6c4752e389b5294f47e6f3ec171b5ddfa578dbb2f324a';
const CODE=['tools/mosaico_runtime_manual_live.mjs','tools/mosaico_runtime_inspector.m',
  'tools/mosaico_runtime_manual_io.mjs','tools/mosaico_runtime_manual_transport.mjs',
  'tools/mosaico_runtime_manual_check.mjs','tools/mosaico_runtime_stage.mjs','tools/mosaico_runtime_validate.lua',
  'tools/live_capture.py','tools/compress_otty_recording.py'];
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const fail=c=>{throw Error(c);};
const keys=(v,expected)=>v&&Object.keys(v).sort().join(',')===expected.split(',').sort().join(',');
const same=(a,b)=>['dev','ino','size','mtimeMs','ctimeMs','mode','nlink'].every(k=>a[k]===b[k]);
function directory(p) {
  if(typeof p!=='string'||!path.isAbsolute(p)||fs.realpathSync(p)!==p||!fs.lstatSync(p).isDirectory())fail('live_directory');
}
function read(root,rel,privateFile=false) {
  if(typeof rel!=='string'||path.isAbsolute(rel)||rel.includes('\\')||rel.split('/').some(p=>!p||p==='.'||p==='..')||rel.startsWith('.secrets/'))fail('live_path');
  const name=path.join(root,rel);directory(path.dirname(name));
  const fd=fs.openSync(name,fs.constants.O_RDONLY|fs.constants.O_NOFOLLOW);
  try {
    const s=fs.fstatSync(fd);
    if(!s.isFile()||s.nlink!==1||s.size>2*1024*1024||privateFile&&(s.mode&0o777)!==0o600||!same(s,fs.lstatSync(name)))fail('live_file');
    const body=fs.readFileSync(fd);
    if(body.length!==s.size||!same(s,fs.fstatSync(fd))||!same(s,fs.lstatSync(name)))fail('live_changed');
    return {body,stat:s};
  }finally{fs.closeSync(fd);}
}
// No replacement, rename, unlink or retry. A failed publication is retained.
function publish(session,name,value) {
  directory(session);const before=fs.lstatSync(session),body=Buffer.from(JSON.stringify(value)+'\n');
  const fd=fs.openSync(path.join(session,name),fs.constants.O_WRONLY|fs.constants.O_CREAT|fs.constants.O_EXCL|fs.constants.O_NOFOLLOW,0o600);
  try {fs.writeFileSync(fd,body);fs.fsyncSync(fd);}finally{fs.closeSync(fd);}
  const dir=fs.openSync(session,fs.constants.O_RDONLY|fs.constants.O_NOFOLLOW);
  try{fs.fsyncSync(dir);}finally{fs.closeSync(dir);}
  if(before.dev!==fs.lstatSync(session).dev||before.ino!==fs.lstatSync(session).ino)fail('live_directory_changed');
  const v=read(session,name,true);if(!v.body.equals(body))fail('live_publish');return v;
}

// An asynchronous CHILD timeout, not a Promise around synchronous spawnSync.
function inspectProcess(binary,args,start=spawn,timeout=1500) {
  return new Promise((resolve,reject)=>{
    let child,done=false,total=0;const chunks=[];
    const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);if(error){child?.kill('SIGKILL');reject(Error(error));}else resolve(value);};
    const timer=setTimeout(()=>finish('live_inspection_timeout'),timeout);
    try {
      child=start(binary,args.map(String),{stdio:['ignore','pipe','pipe'],shell:false,env:{PATH:'/usr/bin:/bin:/usr/sbin:/sbin',LANG:'C'}});
      child.on('error',()=>finish('live_inspection_failed'));
      child.stderr.on('data',()=>finish('live_inspection_stderr'));
      child.stdout.on('data',b=>{if(!Buffer.isBuffer(b)||total+b.length>65536)return finish('live_inspection_size');total+=b.length;chunks.push(b);});
      child.on('close',code=>{
        if(done)return;
        if(code!==0)return finish('live_inspection_failed');
        try{finish(null,strictJSON(Buffer.concat(chunks),65536));}catch{finish('live_inspection_json');}
      });
    }catch{finish('live_inspection_failed');}
  });
}

function processCheck(state,config,formal,session,anchor) {
  if(!Array.isArray(state?.processes)||!Array.isArray(state.windows)||state.processes.length!==4)fail('live_process_identity');
  const identities=[];
  for(const [i,wid]of [config.window_id,config.camera_window_id].entries()) {
    const windows=state.windows.filter(w=>w.kCGWindowNumber===wid);
    if(windows.length!==1)fail('live_process_identity');
    const owner=windows[0].kCGWindowOwnerPID,proc=state.processes.filter(p=>p.pid===owner);
    if(proc.length!==1||!Number.isInteger(owner)||owner<2||!proc[0].path.startsWith(i===0?'/Applications/Otty.app/Contents/MacOS/':'/System/Applications/QuickTime Player.app/Contents/MacOS/'))fail('live_process_owner');
    identities.push(proc[0]);
  }
  for(const [i,pid]of [formal.screen_pid,formal.camera_pid].entries()) {
    const found=state.processes.filter(p=>p.pid===pid),name=i===0?'OTTY-screen.mov':'MAC-camera.mov';
    const expected=['/usr/sbin/screencapture','-x','-l',String(i===0?config.window_id:config.camera_window_id),'-v','-V',String(config.seconds),path.join(session,'原始素材',name)];
    if(found.length!==1||found[0].path!=='/usr/sbin/screencapture'||JSON.stringify(found[0].argv)!==JSON.stringify(expected))fail('live_recorder_identity');
    const p=found[0],launch=Date.parse(i===0?formal.screen_launch_at:formal.camera_launch_at);
    if(!Number.isSafeInteger(p.start_sec)||!Number.isSafeInteger(p.start_usec)||p.start_usec<0||p.start_usec>=1000000||
      Math.abs((p.start_sec*1000+p.start_usec/1000)-launch)>3000)fail('live_recorder_start');
    identities.push(p);
  }
  if(new Set(identities.map(p=>p.pid)).size!==4||identities.some(p=>!Number.isInteger(p.ppid)||p.ppid<1||!Number.isSafeInteger(p.start_sec)||p.start_sec<1||!Number.isSafeInteger(p.start_usec)))fail('live_process_identity');
  // NSDictionary JSON key order changes between native helper processes.
  const fingerprint=JSON.stringify(identities.map(p=>({pid:p.pid,ppid:p.ppid,start_sec:p.start_sec,start_usec:p.start_usec,path:p.path,argv:p.argv})));
  if(anchor!==undefined&&anchor!==fingerprint)fail('live_process_reused');return fingerprint;
}

export function requiredLiveInputs(root,session) {
  // This helper only lists inputs. It does not approve anything or open a socket.
  directory(root);directory(session);
  const manifest=strictJSON(read(root,CANDIDATE+'/代码证据/runtime-manifest.json').body);
  const local=path.relative(root,session);
  if(!local.startsWith(BASE)||local.split('/').includes('..'))fail('live_session');
  return [...new Set([...CODE,...manifest.files.map(f=>f.path),
    ...manifest.files.map(f=>CANDIDATE+'/代码证据/runtime-source/'+f.path),
    ...['runtime-manifest.json','runtime-validator.lua','manual-artifacts/manual.pending.json','manual-artifacts/scripts/check.lua','manual-artifacts/launcher.json'].map(p=>CANDIDATE+'/代码证据/'+p),
    ...['setup.json','USER.AUTHORIZED.json','代码证据/runtime-inspector'].map(p=>local+'/'+p)])].sort();
}

const production=Object.freeze({root:ROOT,now:Date.now,mono:()=>performance.now(),pause:ms=>new Promise(r=>setTimeout(r,ms)),
  load:loadBundle,http:createFixedHttpExchange,journal:createDurableJournal,gate:createRecordingGuard,inspect:inspectProcess,
  upload:uploadBundle,receiver:manualReceiver,random:()=>crypto.randomBytes(16).toString('hex')});

// No transport, clock, inspector, host, candidate or guard overrides on this API.
export function createLiveRun(session,approvalSha256) {
  if(arguments.length!==2||process.platform!=='darwin'||process.cwd()!==ROOT||
    Object.keys(process.env).some(k=>['NODE_OPTIONS','NODE_PATH','LD_PRELOAD'].includes(k)||k.startsWith('DYLD_')))fail('live_environment');
  return openRun(session,approvalSha256,production);
}
function openRun(session,approvalSha256,deps) {
  directory(deps.root);directory(session);
  const root=deps.root,local=path.relative(root,session);
  if(!local.startsWith(BASE)||!/^2026-\d\d-\d\d-ep04-runtime-[a-z0-9-]+-\d+$/.test(path.basename(session)))fail('live_session');
  if(!/^[a-f0-9]{64}$/.test(approvalSha256))fail('live_approval');
  const approval=read(session,'LIVE-REVIEWED.json',true);
  if(sha(approval.body)!==approvalSha256||read(session,'LIVE.APPROVED',true).body.toString()!==approvalSha256+'\n')fail('live_approval');
  const a=strictJSON(approval.body,2*1024*1024),scope=a.operation_scope;
  if(!keys(a,'schema,session_id,nonce,host,port,operation_scope,setup_sha256,inputs')||a.schema!==1||
    a.session_id!==path.basename(session)||a.nonce!==NONCE||a.host!=='10.0.0.129'||a.port!==80||
    !['runtime_manual_upload','runtime_manual_receive'].includes(scope)||!Array.isArray(a.inputs))fail('live_approval');
  const expected=requiredLiveInputs(root,session);
  if(a.inputs.some(p=>!keys(p,'path,sha256')||!/^[a-f0-9]{64}$/.test(p.sha256))||
    JSON.stringify(a.inputs.map(p=>p.path).sort())!==JSON.stringify(expected))fail('live_inputs');
  for(const p of a.inputs)if(sha(read(root,p.path).body)!==p.sha256)fail('live_pin');
  const setup=read(session,'setup.json'),config=strictJSON(setup.body),auth=strictJSON(read(session,'USER.AUTHORIZED.json',true).body);
  if(sha(setup.body)!==a.setup_sha256||config.operation_scope!==scope||config.device_requests_allowed!==true||
    JSON.stringify(config.task)!==JSON.stringify([process.execPath,path.join(root,'tools/mosaico_runtime_manual_live.mjs'),scope,session]))fail('live_setup');
  if(!keys(auth,'schema,session_id,nonce,scope,actor,observed_at,request')||auth.schema!==1||auth.actor!=='user'||
    auth.session_id!==a.session_id||auth.nonce!==NONCE||auth.scope!==scope||typeof auth.request!=='string'||!auth.request.trim()||auth.request.length>1024||
    !Number.isFinite(Date.parse(auth.observed_at))||Date.parse(auth.observed_at)>deps.now()||deps.now()-Date.parse(auth.observed_at)>900000)fail('live_user_authorization');
  const bundle=deps.load(path.join(root,CANDIDATE));
  if(bundle.nonce!==NONCE||bundle.files.length!==77||bundle.manifest_sha256!==MANIFEST)fail('live_candidate');
  let identity,state='new',failed=false,readyAt,readyMono,confirmedMono,feedbackSnapshot,receiptSnapshot,readySnapshot;
  const staticSnapshots=[['LIVE-REVIEWED.json',approval],['LIVE.APPROVED',read(session,'LIVE.APPROVED',true)]];
  const checkSnapshot=(name,prior)=>{const v=read(session,name,true);if(!same(v.stat,prior.stat)||!v.body.equals(prior.body))fail('live_handoff_changed');};
  const binary=path.join(session,'代码证据/runtime-inspector');
  const recording=deps.gate({root,session,pins:a.inputs,setupSha256:a.setup_sha256,purpose:scope,minimumRemainingMs:10000,
    inspect:async()=>{
      const f=strictJSON(read(session,'session.json').body).recordings.formal;
      const result=await deps.inspect(binary,[config.window_id,config.camera_window_id,f.screen_pid,f.camera_pid]);
      identity=processCheck(result,config,f,session,identity);return result;
    }});
  const guard=async()=>{
    if(failed)fail('live_unavailable');
    for(const [name,snapshot]of staticSnapshots)checkSnapshot(name,snapshot);
    if(readySnapshot)checkSnapshot('CLICK-READY.json',readySnapshot);
    if(feedbackSnapshot)checkSnapshot('USER.CLICK.FEEDBACK.json',feedbackSnapshot);
    if(receiptSnapshot)checkSnapshot('CLICKED.json',receiptSnapshot);
    const result=await recording();
    for(const [name,snapshot]of staticSnapshots)checkSnapshot(name,snapshot);
    if(feedbackSnapshot)checkSnapshot('USER.CLICK.FEEDBACK.json',feedbackSnapshot);
    if(receiptSnapshot)checkSnapshot('CLICKED.json',receiptSnapshot);
    return result;
  };
  const journal=deps.journal(session,'runtime-journal.jsonl');
  const options={authorization:scope,guard,journal:journal.append,exchange:deps.http(bundle)};
  const receiver=scope==='runtime_manual_receive'?deps.receiver(bundle,options):null;
  const challenge=deps.random();
  const step=async(body)=>{if(failed||state==='closed')fail('live_unavailable');try{return await body();}catch(error){failed=true;state='failed';journal.close();throw error;}};
  return Object.freeze({
    upload:()=>step(async()=>{
      if(scope!=='runtime_manual_upload'||state!=='new')fail('live_scope_or_state');state='uploading';
      const r=await deps.upload(bundle,options);await guard();publish(session,'LIVE-RESULT.json',r);state='done';journal.close();return r;
    }),
    baseline:()=>step(async()=>{
      if(scope!=='runtime_manual_receive'||state!=='new')fail('live_scope_or_state');state='baselining';
      const r=await receiver.baseline();await guard();readyAt=deps.now();readyMono=deps.mono();
      const ready={schema:1,session_id:a.session_id,nonce:NONCE,challenge,phase:r.phase,
        ready_at:new Date(readyAt).toISOString(),confirmation_window_ms:120000,approval_sha256:approvalSha256};
      readySnapshot=publish(session,'CLICK-READY.json',ready);state='ready';return ready;
    }),
    confirmUserFeedback:()=>step(async()=>{
      if(state!=='ready'||deps.mono()-readyMono>120000)fail('live_confirmation_expired');await guard();
      feedbackSnapshot=read(session,'USER.CLICK.FEEDBACK.json',true);const f=strictJSON(feedbackSnapshot.body,4096);
      if(!keys(f,'schema,session_id,nonce,challenge,kind,observed_at,feedback')||f.schema!==1||f.session_id!==a.session_id||f.nonce!==NONCE||f.challenge!==challenge||
        f.kind!=='current_user_single_click_feedback'||typeof f.feedback!=='string'||!f.feedback.trim()||f.feedback.length>256||
        !Number.isFinite(Date.parse(f.observed_at))||Date.parse(f.observed_at)<readyAt||Date.parse(f.observed_at)>deps.now()||
        feedbackSnapshot.stat.mtimeMs<readyAt||deps.mono()-readyMono>120000)fail('live_feedback');
      await guard();
      receiptSnapshot=publish(session,'CLICKED.json',{schema:1,session_id:a.session_id,nonce:NONCE,challenge,
        kind:'user_confirmed_single_click',feedback_sha256:sha(feedbackSnapshot.body),
        feedback_observed_at:f.observed_at,receipt_created_at:new Date(deps.now()).toISOString(),physical_touch_at:'not_measured'});
      await guard();await receiver.confirmClick({nonce:NONCE,kind:'user_confirmed_single_click',receipt_sha256:sha(receiptSnapshot.body)});
      await guard();confirmedMono=deps.mono();state='confirmed';return {phase:'click_confirmed',receipt_sha256:sha(receiptSnapshot.body)};
    }),
    receive:()=>step(async()=>{
      if(state!=='confirmed')fail('live_confirmation_required');state='settling';
      while(deps.mono()-confirmedMono<35000){await guard();await deps.pause(Math.min(1000,35000-(deps.mono()-confirmedMono)));}
      await guard();const r=await receiver.receive();await guard();publish(session,'LIVE-RESULT.json',r);state='done';journal.close();return r;
    }),
    waitForFeedback:()=>step(async()=>{
      if(state!=='ready')fail('live_confirmation_required');
      while(deps.mono()-readyMono<=120000){await guard();
        try{fs.lstatSync(path.join(session,'USER.CLICK.FEEDBACK.json'));return true;}catch(e){if(e.code!=='ENOENT')throw e;}
        await deps.pause(250);
      }fail('live_confirmation_expired');
    }),
    close(){if(state==='closed')return;failed=true;state='closed';journal.close();},
  });
}

// Offline seams are never read by the CLI or the production factory.
export const offlineTestOnly=Object.freeze({openRun,inspectProcess,processCheck,publish,read,BASE,CANDIDATE,NONCE,MANIFEST});

if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url)) {
  let run;
  try {
    if(process.argv.length!==4||!['runtime_manual_upload','runtime_manual_receive'].includes(process.argv[2]))fail('live_cli_arguments');
    const session=process.argv[3],digest=read(session,'LIVE.APPROVED',true).body.toString().trim();
    run=createLiveRun(session,digest);
    const scope=strictJSON(read(session,'LIVE-REVIEWED.json',true).body,2*1024*1024).operation_scope;
    if(scope!==process.argv[2])fail('live_cli_scope');
    if(scope==='runtime_manual_upload')console.log(JSON.stringify(await run.upload()));
    else {console.log(JSON.stringify(await run.baseline()));await run.waitForFeedback();
      console.log(JSON.stringify(await run.confirmUserFeedback()));console.log(JSON.stringify(await run.receive()));}
  }catch(error){console.error(/^live_|^gate_|^http_|^journal_|^[a-z_]+$/.test(error.message)?error.message:'live_failed');process.exitCode=1;}
  finally{run?.close();}
}
