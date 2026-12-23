// Runtime-only protocol core. No CLI, default network adapter, Agent or legacy runner.
// A future live driver must supply a bounded exchange, durable journal, recording
// and frozen-input guard. This module alone cannot open a socket.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { performance } from 'node:perf_hooks';
import { validateManifest, validateDeviceReport, renderValidator } from './mosaico_runtime_stage.mjs';
import { renderManualCheck } from './mosaico_runtime_manual_check.mjs';

const sha = b => crypto.createHash('sha256').update(b).digest('hex');
const jsonBytes = v => Buffer.from(JSON.stringify(v) + '\n');
const fail = code => { throw new Error(code); };
const bundles = new WeakMap();
const fileURL = p => '/files' + p.slice(5);
const listURL = p => '/api/files?path=' + encodeURIComponent(p.slice(5) || '/');
const uploadURL = p => '/api/files/upload?path=' + encodeURIComponent(p.slice(5));
const parent = p => p.slice(0, p.lastIndexOf('/'));

// Reject duplicate (including escaped) keys, nonfinite numbers, trailing data,
// invalid UTF-8 and excessive nesting before any report/schema interpretation.
export function strictJSON(body, limit = 65536) {
  if (!Buffer.isBuffer(body) || body.length > limit) fail('json_size');
  let text;
  try { text = new TextDecoder('utf-8', {fatal:true}).decode(body); } catch { fail('json_utf8'); }
  let i = 0;
  const ws = () => { while (/[\x20\t\r\n]/.test(text[i] || '\0')) i++; };
  function string() {
    const start = i++;
    while (i < text.length) {
      if (text[i] === '\\') { i += 2; continue; }
      if (text[i++] === '"') return JSON.parse(text.slice(start, i));
    }
    fail('json_string');
  }
  function value(depth) {
    if (depth > 24) fail('json_depth');
    ws();
    if (text[i] === '"') return string();
    if (text[i] === '{') {
      i++; ws(); const result = Object.create(null), seen = new Set();
      if (text[i] === '}') { i++; return result; }
      while (true) {
        ws(); if (text[i] !== '"') fail('json_key');
        const key = string(); if (seen.has(key)) fail('json_duplicate_key'); seen.add(key);
        ws(); if (text[i++] !== ':') fail('json_colon');
        result[key] = value(depth + 1); ws();
        const next = text[i++]; if (next === '}') return result;
        if (next !== ',') fail('json_object');
      }
    }
    if (text[i] === '[') {
      i++; ws(); const result = [];
      if (text[i] === ']') { i++; return result; }
      while (true) {
        result.push(value(depth + 1)); ws();
        const next = text[i++]; if (next === ']') return result;
        if (next !== ',') fail('json_array');
      }
    }
    const token = /^(?:true|false|null|-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?)/.exec(text.slice(i));
    if (!token) fail('json_value');
    i += token[0].length; const result = JSON.parse(token[0]);
    if (typeof result === 'number' && !Number.isFinite(result)) fail('json_number');
    return result;
  }
  const result = value(0); ws(); if (i !== text.length) fail('json_trailing'); return result;
}

function read(root, rel) {
  let p = root;
  for (const part of rel.split('/')) {
    if (!part || part === '.' || part === '..') fail('local_path');
    p = path.join(p, part); const s = fs.lstatSync(p);
    if (s.isSymbolicLink()) fail('local_symlink');
  }
  const a = fs.lstatSync(p);
  if (!a.isFile() || a.nlink !== 1 || a.size > 2 * 1024 * 1024) fail('local_file');
  const b = fs.readFileSync(p), z = fs.lstatSync(p);
  if (a.ino !== z.ino || a.mtimeMs !== z.mtimeMs || a.size !== z.size || b.length !== a.size) fail('local_changed');
  return b;
}

