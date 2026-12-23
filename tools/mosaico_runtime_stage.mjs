#!/usr/bin/env node
// Stage the complete Loom Runtime into a unique Mosaico inbox namespace and
// request a compile/require-only validation. This tool never installs it.
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import crypto from 'node:crypto';
import zlib from 'node:zlib';
import { fileURLToPath } from 'node:url';

export const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const DEVICE_HOST = '10.0.0.129';
export const DEVICE_PORT = 80;
export const SOURCE_LIST = 'provision/runtime_files.lua';
export const SUPPORT_FILES = Object.freeze([
  'bootstrap.lua', 'provision/install_initial.lua', SOURCE_LIST,
  'tests/runtime_provision_check.lua',
]);
export const EXPECTED_RUNTIME_COUNT = 69;
export const EXPECTED_FILE_COUNT = EXPECTED_RUNTIME_COUNT + SUPPORT_FILES.length;
export const REQUIRE_SKIP = Object.freeze({
  'main.lua': 'entry point; compile only',
  'update/async_install_worker.lua': 'top-level OTA worker; compile only',
  'system/http/control_worker.lua': 'top-level HTTP worker; compile only',
});
export const MAX_API_BYTES = 256 * 1024;
export const MAX_HTML_BYTES = 1024 * 1024;
export const TOTAL_DEADLINE_MS = 240_000;
export const HTTP_TIMEOUT_MS = 3_000;
export const VALIDATION_WAIT_MS = 90_000;

const sha256 = (bytes) => crypto.createHash('sha256').update(bytes).digest('hex');
const jsonStable = (value) => JSON.stringify(sortObject(value));
function sortObject(value) {
  if (Array.isArray(value)) return value.map(sortObject);
  if (value && typeof value === 'object') return Object.fromEntries(Object.keys(value).sort().map((k) => [k, sortObject(value[k])]));
  return value;
}
const fail = (message) => { throw new Error(message); };

export function safeRelativeLua(value) {
  if (typeof value !== 'string' || value.length === 0 || value.length > 240 || value.includes('\\') || value.startsWith('/') || value.includes('\0')) return false;
  const parts = value.split('/');
  return value.endsWith('.lua') && parts.every((part) => part && part !== '.' && part !== '..' && /^[A-Za-z0-9_.-]+$/.test(part));
}

export function parseRuntimeFiles(luaText) {
  if (typeof luaText !== 'string') fail('runtime_files.lua is not text');
  const uncommented = luaText.replace(/--[^\n]*$/gm, '');
  const match = uncommented.match(/^\s*return\s*\{([\s\S]*?)\}\s*$/);
  if (!match) fail('runtime_files.lua does not match the strict literal-list format');
  const body = match[1];
  const values = [];
  const residue = body.replace(/"([^"\\]*)"/g, (_whole, value) => {
    values.push(value);
    return '';
  });
  if (!/^[\s,]*$/.test(residue)) fail('runtime file list contains non-literal syntax');
  if (values.length !== EXPECTED_RUNTIME_COUNT) fail(`expected ${EXPECTED_RUNTIME_COUNT} runtime paths, found ${values.length}`);
  if (new Set(values).size !== values.length) fail('runtime file list contains duplicate paths');
  for (const value of values) if (!safeRelativeLua(value)) fail(`unsafe runtime path: ${String(value)}`);
  if (!values.includes('main.lua') || !values.includes('update/async_install_worker.lua')) fail('runtime entry skiplist targets are missing');
  return values;
}

function assertNoSymlinkChain(root, relative) {
  let cursor = root;
  const parts = relative.split('/');
  for (const [index, segment] of parts.entries()) {
    cursor = path.join(cursor, segment);
    const st = fs.lstatSync(cursor);
    if (st.isSymbolicLink() || (index === parts.length - 1 ? !st.isFile() : !st.isDirectory())) fail(`source path has an unsafe component: ${relative}`);
  }
}

function assertFrozenRegular(sourceRoot, relative) {
  let cursor = sourceRoot;
  const parts = relative.split('/');
  for (const [index, segment] of parts.entries()) {
    cursor = path.join(cursor, segment);
    const st = fs.lstatSync(cursor);
    if (st.isSymbolicLink() || (index === parts.length - 1 ? !st.isFile() : !st.isDirectory())) fail(`frozen source path is unsafe: ${relative}`);
  }
}

export function makeManifest({ id, files, validatorBytes, runtimePaths }) {
  const core = {
    format: 'loom-runtime-stage-v1', id,
    remote_root: `/inbox/r_${id}`,
    runtime_root: `/nand/inbox/r_${id}`,
    validator_device_path: `/nand/inbox/r_${id}/v.lua`,
    files: files.map(({ path: filePath, bytes, sha256: digest }) => ({ path: filePath, bytes, sha256: digest })),
    validator: { path: '代码证据/runtime-validator.lua', bytes: validatorBytes.length, sha256: sha256(validatorBytes) },
    runtime_paths: [...runtimePaths],
    support_paths: [...SUPPORT_FILES],
    require_modules: runtimePaths.filter((p) => !REQUIRE_SKIP[p]).map((p) => p.slice(0, -4).replaceAll('/', '.')),
    compile_only: Object.entries(REQUIRE_SKIP).map(([path, reason]) => ({ path, reason })),
    total_files: files.length,
  };
  return { ...core, manifest_sha256: sha256(Buffer.from(jsonStable(core))) };
}

