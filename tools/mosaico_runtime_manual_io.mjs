// IO building blocks only: no CLI, import-time network, device operation or retry.
// A live entry point must still freeze/authorize its inputs and provide a current
// window inspector. Test injection is never a live authorization mechanism.
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import crypto from 'node:crypto';
import {performance} from 'node:perf_hooks';
import {strictJSON} from './mosaico_runtime_manual_transport.mjs';

const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const fail=code=>{throw Error(code);};
const hashPattern=/^[a-f0-9]{64}$/;
const same=(a,b)=>a.dev===b.dev&&a.ino===b.ino&&a.size===b.size&&a.mtimeMs===b.mtimeMs&&a.ctimeMs===b.ctimeMs;

function canonicalDirectory(root) {
  if(!path.isAbsolute(root)||fs.realpathSync(root)!==root||!fs.lstatSync(root).isDirectory())fail('io_directory');
}
function filename(root,rel) {
  if(typeof rel!=='string'||path.isAbsolute(rel)||rel.split('/').some(p=>!p||p==='.'||p==='..')||rel.includes('\\'))fail('io_path');
  const name=path.join(root,rel);
  if(fs.realpathSync(path.dirname(name))!==path.dirname(name))fail('io_symlink');
  return name;
}
function read(root,rel,limit=2*1024*1024) {
  const name=filename(root,rel), fd=fs.openSync(name,fs.constants.O_RDONLY|fs.constants.O_NOFOLLOW);
  try {
    const a=fs.fstatSync(fd), p=fs.lstatSync(name);
    if(!a.isFile()||a.nlink!==1||a.size>limit||!same(a,p))fail('io_file');
    const b=fs.readFileSync(fd), z=fs.fstatSync(fd);
    if(b.length!==a.size||!same(a,z)||!same(z,fs.lstatSync(name)))fail('io_changed');
    return {body:b,stat:z};
  } finally {fs.closeSync(fd);}
}