export function loadBundle(session) {
  if (!path.isAbsolute(session) || fs.realpathSync(session) !== session) fail('local_session');
  const root = path.join(session, '代码证据');
  if (fs.realpathSync(root)!==root) fail('local_symlink');
  const manifest = strictJSON(read(root, 'runtime-manifest.json'));
  const frozen = validateManifest(manifest, path.join(root,'runtime-source'), path.join(root,'runtime-validator.lua'));
  const expectedValidator = Buffer.from(renderValidator({id:manifest.id, runtimeRoot:manifest.runtime_root,
    files:manifest.files, requireModules:manifest.require_modules}));
  if (!frozen.validatorBytes.equals(expectedValidator) || manifest.require_modules.length !== 66) fail('validator_changed');
  const artifacts = renderManualCheck(manifest);
  for (const [name, body] of Object.entries(artifacts)) {
    if (!read(root, 'manual-artifacts/' + name).equals(body)) fail('manual_artifact_changed');
  }
  const files = manifest.files.map(f => {
    const body=read(root,'runtime-source/'+f.path);
    if (body.length!==f.bytes || sha(body)!==f.sha256) fail('local_changed');
    return {path:manifest.runtime_root+'/'+f.path,body};
  });
  const app = '/nand/apps/loom_runtime_check_' + manifest.id;
  files.push({path:manifest.validator_device_path,body:frozen.validatorBytes},
    {path:manifest.runtime_root+'/manual-check.json',body:artifacts['manual.pending.json']},
    {path:app+'/scripts/check.lua',body:artifacts['scripts/check.lua']},
    {path:app+'/launcher.json',body:artifacts['launcher.json']});
  const dirs = new Set([manifest.runtime_root,app]);
  for (const f of files) {
    let p = parent(f.path);
    while (p !== '/nand/inbox' && p !== '/nand/apps') { dirs.add(p); p=parent(p); }
  }
  const directories = [...dirs].sort((a,b) => a.split('/').length-b.split('/').length || a.localeCompare(b));
  const metadata = files.map(f => Object.freeze({path:f.path,bytes:f.body.length,sha256:sha(f.body)}));
  const publicBundle = Object.freeze({nonce:manifest.id, files:Object.freeze(metadata),
    directories:Object.freeze(directories), manifest_sha256:manifest.manifest_sha256});
  bundles.set(publicBundle,{manifest,files,directories,app,root:manifest.runtime_root,artifacts});
  return publicBundle;
}

function internal(bundle) { return bundles.get(bundle) || fail('unverified_bundle'); }