export function validateManifest(manifest, sourceRoot, validatorPath) {
  if (!manifest || manifest.format !== 'loom-runtime-stage-v1' || !/^[a-f0-9]{12}$/.test(manifest.id || '')) fail('invalid manifest identity');
  if (manifest.total_files !== EXPECTED_FILE_COUNT || !Array.isArray(manifest.files) || manifest.files.length !== EXPECTED_FILE_COUNT) fail('manifest file count mismatch');
  if (manifest.remote_root !== `/inbox/r_${manifest.id}` || manifest.runtime_root !== `/nand/inbox/r_${manifest.id}` || manifest.validator_device_path !== `/nand/inbox/r_${manifest.id}/v.lua`) fail('manifest path mismatch');
  if (manifest.validator?.path !== '代码证据/runtime-validator.lua') fail('manifest validator path mismatch');
  const rootStat = fs.lstatSync(sourceRoot);
  if (rootStat.isSymbolicLink() || !rootStat.isDirectory()) fail('frozen source root is unsafe');
  const paths = new Set();
  const normalizedFiles = [];
  for (const file of manifest.files) {
    if (!safeRelativeLua(file.path) || paths.has(file.path)) fail('unsafe or duplicate manifest path');
    paths.add(file.path);
    if (!Number.isSafeInteger(file.bytes) || file.bytes < 0 || !/^[a-f0-9]{64}$/.test(file.sha256)) fail('invalid file metadata');
    assertFrozenRegular(sourceRoot, file.path);
    const abs = path.join(sourceRoot, file.path);
    const rel = path.relative(sourceRoot, abs);
    if (rel.startsWith('..') || path.isAbsolute(rel)) fail('manifest path escapes frozen source');
    const bytes = fs.readFileSync(abs);
    if (bytes.length !== file.bytes || sha256(bytes) !== file.sha256) fail(`frozen source changed: ${file.path}`);
    normalizedFiles.push({ path: file.path, bytes: file.bytes, sha256: file.sha256 });
  }
  if (paths.size !== EXPECTED_FILE_COUNT || !SUPPORT_FILES.every((p) => paths.has(p))) fail('manifest file set incomplete');
  const runtimeList = fs.readFileSync(path.join(sourceRoot, SOURCE_LIST), 'utf8');
  const runtimePaths = parseRuntimeFiles(runtimeList);
  const expectedPaths = [...runtimePaths, ...SUPPORT_FILES.filter((p) => !runtimePaths.includes(p))];
  if (JSON.stringify(expectedPaths) !== JSON.stringify(manifest.files.map((f) => f.path))) fail('manifest path set/order differs from frozen runtime list');
  if (JSON.stringify(runtimePaths) !== JSON.stringify(manifest.runtime_paths)) fail('manifest runtime path list mismatch');
  if (JSON.stringify(SUPPORT_FILES) !== JSON.stringify(manifest.support_paths)) fail('manifest support path list mismatch');
  const expectedSkips = Object.entries(REQUIRE_SKIP).map(([path, reason]) => ({ path, reason }));
  if (JSON.stringify(manifest.compile_only) !== JSON.stringify(expectedSkips)) fail('manifest compile-only skiplist mismatch');
  const validatorStat = fs.lstatSync(validatorPath);
  if (validatorStat.isSymbolicLink() || !validatorStat.isFile()) fail('frozen validator path is unsafe');
  const validatorBytes = fs.readFileSync(validatorPath);
  if (validatorBytes.length !== manifest.validator?.bytes || sha256(validatorBytes) !== manifest.validator?.sha256) fail('frozen validator changed');
  const { manifest_sha256, ...core } = manifest;
  if (sha256(Buffer.from(jsonStable(core))) !== manifest_sha256) fail('manifest digest mismatch');
  const expectedModules = runtimePaths.filter((p) => !REQUIRE_SKIP[p]).map((p) => p.slice(0, -4).replaceAll('/', '.'));
  if (JSON.stringify(expectedModules) !== JSON.stringify(manifest.require_modules)) fail('require module list mismatch');
  return { files: normalizedFiles, validatorBytes };
}

export function renderValidator({ id, runtimeRoot, files, requireModules }) {
  const templatePath = path.join(REPO_ROOT, 'tools', 'mosaico_runtime_validate.lua');
  let source = fs.readFileSync(templatePath, 'utf8');
  const values = new Map([
    ['__MOSAICO_NONCE__', JSON.stringify(id)],
    ['__MOSAICO_RUNTIME_ROOT__', JSON.stringify(runtimeRoot)],
    ['__MOSAICO_FILES__', '{' + files.map((item) => JSON.stringify(item.path)).join(',') + '}'],
    ['__MOSAICO_MODULES__', '{' + requireModules.map((item) => JSON.stringify(item)).join(',') + '}'],
  ]);
  for (const [token, value] of values) {
    const count = source.split(token).length - 1;
    if (count !== 1) fail(`validator template requires exactly one ${token}`);
    source = source.replace(token, value);
  }
  if (/__MOSAICO_[A-Z_]+__/.test(source)) fail('validator template has unresolved placeholders');
  return source;
}

function mkdirExclusive(dir) { fs.mkdirSync(dir, { recursive: false }); }
function ensureAbsoluteDirectory(session) {
  if (!path.isAbsolute(session) || path.resolve(session) !== session) fail('session path must be absolute and normalized');
  const st = fs.lstatSync(session);
  if (st.isSymbolicLink() || !st.isDirectory()) fail('session must be a real existing directory');
}