function routes(bundle) {
  if(!/^[a-f0-9]{12}$/.test(bundle?.nonce)||bundle.files?.length!==77||!Array.isArray(bundle.directories))fail('io_bundle');
  const files=new Map(), gets=new Set(['/api/status']), mkdir=new Set();
  const root='/nand/inbox/r_'+bundle.nonce, app='/nand/apps/loom_runtime_check_'+bundle.nonce;
  // The core uses this exact namespace. No arbitrary files/Agent/control routes.
  for(const f of bundle.files) {
    if(![root,app].some(p=>f.path?.startsWith(p+'/'))||f.path.split('/').some(p=>p==='.'||p==='..')||
      /[\\\x00-\x20?#%]/.test(f.path)||!Number.isSafeInteger(f.bytes)||f.bytes<1||f.bytes>2*1024*1024||!hashPattern.test(f.sha256))fail('io_bundle');
    gets.add('/files'+f.path.slice(5));
    files.set('/api/files/upload?path='+encodeURIComponent(f.path.slice(5)),f);
  }
  for(const d of ['/nand','/nand/apps','/nand/inbox',...bundle.directories]) {
    if(!['/nand','/nand/apps','/nand/inbox',root,app].includes(d)&&![root,app].some(p=>d.startsWith(p+'/')))fail('io_bundle');
    if(d.split('/').some(p=>p==='.'||p==='..')||/[\\\x00-\x20?#%]/.test(d))fail('io_bundle');
    gets.add('/api/files?path='+encodeURIComponent(d.slice(5)||'/'));
  }
  for(const d of bundle.directories)mkdir.add(JSON.stringify({path:d.slice(5),recursive:false})+'\n');
  if(bundle.directories.some(d=>![root,app].some(p=>d===p||d.startsWith(p+'/'))))fail('io_bundle');
  gets.add('/files'+root.slice(5)+'/started.json');gets.add('/files'+root.slice(5)+'/result.json');
  return q=>{
    if(q?.host!=='10.0.0.129'||q.port!==80||!Number.isInteger(q.responseLimit)||q.responseLimit<1||q.responseLimit>2*1024*1024||
      !Number.isFinite(q.timeoutMs)||q.timeoutMs<=0||q.timeoutMs>5000||!(q.signal instanceof AbortSignal))fail('http_request');
    if(q.method==='GET'&&q.body===undefined&&gets.has(q.url))return;
    if(q.method==='POST'&&Buffer.isBuffer(q.body)) {
      const f=files.get(q.url);
      if(f&&q.body.length===f.bytes&&sha(q.body)===f.sha256)return;
      if(q.url==='/api/files/mkdir'&&q.body.length<=2048&&mkdir.has(q.body.toString('utf8')))return;
    }
    fail('http_route');
  };
}

// The exported production factory has no transport/host/clock override.
export function createFixedHttpExchange(bundle) {return httpExchange(bundle,http.request);}

function httpExchange(bundle,request) {
  const validate=routes(bundle);let busy=false,poisoned=false;
  return async q=>{
    if(busy||poisoned)fail('http_unavailable');
    validate(q);if(q.signal.aborted)fail('http_aborted');busy=true;
    try {return await new Promise((resolve,reject)=>{
      let req,res,timer,done=false,total=0,expected=null;const chunks=[];
      const finish=(error,value)=>{
        if(done)return;done=true;clearTimeout(timer);q.signal.removeEventListener('abort',abort);
        if(error){poisoned=true;res?.destroy();req?.destroy();reject(Error(error));}else resolve(value);
      };
      const abort=()=>finish('http_aborted');q.signal.addEventListener('abort',abort,{once:true});
      timer=setTimeout(()=>finish('http_timeout'),q.timeoutMs);
      try {
        req=request({hostname:'10.0.0.129',port:80,method:q.method,path:q.url,agent:false,
          maxHeaderSize:16384,insecureHTTPParser:false,joinDuplicateHeaders:false,
          headers:{Host:'10.0.0.129',Connection:'close','Accept-Encoding':'identity',
            ...(q.method==='POST'?{'Content-Length':String(q.body.length),'Content-Type':q.url==='/api/files/mkdir'?'application/json':'application/octet-stream'}:{})}},response=>{
          res=response;res.on('error',()=>finish('http_response_error'));
          res.on('aborted',()=>finish('http_truncated'));
          res.on('close',()=>{if(!res.complete||!res.readableEnded)finish('http_truncated');});
          try {
            if(!Number.isInteger(res.statusCode)||res.statusCode<200||res.statusCode>599||
              res.statusCode>=300&&res.statusCode<400||[401,403].includes(res.statusCode)||
              !['1.0','1.1'].includes(res.httpVersion))fail('http_status');
            const h=new Map();let headerBytes=0;
            if(!Array.isArray(res.rawHeaders)||res.rawHeaders.length%2)fail('http_headers');
            for(let i=0;i<res.rawHeaders.length;i+=2){
              const key=res.rawHeaders[i].toLowerCase(),v=res.rawHeaders[i+1];headerBytes+=key.length+v.length+4;
              if(h.has(key)&&['content-length','transfer-encoding','content-encoding'].includes(key))fail('http_framing');
              h.set(key,v);
            }
            if(headerBytes>16384||h.has('content-length')&&h.has('transfer-encoding')||
              h.has('transfer-encoding')&&h.get('transfer-encoding').toLowerCase()!=='chunked'||
              h.has('content-encoding')&&h.get('content-encoding').toLowerCase()!=='identity'||h.has('trailer'))fail('http_framing');
            if(h.has('content-length')){
              if(!/^(0|[1-9]\d*)$/.test(h.get('content-length')))fail('http_framing');
              expected=Number(h.get('content-length'));if(!Number.isSafeInteger(expected)||expected>q.responseLimit)fail('http_size');
            }
            res.on('data',b=>{
              if(done)return;
              if(!Buffer.isBuffer(b)||total+b.length>q.responseLimit||expected!==null&&total+b.length>expected)return finish('http_size');
              total+=b.length;chunks.push(Buffer.from(b));
            });
            res.on('end',()=>{
              if(!res.complete||expected!==null&&total!==expected||res.rawTrailers?.length)return finish('http_truncated');
              finish(null,{status:res.statusCode,body:Buffer.concat(chunks,total)});
            });
          }catch{finish('http_response_rejected');}
        });
        req.on('error',()=>finish('http_request_error'));
        req.on('information',()=>finish('http_information_rejected'));
        req.on('upgrade',(_,socket)=>{socket.destroy();finish('http_upgrade_rejected');});
        if(q.signal.aborted)abort();
        if(done)req.destroy();else req.end(q.body);
      }catch{finish('http_request_error');}
    });}finally{busy=false;}
  };
}

function journalRow(row,pending,next) {
  if(!row||typeof row!=='object'||Array.isArray(row))fail('journal_row');
  const keys=Object.keys(row).sort().join(',');
  if(row.state==='click_confirmed') {
    if(keys!=='nonce,receipt_sha256,state'||pending||!/^[a-f0-9]{12}$/.test(row.nonce)||!hashPattern.test(row.receipt_sha256))fail('journal_row');
    return {pending:null,next};
  }
  if(!Number.isSafeInteger(row.seq)||!['GET','POST'].includes(row.method)||typeof row.url!=='string'||
    row.url.length>2048||!safeJournalURL(row.url)||!Number.isSafeInteger(row.bytes)||row.bytes<0||row.bytes>2*1024*1024)fail('journal_row');
  if(row.state==='attempted_unknown') {
    if(keys!=='bytes,method,seq,sha256,state,url'||pending||row.seq!==next||
      (row.method==='GET'?(row.bytes!==0||row.sha256!==null):!hashPattern.test(row.sha256)))fail('journal_order');
    return {pending:{seq:row.seq,method:row.method,url:row.url},next:next+1};
  }
  if(row.state!=='response'||keys!=='bytes,method,seq,sha256,state,status,url'||!pending||
    !['seq','method','url'].every(k=>pending[k]===row[k])||!hashPattern.test(row.sha256)||
    !Number.isInteger(row.status)||row.status<100||row.status>599)fail('journal_order');
  return {pending:null,next};
}

function safeJournalURL(url) {
  if(['/api/status','/api/files/mkdir'].includes(url))return true;
  let p;
  if(url.startsWith('/files/'))p=url.slice(6);
  else {
    const match=/^\/api\/files(?:\/upload)?\?path=([^&?#]+)$/.exec(url);
    if(!match)return false;
    try{p=decodeURIComponent(match[1]);}catch{return false;}
    if(encodeURIComponent(p)!==match[1])return false;
    if(['/','/apps','/inbox'].includes(p))return url.startsWith('/api/files?');
  }
  return /^\/(?:inbox\/r_[a-f0-9]{12}|apps\/loom_runtime_check_[a-f0-9]{12})(?:\/[A-Za-z0-9_.-]+)*$/.test(p)&&
    !p.split('/').some(s=>s==='.'||s==='..');
}

export function createDurableJournal(root,name) {return durableJournal(root,name,fs);}
function durableJournal(root,name,io) {
  canonicalDirectory(root);const file=filename(root,name);
  const fd=io.openSync(file,fs.constants.O_RDWR|fs.constants.O_CREAT|fs.constants.O_EXCL|fs.constants.O_NOFOLLOW,0o600);
  let closed=false,poisoned=false,content=Buffer.alloc(0),pending=null,next=1,identity;
  function check() {
    const a=io.fstatSync(fd),p=io.lstatSync(file);
    if(!a.isFile()||a.nlink!==1||p.nlink!==1||(a.mode&0o777)!==0o600||!same(a,p)||
      identity&&(a.dev!==identity.dev||a.ino!==identity.ino)||a.size!==content.length)fail('journal_identity');
    const b=Buffer.alloc(a.size);let n=0;
    while(n<b.length){const got=io.readSync(fd,b,n,b.length-n,n);if(got<=0)fail('journal_read');n+=got;}
    if(!b.equals(content)||!same(a,io.fstatSync(fd))||!same(a,io.lstatSync(file)))fail('journal_changed');
    return a;
  }
  try {
    identity=check();io.fsyncSync(fd);
    const dir=io.openSync(path.dirname(file),fs.constants.O_RDONLY|fs.constants.O_NOFOLLOW);
    try{io.fsyncSync(dir);}finally{io.closeSync(dir);}
  }catch(error){io.closeSync(fd);throw error;}
  return Object.freeze({
    append(row) {
      if(closed||poisoned)fail('journal_unavailable');
      try {
        const state=journalRow(row,pending,next),bytes=Buffer.from(JSON.stringify(row)+'\n');
        if(content.length+bytes.length>1024*1024)fail('journal_size');check();
        let n=0;while(n<bytes.length){const got=io.writeSync(fd,bytes,n,bytes.length-n,content.length+n);if(got<=0)fail('journal_write');n+=got;}
        io.fsyncSync(fd);content=Buffer.concat([content,bytes]);check();
        pending=state.pending;next=state.next;return true;
      }catch(error){poisoned=true;throw error;}
    },
    close() {
      if(closed)return;try{if(!poisoned){check();io.fsyncSync(fd);}}finally{closed=true;io.closeSync(fd);}
    },
  });
}

// Snapshot files before the first request, recheck identity+digest every time.
// Inspect must freshly return allowed:true and exact current CG window records;
// the frozen session's past verified_window fields are not a current inspection.
export function createRecordingGuard(options) {return recordingGuard(options,{now:Date.now,monotonic:()=>performance.now(),alive:pid=>process.kill(pid,0)});}
function recordingGuard({root,session,pins,setupSha256,purpose,inspect,minimumRemainingMs=10000},deps) {
  canonicalDirectory(root);canonicalDirectory(session);
  if(!['offline_validation','runtime_manual_upload','runtime_manual_receive'].includes(purpose)||
    !hashPattern.test(setupSha256)||!Array.isArray(pins)||!pins.length||typeof inspect!=='function'||
    !Number.isFinite(minimumRemainingMs)||minimumRemainingMs<1000||minimumRemainingMs>240000)fail('gate_options');
  const frozen=pins.map(p=>{
    if(!hashPattern.test(p.sha256))fail('gate_pin');
    const v=read(root,p.path);if(sha(v.body)!==p.sha256)fail('gate_pin');return {...p,stat:v.stat};
  });
  const setup=read(session,'setup.json');if(sha(setup.body)!==setupSha256)fail('gate_setup');
  const c=strictJSON(setup.body),offline=purpose==='offline_validation';
  if(c.audio!==false||c.device_requests_allowed!==!offline||c.preserve_screen_source===true||
    !Number.isInteger(c.seconds)||c.seconds<15||c.seconds>600||c.camera_source!=='quicktime_window'||
    c.camera_window_owner!=='QuickTime Player'||c.camera_window_title!=='录影'||c.camera_name!=='FaceTime高清相机'||
    !Number.isInteger(c.window_id)||c.window_id<1||!Number.isInteger(c.camera_window_id)||c.camera_window_id<1||c.window_id===c.camera_window_id||
    typeof c.window_title!=='string'||!c.window_title.startsWith('Loom ')||(!offline&&c.operation_scope!==purpose))fail('gate_setup');
  for(const flag of ['SETUP.READY','PREFLIGHT.OK'])if(read(session,flag,64).body.toString()!=='START\n')fail('gate_flag');
  let anchor,failed=false,busy=false;
  const verify=()=>{
    for(const p of frozen){const v=read(root,p.path);if(!same(v.stat,p.stat)||sha(v.body)!==p.sha256)fail('gate_pin_changed');}
    const v=read(session,'setup.json');if(!same(v.stat,setup.stat)||!v.body.equals(setup.body))fail('gate_setup_changed');
    for(const flag of ['SETUP.READY','PREFLIGHT.OK'])if(read(session,flag,64).body.toString()!=='START\n')fail('gate_flag');
    const s=strictJSON(read(session,'session.json',1024*1024).body,1024*1024),f=s.recordings?.formal;
    if(s.status!=='recording'||s.session_id!==path.basename(session)||JSON.stringify(s.config)!==JSON.stringify(c)||
      s.recordings?.preflight?.screen?.decode!=='PASS'||s.recordings?.preflight?.camera?.decode!=='PASS'||!f)fail('gate_recording');
    const now=deps.now(),mono=deps.monotonic(),launch=[f.screen_launch_at,f.camera_launch_at].map(Date.parse),ready=Date.parse(f.both_ready_at),start=Date.parse(f.task_started_at);
    if(![now,mono,...launch,ready,start].every(Number.isFinite)||!launch.every(t=>t<=ready)||ready>start||start>now||
      launch.some(t=>now-t>=c.seconds*1000-minimumRemainingMs))fail('gate_time');
    const pids=[f.screen_pid,f.camera_pid];
    if(pids[0]===pids[1]||pids.some(p=>!Number.isInteger(p)||p<2||p===process.pid))fail('gate_pid');
    pids.forEach(deps.alive);
    const signature=JSON.stringify({launch,ready,start,pids});
    if(!anchor)anchor={now,mono,signature,remaining:Math.min(...launch.map(t=>c.seconds*1000-(now-t)))};
    if(signature!==anchor.signature||mono<anchor.mono||Math.abs((now-anchor.now)-(mono-anchor.mono))>1000||
      mono-anchor.mono>=anchor.remaining-minimumRemainingMs)fail('gate_clock_or_identity');
    return signature;
  };
  return async()=>{
    if(failed||busy)fail('gate_unavailable');busy=true;
    try {
      const signature=verify();let timer,state;
      try{state=await Promise.race([Promise.resolve().then(inspect),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('gate_inspection_timeout')),2000);})]);}
      finally{clearTimeout(timer);}
      if(state?.allowed!==true||!Array.isArray(state.windows))fail('gate_windows');
      for(const [id,owner,title]of [[c.window_id,'Otty',c.window_title],[c.camera_window_id,c.camera_window_owner,c.camera_window_title]]){
        const hits=state.windows.filter(w=>w.kCGWindowNumber===id);
        if(hits.length!==1||hits[0].kCGWindowOwnerName!==owner||hits[0].kCGWindowName!==title||hits[0].kCGWindowLayer!==0)fail('gate_windows');
      }
      if(verify()!==signature)fail('gate_changed');return true;
    }catch(error){failed=true;throw error;}finally{busy=false;}
  };
}

// Explicit offline-only seams. No live entry point exists in this module. A
// future driver must import only the three production factories above.
export const offlineTestOnly=Object.freeze({httpExchange,durableJournal,recordingGuard});