class Channel {
  constructor(data, mode, options) {
    if (!options || !['exchange','guard','journal'].every(k => typeof options[k] === 'function')) fail('driver_required');
    if (options.authorization !== 'runtime_manual_' + mode) fail('authorization_required');
    this.o = options; this.data = data; this.requests = 0; this.usedPosts = new Set();
    this.clock = options.monotonicNow || performance.now.bind(performance);
    this.lastTime=-Infinity; this.deadline = this.now() + 240000;
    this.limit = mode === 'upload' ? 400 : 84;
    this.gets = new Set(['/api/status', ...data.files.map(f=>fileURL(f.path)),
      fileURL(data.root+'/started.json'),fileURL(data.root+'/result.json')]);
    if (mode === 'upload') this.gets = new Set([...this.gets,
      ...['/nand','/nand/apps','/nand/inbox',...data.directories].map(listURL)]);
    this.posts = new Map(mode === 'upload' ? data.files.map(f=>[uploadURL(f.path),f.body]) : []);
    this.mkdirBodies = mode === 'upload' ? data.directories.map(p=>jsonBytes({path:p.slice(5),recursive:false})) : [];
  }
  now() {
    const n=this.clock();
    if (!Number.isFinite(n) || n<this.lastTime) fail('clock_invalid');
    this.lastTime=n; return n;
  }
  async request(method, url, body, limit=65536) {
    const postKey = url + ':' + (body ? sha(body) : '');
    if (method === 'GET' ? (!this.gets.has(url) || body !== undefined) :
      method !== 'POST' || !Buffer.isBuffer(body) || this.usedPosts.has(postKey) ||
      !(this.posts.get(url)?.equals(body) || (url === '/api/files/mkdir' && this.mkdirBodies.some(b=>b.equals(body))))) fail('route_rejected');
    if (this.requests >= this.limit || this.now() >= this.deadline) fail('budget_exceeded');
    if (await this.o.guard() !== true) fail('external_guard_failed');
    if (this.now() >= this.deadline) fail('budget_exceeded');
    const seq = ++this.requests;
    // Driver must fsync this metadata before returning. No body is journalled.
    if (await this.o.journal({seq,method,url,state:'attempted_unknown',bytes:body?.length||0,
      sha256:body?sha(body):null}) !== true) fail('journal_failed');
    // A durable journal may take time. Recheck recording/frozen-input guards
    // AFTER it returns and compute the socket timeout from the remaining budget.
    if (await this.o.guard() !== true) fail('external_guard_failed');
    const timeoutMs = Math.min(5000,this.deadline-this.now());
    if (timeoutMs <= 0) fail('budget_exceeded');
    if (method === 'POST') this.usedPosts.add(postKey);
    let timer;
    const controller = new AbortController();
    try {
      const response = await Promise.race([
        this.o.exchange({host:'10.0.0.129',port:80,method,url,body:body?Buffer.from(body):undefined,
          responseLimit:limit,timeoutMs,signal:controller.signal}),
        new Promise((_,reject)=> { timer=setTimeout(()=>{controller.abort();reject(new Error('request_timeout'));},timeoutMs); }),
      ]);
      if (this.now() >= this.deadline) fail('budget_exceeded');
      if (!response || !Buffer.isBuffer(response.body) || response.body.length > limit ||
        !Number.isInteger(response.status) || response.status < 100 || response.status > 599) fail('response_invalid');
      if (await this.o.journal({seq,method,url,state:'response',status:response.status,
        bytes:response.body.length,sha256:sha(response.body)}) !== true) fail('journal_failed');
      if (this.now()>=this.deadline) fail('budget_exceeded');
      return response;
    } finally { clearTimeout(timer); controller.abort(); }
  }
  async get(url, limit) { return this.request('GET',url,undefined,limit); }
  async post(url,body) {
    const r = await this.request('POST',url,body,1024);
    if (r.status !== 200 || strictJSON(r.body,1024)?.ok !== true) fail('post_not_accepted');
  }
  async status() {
    const r=await this.get('/api/status'), s=strictJSON(r.body);
    if (r.status !== 200 || s.wifi_connected !== true || s.ip !== '10.0.0.129' || s.storage_base_path !== '/nand') fail('device_identity');
  }
  async exact(f) {
    const r=await this.get(fileURL(f.path),f.body.length);
    if (r.status !== 200 || !r.body.equals(f.body)) fail('readback_mismatch');
  }
  async listing(p) {
    const r=await this.get(listURL(p)), v=strictJSON(r.body);
    if (r.status !== 200 || v?.path !== (p.slice(5)||'/') || !Array.isArray(v.entries)) fail('listing_invalid');
    const entries=new Map();
    for (const e of v.entries) {
      if (!e || typeof e.name !== 'string' || !e.name || /[/\\\x00-\x1f]/.test(e.name) ||
        ['.','..'].includes(e.name) || e.path !== (p.slice(5)||'')+'/'+e.name || typeof e.is_dir !== 'boolean' || entries.has(e.name)) fail('listing_entry');
      entries.set(e.name,e);
    }
    return entries;
  }
}

export async function uploadBundle(bundle, options) {
  const d=internal(bundle), c=new Channel(d,'upload',options);
  await c.status();
  const root=await c.listing('/nand');
  if (!['apps','inbox'].every(n=>root.get(n)?.is_dir===true)) fail('parent_missing');
  const apps=await c.listing('/nand/apps'), inbox=await c.listing('/nand/inbox');
  if (apps.has(d.app.split('/').at(-1)) || inbox.has(d.root.split('/').at(-1))) fail('namespace_collision');
  for (const p of d.directories) {
    const before=await c.listing(parent(p));
    if (before.has(p.split('/').at(-1))) fail('directory_collision');
    await c.post('/api/files/mkdir',jsonBytes({path:p.slice(5),recursive:false}));
    const after=await c.listing(parent(p));
    if (after.get(p.split('/').at(-1))?.is_dir!==true || (await c.listing(p)).size) fail('directory_not_empty');
  }
  for (const f of d.files) {
    if ((await c.listing(parent(f.path))).has(f.path.split('/').at(-1))) fail('file_collision');
    await c.post(uploadURL(f.path),f.body); await c.exact(f);
  }
  return {phase:'uploaded_not_run',nonce:bundle.nonce,files_verified:77,requests:c.requests,runtime:'not_run'};
}