export function prepareSession(session) {
  ensureAbsoluteDirectory(session);
  const evidence = path.join(session, '代码证据');
  if (fs.existsSync(evidence)) {
    const evidenceStat = fs.lstatSync(evidence);
    if (evidenceStat.isSymbolicLink() || !evidenceStat.isDirectory()) fail('代码证据 is not a real directory');
  } else fs.mkdirSync(evidence, { recursive: false });
  const sourceRoot = path.join(evidence, 'runtime-source');
  mkdirExclusive(sourceRoot);
  const runtimeListBytes = fs.readFileSync(path.join(REPO_ROOT, SOURCE_LIST));
  const runtimePaths = parseRuntimeFiles(runtimeListBytes.toString('utf8'));
  const sourcePaths = [...runtimePaths, ...SUPPORT_FILES.filter((p) => !runtimePaths.includes(p))];
  if (sourcePaths.length !== EXPECTED_FILE_COUNT) fail('unexpected source file count');
  const files = [];
  for (const relative of sourcePaths) {
    assertNoSymlinkChain(REPO_ROOT, relative);
    const bytes = fs.readFileSync(path.join(REPO_ROOT, relative));
    const target = path.join(sourceRoot, relative);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, bytes, { flag: 'wx', mode: 0o600 });
    files.push({ path: relative, bytes: bytes.length, sha256: sha256(bytes) });
  }
  const id = crypto.randomBytes(6).toString('hex');
  const runtimeRoot = `/nand/inbox/r_${id}`;
  const requireModules = runtimePaths.filter((p) => !REQUIRE_SKIP[p]).map((p) => p.slice(0, -4).replaceAll('/', '.'));
  const validatorBytes = Buffer.from(renderValidator({ id, runtimeRoot, files, requireModules }));
  const validatorPath = path.join(evidence, 'runtime-validator.lua');
  fs.writeFileSync(validatorPath, validatorBytes, { flag: 'wx', mode: 0o600 });
  const manifest = makeManifest({ id, files, validatorBytes, runtimePaths });
  fs.writeFileSync(path.join(evidence, 'runtime-manifest.json'), `${jsonStable(manifest)}\n`, { flag: 'wx', mode: 0o600 });
  const report = {
    format: 'loom-runtime-stage-report-v1', id, phase: 'prepared',
    source_root: sourceRoot, runtime_root: runtimeRoot, remote_root: `/inbox/r_${id}`,
    validator_device_path: manifest.validator_device_path,
    files_count: files.length, manifest_sha256: manifest.manifest_sha256,
    assistant_replies: [],
    files: files.map(({ path: filePath, bytes, sha256: digest }) => ({ path: filePath, bytes, sha256: digest })),
    upload_state: 'not_attempted', request_text_path: path.join(session, '日志', 'runtime-stage-request.txt'),
    validator_entry: { path: manifest.validator_device_path, bytes: manifest.validator.bytes, sha256: manifest.validator.sha256, upload: 'not_attempted', readback: 'not_attempted' },
    report_path: path.join(session, '日志', 'runtime-stage.json'),
    prepared_report_path: path.join(evidence, 'runtime-stage-prepared.json'),
    server_tool_allowlist: 'not_enforced_by_legacy_agent', boot_started: false,
  };
  fs.writeFileSync(report.prepared_report_path, `${jsonStable(report)}\n`, { flag: 'wx', mode: 0o600 });
  return report;
}

export function validateDeviceReport(report, manifest) {
  if (!report || report.nonce !== manifest.id || report.runtime_root !== manifest.runtime_root || report.validator_path !== manifest.validator_device_path || report.source_root !== manifest.runtime_root) return { ok: false, reason: 'report identity/path mismatch' };
  if (report.files_count !== EXPECTED_FILE_COUNT || !Array.isArray(report.syntax) || report.syntax.length !== EXPECTED_FILE_COUNT) return { ok: false, reason: 'syntax result count mismatch' };
  if (!Array.isArray(report.requires) || report.requires.length !== manifest.require_modules.length) return { ok: false, reason: 'require result count mismatch' };
  const syntaxPaths = report.syntax.map((item) => item?.path);
  const expectedPaths = manifest.files.map((file) => file.path);
  if (JSON.stringify(syntaxPaths) !== JSON.stringify(expectedPaths) || report.syntax.some((item) => item.ok !== true)) return { ok: false, reason: 'syntax results incomplete or failed' };
  const modules = report.requires.map((item) => item?.module);
  if (JSON.stringify(modules) !== JSON.stringify(manifest.require_modules) || report.requires.some((item) => item.ok !== true)) return { ok: false, reason: 'require results incomplete or failed' };
  const gate = report.ui_gate;
  const touchGateValid = gate?.code === 'READY_FOR_SEPARATE_UI_TEST'
    ? gate.touch_availability === 'available'
    : gate?.code === 'BLOCKED' && ['unavailable', 'unknown'].includes(gate.touch_availability);
  if (report.boot_started !== false || report.status !== 'COMPILE_REQUIRE_ONLY' || report.marker !== `LOOM ${manifest.id} COMPILE_REQUIRE_ONLY`
      || !touchGateValid || gate.lvgl_initialized !== false || gate.indev_registered !== false || gate.touch_function_tested !== false
      || report.lvgl_initialized !== false || report.indev_registered !== false || report.touch_function_tested !== false
      || report.compile_ok !== true || report.require_ok !== true) return { ok: false, reason: 'unexpected validator gate/report status' };
  return gate.code === 'READY_FOR_SEPARATE_UI_TEST'
    ? { ok: true, reason: 'complete compile/require evidence; touch handle is available for a separately authorized UI test' }
    : { ok: true, reason: 'complete compile/require evidence; touch availability is blocked or unknown' };
}

function skipJsString(source, start) {
  const quote = source[start];
  for (let i = start + 1; i < source.length; i += 1) {
    if (source[i] === '\\') { i += 1; continue; }
    if (source[i] === quote) return i + 1;
  }
  return -1;
}

function skipJsTrivia(source, start) {
  if (source[start] === '/' && source[start + 1] === '/') {
    const end = source.indexOf('\n', start + 2);
    return end < 0 ? source.length : end + 1;
  }
  if (source[start] === '/' && source[start + 1] === '*') {
    const end = source.indexOf('*/', start + 2);
    return end < 0 ? -1 : end + 2;
  }
  return start;
}

function findMatchingDelimiter(source, openIndex) {
  const pairs = { '(': ')', '[': ']', '{': '}' };
  const open = source[openIndex];
  if (!pairs[open]) return -1;
  const stack = [pairs[open]];
  for (let i = openIndex + 1; i < source.length;) {
    if (source[i] === "'" || source[i] === '"' || source[i] === '`') {
      const next = skipJsString(source, i);
      if (next < 0) return -1;
      i = next;
      continue;
    }
    const next = skipJsTrivia(source, i);
    if (next < 0) return -1;
    if (next !== i) { i = next; continue; }
    if (pairs[source[i]]) stack.push(pairs[source[i]]);
    else if (source[i] === ')' || source[i] === ']' || source[i] === '}') {
      if (stack.pop() !== source[i]) return -1;
      if (!stack.length) return i;
    }
    i += 1;
  }
  return -1;
}

function splitTopLevel(source, separator = ',') {
  const parts = [];
  const pairs = { '(': ')', '[': ']', '{': '}' };
  const stack = [];
  let start = 0;
  for (let i = 0; i < source.length;) {
    if (source[i] === "'" || source[i] === '"' || source[i] === '`') {
      const next = skipJsString(source, i);
      if (next < 0) return null;
      i = next;
      continue;
    }
    const next = skipJsTrivia(source, i);
    if (next < 0) return null;
    if (next !== i) { i = next; continue; }
    if (pairs[source[i]]) stack.push(pairs[source[i]]);
    else if (source[i] === ')' || source[i] === ']' || source[i] === '}') {
      if (stack.pop() !== source[i]) return null;
    } else if (source[i] === separator && stack.length === 0) {
      parts.push(source.slice(start, i));
      start = i + 1;
    }
    i += 1;
  }
  if (stack.length) return null;
  parts.push(source.slice(start));
  return parts;
}

function findTopLevelColon(source) {
  const pairs = { '(': ')', '[': ']', '{': '}' };
  const stack = [];
  for (let i = 0; i < source.length;) {
    if (source[i] === "'" || source[i] === '"' || source[i] === '`') {
      const next = skipJsString(source, i);
      if (next < 0) return -1;
      i = next;
      continue;
    }
    const next = skipJsTrivia(source, i);
    if (next < 0) return -1;
    if (next !== i) { i = next; continue; }
    if (pairs[source[i]]) stack.push(pairs[source[i]]);
    else if (source[i] === ')' || source[i] === ']' || source[i] === '}') {
      if (stack.pop() !== source[i]) return -1;
    } else if (source[i] === ':' && stack.length === 0) return i;
    i += 1;
  }
  return -1;
}