// Fresh read-only instance. No POST routes. Baseline and confirmation cannot be
// serialized/resumed into another instance, nor reused after a failed operation.
export function manualReceiver(bundle, options) {
  const d=internal(bundle), c=new Channel(d,'receive',options);
  let state='new', ready=0, confirmed=0;
  const clock=()=>c.now();
  return Object.freeze({
    async baseline() {
      if (state!=='new') fail('baseline_once'); state='failed';
      await c.status(); for (const f of d.files) await c.exact(f);
      for (const name of ['started.json','result.json']) {
        if ((await c.get(fileURL(d.root+'/'+name),1024)).status!==404) fail('already_executed_or_unknown');
      }
      ready=clock(); state='ready';
      return {phase:'manual_click_ready',nonce:bundle.nonce,requests:c.requests,confirmation_window_ms:120000};
    },
    async confirmClick(receipt) {
      const wasReady=state==='ready'; state='confirming';
      try {
      if (!wasReady || clock()-ready>120000 || receipt?.nonce!==bundle.nonce ||
        receipt?.kind!=='user_confirmed_single_click' || typeof receipt.receipt_sha256!=='string' ||
        !/^[a-f0-9]{64}$/.test(receipt.receipt_sha256) || await options.guard()!==true) { state='failed'; fail('confirmation_rejected'); }
      if (state!=='confirming' || clock()-ready>120000) fail('confirmation_rejected');
      // The live driver, not this core, creates a real exclusive receipt only
      // after current user feedback. The digest is provenance, not authentication.
      if (await options.journal({state:'click_confirmed',nonce:bundle.nonce,receipt_sha256:receipt.receipt_sha256})!==true) {
        state='failed'; fail('journal_failed');
      }
      if (state!=='confirming' || clock()-ready>120000) fail('confirmation_rejected');
      confirmed=clock(); state='confirmed';
      } catch(error) { state='failed'; throw error; }
    },
    async receive() {
      if (state!=='confirmed') fail('confirmation_required'); state='failed';
      // Nonblocking: caller must wait after confirmation, not before it.
      if (clock()-confirmed<35000) { state='confirmed'; fail('settle_not_elapsed'); }
      const manual=await c.get(fileURL(d.root+'/manual-check.json'),1024);
      if (manual.status!==200) fail('manual_missing');
      const m=strictJSON(manual.body,1024);
      if (Object.keys(m).sort().join(',')!==['schema','nonce','state','code','runtime_boot_requested','install_requested','autostart_requested'].sort().join(',') ||
        m.schema!==1 || m.nonce!==bundle.nonce || m.state!=='COMPLETED' || m.code!=='validator_returned' ||
        m.runtime_boot_requested!==false || m.install_requested!==false || m.autostart_requested!==false) fail('manual_report_rejected');
      const started=await c.get(fileURL(d.root+'/started.json'),1024), s=strictJSON(started.body,1024);
      if (started.status!==200 || Object.keys(s).sort().join(',')!=='boot_started,nonce,phase' ||
        s.nonce!==bundle.nonce || s.phase!=='started' || s.boot_started!==false) fail('started_report_rejected');
      const response=await c.get(fileURL(d.root+'/result.json'),32768);
      if (response.status!==200) fail('result_missing');
      const report=strictJSON(response.body,32768), verdict=validateDeviceReport(report,d.manifest);
      const expectedKeys=['nonce','source_root','runtime_root','validator_path','files_count','syntax','requires',
        'boot_started','status','lvgl_initialized','indev_registered','touch_function_tested','ui_gate','compile_ok','require_ok','marker'];
      const gateKeys=['code','message','touch_availability','lvgl_initialized','indev_registered','touch_function_tested'];
      if (!verdict.ok || Object.keys(report).sort().join(',')!==expectedKeys.sort().join(',') ||
        Object.keys(report.ui_gate).some(k=>!gateKeys.includes(k)) ||
        (report.ui_gate.message!==undefined && (typeof report.ui_gate.message!=='string' || report.ui_gate.message.length>4096)) ||
        report.syntax.some(i=>Object.keys(i).sort().join(',')!=='ok,path') ||
        report.requires.some(i=>Object.keys(i).sort().join(',')!=='module,ok')) fail('validator_report_rejected');
      state='received';
      return {phase:'compile_require_verified',nonce:bundle.nonce,syntax:73,requires:66,
        ui_gate:report.ui_gate.code,touch_function_tested:false,runtime:'not_run',requests:c.requests};
    },
  });
}