function parseObjectProperties(expression) {
  const trimmed = expression.trim();
  if (!trimmed.startsWith('{') || findMatchingDelimiter(trimmed, 0) !== trimmed.length - 1) return null;
  const entries = splitTopLevel(trimmed.slice(1, -1));
  if (!entries) return null;
  const properties = new Map();
  for (const entry of entries) {
    const text = entry.trim();
    if (!text) continue;
    const colon = findTopLevelColon(text);
    const rawKey = (colon < 0 ? text : text.slice(0, colon)).trim();
    const quotedKey = /^(["'])(.*?)\1$/.exec(rawKey);
    const key = quotedKey ? quotedKey[2] : rawKey;
    if (!/^[A-Za-z_$][\w$]*$/.test(key) && !quotedKey) continue;
    if (properties.has(key)) return null;
    properties.set(key, colon < 0 ? '' : text.slice(colon + 1).trim());
  }
  return properties;
}

function callArgumentsAt(source, openParen) {
  const pairs = { '(': ')', '[': ']', '{': '}' };
  const stack = [];
  const args = [];
  let start = openParen + 1;
  for (let i = start; i < source.length;) {
    if (source[i] === "'" || source[i] === '"' || source[i] === '`') {
      const next = skipJsString(source, i);
      if (next < 0) return null;
      i = next;
      continue;
    }
    const next = skipJsTrivia(source, i);
    if (next < 0) return null;
    if (next !== i) { i = next; continue; }
    if (pairs[source[i]]) stack.push(pairs[source[i]]);
    else if (source[i] === ')' || source[i] === ']' || source[i] === '}') {
      if (stack.length) {
        if (stack.pop() !== source[i]) return null;
      } else if (source[i] === ')') {
        if (i > start || args.length) args.push(source.slice(start, i));
        return args;
      } else return null;
    } else if (source[i] === ',' && stack.length === 0) {
      args.push(source.slice(start, i));
      start = i + 1;
    }
    i += 1;
  }
  return null;
}

function endpointCalls(source, endpoint) {
  const escaped = endpoint.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const literalPattern = new RegExp("([\\\"'`])" + escaped + "\\1", 'g');
  const calls = [];
  for (const match of source.matchAll(literalPattern)) {
    const prefix = source.slice(0, match.index);
    const callee = /([A-Za-z_$][\w$]*)\s*\(\s*$/.exec(prefix);
    if (!callee) continue;
    const args = callArgumentsAt(source, prefix.lastIndexOf('('));
    if (!args || args.length < 2 || !args[0].includes(match[0])) continue;
    const options = parseObjectProperties(args[1]);
    if (options) calls.push({ endpoint, offset: match.index, options, source });
  }
  return calls;
}

function staticPost(value) {
  const text = value?.trim();
  return Boolean(text && /(["'`])POST\1/.test(text) && /^(["'`])POST\1$/.test(text));
}

function functionBodyContaining(source, offset) {
  const pattern = /(?:async\s+)?function(?:\s+[A-Za-z_$][\w$]*)?\s*\([^)]*\)\s*\{/g;
  let match;
  let best = null;
  while ((match = pattern.exec(source))) {
    const open = match.index + match[0].lastIndexOf('{');
    const close = findMatchingDelimiter(source, open);
    if (close > offset && open < offset && (!best || close - open < best.close - best.open)) best = { open, close };
  }
  return best;
}

function hasLocalPathObject(source, callOffset, variable) {
  const scope = functionBodyContaining(source, callOffset);
  if (!scope) return false;
  const prefix = source.slice(scope.open + 1, callOffset);
  const declaration = /\b(?:let|const|var)\s+([A-Za-z_$][\w$]*)\s*=\s*\{/g;
  let match;
  while ((match = declaration.exec(prefix))) {
    if (match[1] !== variable) continue;
    const open = match.index + match[0].lastIndexOf('{');
    const close = findMatchingDelimiter(prefix, open);
    if (close < 0) continue;
    const properties = parseObjectProperties(prefix.slice(open, close + 1));
    if (properties?.has('path')) return true;
  }
  return false;
}

export function assertFrontendFileContract(html, scriptTexts) {
  const sources = [...html.matchAll(/<script\b[^>]*\bsrc=["']([^"']+)["'][^>]*>/gi)].map((m) => m[1]);
  const inlineCount = [...html.matchAll(/<script\b(?![^>]*\bsrc=)[^>]*>[\s\S]*?<\/script\s*>/gi)].length;
  if ((!sources.length && !inlineCount) || !scriptTexts.length) fail('served UI has no inspectable scripts');
  const calls = scriptTexts.flatMap((text) => [
    ...endpointCalls(text, '/api/files?path='),
    ...endpointCalls(text, '/api/files/upload?path='),
    ...endpointCalls(text, '/api/files/mkdir'),
  ]);
  const fileList = calls.some((call) => call.endpoint === '/api/files?path=');
  const upload = calls.some((call) => call.endpoint === '/api/files/upload?path='
    && staticPost(call.options.get('method'))
    && /^[A-Za-z_$][\w$]*$/.test(call.options.get('body') || '')
    && !/^(?:null|true|false|undefined|NaN)$/.test(call.options.get('body') || ''));
  // Require POST and JSON.stringify(path-bearing local object) in the same
  // endpoint call, and prove that the object is initialized in that function.
  const mkdir = calls.some((call) => {
    if (call.endpoint !== '/api/files/mkdir' || !staticPost(call.options.get('method'))) return false;
    const body = /^JSON\.stringify\s*\(\s*([A-Za-z_$][\w$]*)\s*\)$/.exec(call.options.get('body') || '');
    return Boolean(body && hasLocalPathObject(call.source, call.offset, body[1]));
  });
  if (!fileList || !upload || !mkdir) fail('served frontend does not prove expected list/raw-upload/mkdir contract');
  return { script_count: sources.length + inlineCount, file_list: true, raw_upload: true, mkdir_json: true };
}

export function oneShotState() {
  let state = 'not_attempted';
  return {
    get state() { return state; },
    before() { if (state !== 'not_attempted') fail('POST is single-shot; refusing retry'); state = 'attempted_unknown'; },
    accepted() { if (state !== 'attempted_unknown') fail('POST acceptance without an attempt'); state = 'accepted'; },
  };
}

export function writeResponseConfirmed(status, payload) {
  return Number.isInteger(status) && status >= 200 && status < 300 && payload?.ok === true;
}

export function redactAssistantText(text) {
  return String(text).replace(/((?:api[_-]?key|token|password|passwd|secret)\s*[=:]\s*)([^\s,;"']+)/gi, '$1[REDACTED]');
}

function createDeadline(started = Date.now()) { return { started, until: started + TOTAL_DEADLINE_MS, remaining() { return Math.max(0, this.until - Date.now()); }, check() { if (this.remaining() <= 0) fail('240-second total deadline exceeded'); } }; }

function requestOnce(urlPath, { method = 'GET', headers = {}, body = null, maxBytes = MAX_API_BYTES, expectedStatuses } = {}, deadline) {
  deadline.check();
  return new Promise((resolve, reject) => {
    let settled = false;
    let size = 0;
    const chunks = [];
    const timeout = Math.min(HTTP_TIMEOUT_MS, deadline.remaining());
    let timer;
    const finish = (error, value) => { if (settled) return; settled = true; if (timer) clearTimeout(timer); if (error) reject(error); else resolve(value); };
    const requestHeaders = { 'Connection': 'close', ...headers };
    if (body !== null) requestHeaders['Content-Length'] = String(Buffer.byteLength(body));
    const req = http.request({ hostname: DEVICE_HOST, port: DEVICE_PORT, path: urlPath, method, headers: requestHeaders, agent: false }, (res) => {
      if (res.statusCode >= 300 && res.statusCode < 400) { res.destroy(); finish(new Error('redirect refused')); return; }
      res.on('data', (chunk) => { size += chunk.length; if (size > maxBytes) { res.destroy(new Error('response size limit exceeded')); return; } chunks.push(chunk); });
      res.on('end', () => {
        const bytes = Buffer.concat(chunks);
        if (expectedStatuses && !expectedStatuses.includes(res.statusCode)) finish(new Error(`HTTP ${res.statusCode} unexpected`));
        else if (!expectedStatuses && (res.statusCode < 200 || res.statusCode >= 300)) finish(new Error(`HTTP ${res.statusCode}`));
        else finish(null, { status: res.statusCode, headers: res.headers, bytes });
      });
      res.on('error', (error) => finish(error));
    });
    timer = setTimeout(() => { req.destroy(new Error('HTTP 3-second timeout')); finish(new Error('HTTP 3-second timeout')); }, timeout);
    req.on('error', (error) => finish(error));
    if (body !== null && Buffer.byteLength(body) > 0) req.write(body);
    req.end();
  });
}

function decodeBody(response, limit = MAX_API_BYTES) {
  let bytes = response.bytes;
  const encoding = String(response.headers['content-encoding'] || '').toLowerCase();
  if (encoding === 'gzip') bytes = zlib.gunzipSync(bytes);
  else if (encoding === 'deflate') bytes = zlib.inflateSync(bytes);
  else if (encoding === 'br') bytes = zlib.brotliDecompressSync(bytes);
  else if (encoding && encoding !== 'identity') fail(`unsupported content-encoding: ${encoding}`);
  if (bytes.length > limit) fail('decoded response size limit exceeded');
  return bytes;
}
function parseJsonResponse(response) { return JSON.parse(decodeBody(response).toString('utf8')); }
function encodePath(value) { return encodeURIComponent(value); }
function ensureStatus(status) { if (!status || status.ip !== DEVICE_HOST || status.storage_base_path !== '/nand') fail('device identity/storage base mismatch'); }

function loadCheckpoint(reportPath) {
  const st = fs.lstatSync(reportPath);
  if (st.isSymbolicLink() || !st.isFile()) fail('stage report path is unsafe');
  return JSON.parse(fs.readFileSync(reportPath, 'utf8'));
}
function saveCheckpoint(reportPath, report) {
  const st = fs.lstatSync(reportPath);
  if (st.isSymbolicLink() || !st.isFile()) fail('stage report path is unsafe');
  fs.writeFileSync(reportPath, `${jsonStable(report)}\n`, { flag: 'w', mode: 0o600 });
}

async function getFrontendContract(deadline) {
  const home = await requestOnce('/', { maxBytes: MAX_HTML_BYTES }, deadline);
  const html = decodeBody(home, MAX_HTML_BYTES).toString('utf8');
  const scriptUrls = [...html.matchAll(/<script\b[^>]*\bsrc=["']([^"']+)["'][^>]*>/gi)].map((m) => m[1]);
  const texts = [...html.matchAll(/<script\b(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script\s*>/gi)].map((m) => m[1]);
  for (const source of scriptUrls) {
    const url = new URL(source, `http://${DEVICE_HOST}/`);
    if (url.origin !== `http://${DEVICE_HOST}`) continue;
    const response = await requestOnce(`${url.pathname}${url.search}`, { maxBytes: MAX_API_BYTES }, deadline);
    texts.push(decodeBody(response).toString('utf8'));
  }
  return assertFrontendFileContract(html, texts);
}

function entriesByName(reply) {
  if (!reply || !Array.isArray(reply.entries)) fail('invalid /api/files listing');
  return new Map(reply.entries.map((entry) => [entry.name, entry]));
}
function assertOkJson(response) { const data = parseJsonResponse(response); if (!writeResponseConfirmed(response.status, data)) fail('write response did not confirm HTTP success and ok:true'); return data; }

async function postJsonOnce(url, body, label, attempt, reportPath, report, deadline) {
  const evidence = { label, url, state: 'not_attempted' };
  (report.post_attempts ||= []).push(evidence);
  attempt.before(); evidence.state = attempt.state; saveCheckpoint(reportPath, report);
  const response = await requestOnce(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: Buffer.from(JSON.stringify(body)), maxBytes: MAX_API_BYTES }, deadline);
  assertOkJson(response);
  attempt.accepted(); evidence.state = attempt.state; saveCheckpoint(reportPath, report);
}

function buildAgentRequest(id, validatorDevicePath) {
  return `只调用一次工具 lua_run_script，参数必须精确为 {"path":${JSON.stringify(validatorDevicePath)},"timeout_ms":10000}，不要调用任何其他工具。脚本仅对已上传的 Loom Runtime 源码执行语法编译及安全模块 require 检查，不启动 main.lua、bootstrap.lua、installer、OTA worker，不安装、不激活、不写 state.json、不重启、不刷机、不操作硬件。脚本会在唯一目录写 started.json 与 result.json；若已有同名结果则拒绝覆盖。请原样返回工具输出。验证 nonce=${id}。`;
}

function captureWebim(socket, expectedChat, report, reportPath) {
  const add = (raw) => {
    let msg;
    try { msg = JSON.parse(typeof raw === 'string' ? raw : Buffer.from(raw).toString('utf8')); } catch { return; }
    if (msg?.chat_id !== expectedChat || msg?.role !== 'assistant') return;
    const text = typeof msg.text === 'string' ? msg.text : typeof msg.content === 'string' ? msg.content : '';
    if (!text || report.assistant_replies.length >= 20) return;
    report.assistant_replies.push({ seq: Number.isSafeInteger(msg.seq) ? msg.seq : null, text: redactAssistantText(Buffer.from(text).subarray(0, 4096).toString('utf8')) });
    saveCheckpoint(reportPath, report);
  };
  socket.addEventListener('message', (event) => {
    if (typeof event.data === 'string') add(event.data);
    else if (event.data instanceof ArrayBuffer) add(Buffer.from(event.data));
    else if (ArrayBuffer.isView(event.data)) add(Buffer.from(event.data.buffer, event.data.byteOffset, event.data.byteLength));
    else if (event.data?.text) event.data.text().then(add).catch(() => {});
  });
}

async function openWebim(id, report, reportPath, deadline) {
  if (typeof WebSocket !== 'function') fail('Node 24 WebSocket unavailable');
  const chatId = crypto.randomUUID();
  report.webim_chat_id = chatId;
  const socket = new WebSocket(`ws://${DEVICE_HOST}/ws/webim`);
  const remaining = Math.min(HTTP_TIMEOUT_MS, deadline.remaining());
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => { try { socket.close(); } catch {} reject(new Error('WebIM websocket open timeout')); }, remaining);
    socket.addEventListener('open', () => { clearTimeout(timer); resolve(); }, { once: true });
    socket.addEventListener('error', () => { clearTimeout(timer); try { socket.close(); } catch {} reject(new Error('WebIM websocket handshake failed')); }, { once: true });
  });
  captureWebim(socket, chatId, report, reportPath);
  socket.send(JSON.stringify({ type: 'hello', chat_id: chatId }));
  await new Promise((resolve) => setTimeout(resolve, 100));
  return { socket, chatId };
}

export async function runSession(session) {
  ensureAbsoluteDirectory(session);
  const evidence = path.join(session, '代码证据');
  const evidenceStat = fs.lstatSync(evidence);
  if (evidenceStat.isSymbolicLink() || !evidenceStat.isDirectory()) fail('代码证据 path is unsafe');
  const sourceRoot = path.join(evidence, 'runtime-source');
  const manifestPath = path.join(evidence, 'runtime-manifest.json');
  const validatorPath = path.join(evidence, 'runtime-validator.lua');
  const manifestStat = fs.lstatSync(manifestPath);
  if (manifestStat.isSymbolicLink() || !manifestStat.isFile()) fail('runtime manifest path is unsafe');
  const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  const frozen = validateManifest(manifest, sourceRoot, validatorPath);
  const report = loadCheckpoint(path.join(evidence, 'runtime-stage-prepared.json'));
  if (report.id !== manifest.id || report.manifest_sha256 !== manifest.manifest_sha256 || report.phase !== 'prepared' || report.files_count !== EXPECTED_FILE_COUNT || report.runtime_root !== manifest.runtime_root || report.remote_root !== manifest.remote_root || report.validator_device_path !== manifest.validator_device_path || JSON.stringify(report.files) !== JSON.stringify(manifest.files)) fail('prepare report mismatch');
  if (report.validator_entry?.path !== manifest.validator_device_path || report.validator_entry?.bytes !== manifest.validator.bytes || report.validator_entry?.sha256 !== manifest.validator.sha256) fail('prepared validator metadata mismatch');
  if (report.upload_state !== 'not_attempted') fail('run requires unattempted upload state');
  const logDir = path.join(session, '日志');
  const logStat = fs.lstatSync(logDir);
  if (logStat.isSymbolicLink() || !logStat.isDirectory()) fail('日志 is missing or unsafe; capture must create it first');
  const reportPath = path.join(logDir, 'runtime-stage.json');
  if (fs.existsSync(reportPath)) fail('runtime-stage.json already exists; refusing duplicate run');
  fs.writeFileSync(reportPath, `${jsonStable(report)}\n`, { flag: 'wx', mode: 0o600 });
  const deadline = createDeadline();
  let socket;
  try {
    report.phase = 'checking_device'; saveCheckpoint(reportPath, report);
    const contract = await getFrontendContract(deadline);
    report.frontend_contract = contract;
    const status = parseJsonResponse(await requestOnce('/api/status', {}, deadline)); ensureStatus(status);
    report.device_identity = { ip: status.ip, storage_base_path: status.storage_base_path };
    const inbox = entriesByName(parseJsonResponse(await requestOnce(`/api/files?path=${encodePath('/inbox')}`, {}, deadline)));
    const rootEntries = entriesByName(parseJsonResponse(await requestOnce(`/api/files?path=${encodePath('/')}`, {}, deadline)));
    if (rootEntries.get('inbox')?.is_dir !== true) fail('/inbox is missing or not a directory');
    if (rootEntries.has('loom-os') || rootEntries.has('loom-os-runtime')) fail('existing Loom Runtime/install path found; refusing stage');
    const namespaceName = `r_${manifest.id}`;
    if (inbox.has(namespaceName)) fail('runtime namespace collision');
    report.phase = 'uploading'; report.upload_state = 'in_progress'; saveCheckpoint(reportPath, report);
    const dirs = new Set([manifest.remote_root]);
    for (const file of frozen.files) {
      let parent = path.posix.dirname(`${manifest.remote_root}/${file.path}`);
      while (parent.startsWith(manifest.remote_root)) { dirs.add(parent); if (parent === manifest.remote_root) break; parent = path.posix.dirname(parent); }
    }
    const sortedDirs = [...dirs].sort((a, b) => a.split('/').length - b.split('/').length || a.localeCompare(b));
    for (const dir of sortedDirs) {
      const url = '/api/files/mkdir';
      const attempt = oneShotState();
      await postJsonOnce(url, { path: dir }, `mkdir:${dir}`, attempt, reportPath, report, deadline);
    }
    report.file_states = {};
    for (const file of frozen.files) {
      deadline.check();
      const remote = `${manifest.remote_root}/${file.path}`;
      const url = `/api/files/upload?path=${encodePath(remote)}`;
      const attempt = oneShotState();
      report.file_states[file.path] = { upload: 'not_attempted', readback: 'not_attempted' };
      const postEvidence = { label: `upload:${file.path}`, url, state: 'not_attempted' };
      (report.post_attempts ||= []).push(postEvidence);
      attempt.before(); postEvidence.state = attempt.state; report.file_states[file.path].upload = attempt.state; saveCheckpoint(reportPath, report);
      const bytes = fs.readFileSync(path.join(sourceRoot, file.path));
      const response = await requestOnce(url, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: bytes, maxBytes: MAX_API_BYTES }, deadline);
      assertOkJson(response); attempt.accepted(); postEvidence.state = attempt.state; report.file_states[file.path].upload = attempt.state; saveCheckpoint(reportPath, report);
      const readback = await requestOnce(`/files${remote}`, { maxBytes: MAX_API_BYTES }, deadline);
      if (readback.bytes.length !== file.bytes || sha256(readback.bytes) !== file.sha256) fail(`readback mismatch: ${file.path}`);
      report.file_states[file.path].readback = 'verified';
      report.verified_files = Object.keys(report.file_states).filter((p) => report.file_states[p].readback === 'verified').length;
      saveCheckpoint(reportPath, report);
      if (report.verified_files % 8 === 0 || report.verified_files === EXPECTED_FILE_COUNT) {
        console.log(`RUNTIME_TRANSFER verified=${report.verified_files}/${EXPECTED_FILE_COUNT} sha256=PASS`);
      }
    }
    const validatorRemote = `${manifest.remote_root}/v.lua`;
    const validatorUrl = `/api/files/upload?path=${encodePath(validatorRemote)}`;
    const validatorAttempt = oneShotState();
    const validatorEvidence = { label: 'upload:validation-entry', url: validatorUrl, state: 'not_attempted' };
    (report.post_attempts ||= []).push(validatorEvidence);
    report.validator_entry.upload = 'attempted_unknown'; validatorAttempt.before(); validatorEvidence.state = validatorAttempt.state; saveCheckpoint(reportPath, report);
    const validatorBytes = frozen.validatorBytes;
    assertOkJson(await requestOnce(validatorUrl, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: validatorBytes, maxBytes: MAX_API_BYTES }, deadline));
    validatorAttempt.accepted(); validatorEvidence.state = validatorAttempt.state; report.validator_entry.upload = 'accepted'; saveCheckpoint(reportPath, report);
    const validatorReadback = await requestOnce(`/files${validatorRemote}`, { maxBytes: MAX_API_BYTES }, deadline);
    if (validatorReadback.bytes.length !== manifest.validator.bytes || sha256(validatorReadback.bytes) !== manifest.validator.sha256) fail('validation entry readback mismatch');
    report.validator_entry.readback = 'verified'; saveCheckpoint(reportPath, report);
    report.uploaded_entries = EXPECTED_FILE_COUNT;
    report.verified_entries = EXPECTED_FILE_COUNT;
    report.upload_state = 'accepted_and_verified'; report.phase = 'uploaded'; saveCheckpoint(reportPath, report);
    const webimStatus = parseJsonResponse(await requestOnce('/api/webim/status', {}, deadline));
    if (webimStatus.bound !== true) fail('WebIM is not bound');
    const opened = await openWebim(manifest.id, report, reportPath, deadline); socket = opened.socket;
    const requestText = buildAgentRequest(manifest.id, manifest.validator_device_path);
    fs.writeFileSync(path.join(session, '日志', 'runtime-stage-request.txt'), requestText + '\n', { flag: 'wx', mode: 0o600 });
    report.request_text_path = path.join(session, '日志', 'runtime-stage-request.txt');
    report.send_state = 'attempted_unknown'; report.phase = 'requesting_validation'; saveCheckpoint(reportPath, report);
    const send = await requestOnce('/api/webim/send', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: Buffer.from(JSON.stringify({ chat_id: opened.chatId, text: requestText, files: [] })) }, deadline);
    const sendJson = parseJsonResponse(send);
    if (sendJson?.ok !== true) fail('WebIM send did not confirm acceptance');
    report.send_state = 'accepted'; report.agent_tool_allowlist = 'not_enforced_by_legacy_agent'; saveCheckpoint(reportPath, report);
    const until = Math.min(deadline.until, Date.now() + VALIDATION_WAIT_MS);
    let deviceReport = null;
    while (Date.now() < until) {
      deadline.check();
      const resultResponse = await requestOnce(`/files/inbox/r_${manifest.id}/result.json`, { expectedStatuses: [200, 404], maxBytes: MAX_API_BYTES }, deadline);
      if (resultResponse.status === 200) {
        try { deviceReport = JSON.parse(resultResponse.bytes.toString('utf8')); break; }
        catch (error) { report.result_parse_error = String(error?.message || error).slice(0, 512); saveCheckpoint(reportPath, report); }
      }
      await new Promise((resolve) => setTimeout(resolve, Math.min(750, Math.max(50, until - Date.now()), deadline.remaining())));
    }
    if (!deviceReport) { report.phase = 'validation_unconfirmed'; report.validation_state = 'unknown'; report.finished_at = new Date().toISOString(); saveCheckpoint(reportPath, report); return report; }
    const verdict = validateDeviceReport(deviceReport, manifest);
    report.device_validation = deviceReport;
    report.validation_state = verdict.ok
      ? (deviceReport.ui_gate.code === 'READY_FOR_SEPARATE_UI_TEST' ? 'compile_require_complete_ui_test_separate' : 'compile_require_complete_ui_blocked')
      : 'rejected';
    report.validation_reason = verdict.reason;
    report.phase = verdict.ok ? 'compile_require_validation_complete' : 'validation_rejected';
    report.boot_started = false; report.server_tool_allowlist = 'not_enforced_by_legacy_agent';
    report.finished_at = new Date().toISOString();
    saveCheckpoint(reportPath, report);
    return report;
  } catch (error) {
    report.phase = 'failed';
    report.error = String(error?.message || error).slice(0, 2048);
    report.finished_at = new Date().toISOString();
    try { saveCheckpoint(reportPath, report); } catch {}
    throw error;
  } finally {
    if (socket) { try { socket.close(); } catch {} }
  }
}

async function main(argv) {
  const [mode, session, ...extra] = argv;
  if (!['prepare', 'run'].includes(mode) || !session || extra.length || !path.isAbsolute(session)) {
    process.stderr.write('usage: node tools/mosaico_runtime_stage.mjs <prepare|run> <absolute-session>\n');
    process.exitCode = 1; return;
  }
  try {
    const result = mode === 'prepare' ? prepareSession(session) : await runSession(session);
    process.stdout.write(JSON.stringify({ phase: result.phase, id: result.id, files_count: result.files_count, uploaded_entries: result.uploaded_entries, verified_entries: result.verified_entries, prepared_path: result.prepared_report_path, report_path: result.report_path, upload_state: result.upload_state, send_state: result.send_state, validation_state: result.validation_state, runtime_boot: 'not_run' }) + '\n');
    if (mode === 'run' && !['compile_require_complete_ui_test_separate', 'compile_require_complete_ui_blocked'].includes(result.validation_state)) process.exitCode = 2;
  } catch (error) {
    process.stderr.write(`runtime-stage: ${String(error?.message || error)}\n`);
    process.exitCode = 1;
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) await main(process.argv.slice(2));

