// Bounded prepare/upload/read-back and single legacy-WebIM dispatch for the UI probe.
import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {createLegacyChatEventTracker, legacyExchangeComplete} from './mosaico_lua_execute_probe.mjs';

export {legacyExchangeComplete};

const HOST = '10.0.0.129';
const PORT = 80;
const HTTP_TIMEOUT_MS = 3000;
const RESPONSE_LIMIT = 128 * 1024;
const RUN_LIMIT_MS = 120000;
const POST_WAIT_MS = 90000;
const PLACEHOLDER = '__MOSAICO_UI_PROBE_ID__';
const TEMPLATE_PATH = path.join(path.dirname(fileURLToPath(import.meta.url)), 'mosaico_ui_lifecycle_probe.lua');
const ARTIFACT_DIR = '代码证据';
const LOG_DIR = '日志';

export const sha256 = data => crypto.createHash('sha256').update(data).digest('hex');

export function requireSessionPath(raw) {
  if (typeof raw !== 'string' || !path.isAbsolute(raw)) throw new Error('session path must be absolute');
  const resolved = path.resolve(raw);
  const stat = fs.lstatSync(resolved);
  if (!stat.isDirectory() || stat.isSymbolicLink()) throw new Error('session path must be an existing real directory');
  return resolved;
}

function decodeTemplate(templateBytes) {
  const template = templateBytes.toString('utf8');
  if (!Buffer.from(template, 'utf8').equals(templateBytes)) throw new Error('Lua template is not valid UTF-8');
  const first = template.indexOf(PLACEHOLDER);
  if (first < 0 || template.indexOf(PLACEHOLDER, first + PLACEHOLDER.length) >= 0) {
    throw new Error('Lua template must contain the probe ID placeholder exactly once');
  }
  return template;
}

export function buildProbeArtifacts(templateBytes, probeId) {
  if (!/^[a-f0-9]{12}$/.test(probeId)) throw new Error('invalid probe ID');
  const template = decodeTemplate(Buffer.from(templateBytes));
  const source = Buffer.from(template.replace(PLACEHOLDER, probeId), 'utf8');
  return {source, bytes: source.length, source_sha256: sha256(source), template_sha256: sha256(templateBytes)};
}

export function buildProbeManifest(templateBytes, probeId, built = buildProbeArtifacts(templateBytes, probeId)) {
  return {
    schema: 1,
    probe_id: probeId,
    created_at: new Date().toISOString(),
    template_file: 'tools/mosaico_ui_lifecycle_probe.lua',
    template_sha256: built.template_sha256,
    source_sha256: built.source_sha256,
    bytes: built.bytes,
    remote_relative_path: `/inbox/u_${probeId}.lua`,
    runtime_path: `/nand/inbox/u_${probeId}.lua`,
  };
}

export function validateProbeArtifacts(templateBytes, sourceBytes, manifest) {
  const expectedKeys = ['bytes', 'created_at', 'probe_id', 'remote_relative_path', 'runtime_path',
    'schema', 'source_sha256', 'template_file', 'template_sha256'].sort();
  if (!manifest || manifest.schema !== 1 || !/^[a-f0-9]{12}$/.test(manifest.probe_id ?? '')) {
    throw new Error('invalid UI probe manifest');
  }
  if (JSON.stringify(Object.keys(manifest).sort()) !== JSON.stringify(expectedKeys) ||
      typeof manifest.created_at !== 'string' || !Number.isFinite(Date.parse(manifest.created_at))) {
    throw new Error('UI probe manifest fields were modified');
  }
  const built = buildProbeArtifacts(templateBytes, manifest.probe_id);
  if (!Buffer.from(sourceBytes).equals(built.source) || manifest.bytes !== built.bytes ||
      manifest.source_sha256 !== built.source_sha256 || manifest.template_sha256 !== built.template_sha256 ||
      manifest.remote_relative_path !== `/inbox/u_${manifest.probe_id}.lua` ||
      manifest.runtime_path !== `/nand/inbox/u_${manifest.probe_id}.lua` ||
      manifest.template_file !== 'tools/mosaico_ui_lifecycle_probe.lua') {
    throw new Error('prepared UI probe does not match the current template and manifest');
  }
  return {probe_id: manifest.probe_id, runtime_path: manifest.runtime_path,
    remote_relative_path: manifest.remote_relative_path, bytes: built.bytes,
    source_sha256: built.source_sha256, template_sha256: built.template_sha256};
}

export function probeRoutes(probeId) {
  if (!/^[a-f0-9]{12}$/.test(probeId)) throw new Error('invalid probe ID');
  const remote = `/inbox/u_${probeId}.lua`;
  return {
    remote_relative_path: remote,
    runtime_path: `/nand${remote}`,
    collision: `/api/files?path=${encodeURIComponent('/inbox')}`,
    upload: `/api/files/upload?path=${encodeURIComponent(remote)}`,
    readback: `/files${remote}`,
  };
}

export function transitionSingleRequest(state, event) {
  if (state === 'not_sent' && event === 'begin') return 'send_attempted_unknown';
  if (state === 'send_attempted_unknown' && event === 'accepted') return 'accepted';
  throw new Error('single request cannot be retried or transitioned from this state');
}

export function exactLuaArgs(raw, runtimePath) {
  let args;
  try { args = JSON.parse(raw); } catch { return {ok: false, reason: 'truncated-arguments'}; }
  if (!args || typeof args !== 'object' || Array.isArray(args) ||
      args.path !== runtimePath || args.timeout_ms !== 60000 ||
      Object.keys(args).some(key => !['path', 'timeout_ms'].includes(key))) {
    return {ok: false, reason: 'unexpected-tool-arguments'};
  }
  const escapeRegex = value => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const pathLiteral = escapeRegex(JSON.stringify(runtimePath));
  const pathThenTimeout = new RegExp(`^\\s*\\{\\s*"path"\\s*:\\s*${pathLiteral}\\s*,\\s*"timeout_ms"\\s*:\\s*60000\\s*\\}\\s*$`);
  const timeoutThenPath = new RegExp(`^\\s*\\{\\s*"timeout_ms"\\s*:\\s*60000\\s*,\\s*"path"\\s*:\\s*${pathLiteral}\\s*\\}\\s*$`);
  if (!pathThenTimeout.test(raw) && !timeoutThenPath.test(raw)) return {ok: false, reason: 'unexpected-tool-arguments'};
  return {ok: true};
}

export function parseUiMarker(rawOutput, probeId) {
  if (typeof rawOutput !== 'string') return null;
  let output = rawOutput;
  if (rawOutput.startsWith('"')) {
    try { output = JSON.parse(rawOutput); } catch { return null; }
  }
  if (typeof output !== 'string') return null;
  if (output === `MUI ${probeId} UNSUPPORTED`) return {outcome: 'UNSUPPORTED'};
  const match = output.match(new RegExp(`^MUI ${probeId} ([1-9][0-9]{0,4})x([1-9][0-9]{0,4}) (CLICK|NOCLICK) D1$`));
  if (!match) return null;
  return {outcome: match[3], width: Number(match[1]), height: Number(match[2]), deinit: 'D1'};
}

export function splitDeviceLogFrame(value) {
  const raw = String(value).replace(/\x1b\[[0-9;]*m/g, '');
  if (Buffer.byteLength(raw, 'utf8') > RESPONSE_LIMIT) throw new Error('log frame exceeds evidence bound');
  const parts = raw.split('\n');
  return parts.flatMap((part, index) => {
    const line = part.replace(/\r$/, '');
    return line ? [{line, complete: index < parts.length - 1}] : [];
  });
}

export function markTruncatedFrame(line, complete) {
  return complete ? line : `${line}__TRUNCATED_FRAME__`;
}

export function classifyUiExecution(lines, probeId) {
  const expectedPath = `/nand/inbox/u_${probeId}.lua`;
  const calls = lines.flatMap(line => {
    const match = line.match(/^I \(\d+\) claw_core: tool_call request=(\d+) name=(\S+) args=(.*)$/);
    return match ? [{id: match[1], name: match[2], raw: match[3], line}] : [];
  });
  const candidates = calls.filter(call => call.raw.includes(probeId) || call.raw.includes(expectedPath));
  if (candidates.length === 0) return {execution: 'unverified'};
  if (candidates.length !== 1) return {execution: 'unexpected_tool_sequence'};
  const call = candidates[0];
  if (call.name !== 'lua_run_script' || calls.filter(item => item.id === call.id).length !== 1) {
    return {execution: 'unexpected_tool_sequence', request_id: call.id};
  }
  const args = exactLuaArgs(call.raw, expectedPath);
  if (!args.ok) return {execution: args.reason, request_id: call.id};

  const requestResults = lines.filter(line => line.includes(`tool_result request=${call.id} `));
  if (requestResults.length === 0) return {execution: 'unverified', request_id: call.id};
  if (requestResults.length !== 1) return {execution: 'unexpected_tool_sequence', request_id: call.id};
  const result = requestResults[0].match(/^I \(\d+\) claw_core: tool_result request=(\d+) name=(\S+) err=(\S+) output=(.*)$/);
  if (!result || result[1] !== call.id) return {execution: 'unverified-truncated-result', request_id: call.id};
  if (result[2] !== 'lua_run_script') return {execution: 'unexpected_tool_sequence', request_id: call.id};
  if (result[3] !== 'ESP_OK') return {execution: 'tool-error', request_id: call.id};
  const marker = parseUiMarker(result[4], probeId);
  if (!marker) return {execution: 'unverified-marker', request_id: call.id};
  return {execution: 'confirmed', ...marker, request_id: call.id};
}

function ensureDirectory(directory) {
  fs.mkdirSync(directory, {recursive: true});
  const stat = fs.lstatSync(directory);
  if (!stat.isDirectory() || stat.isSymbolicLink()) throw new Error(`refusing non-directory evidence path: ${directory}`);
}

function exclusiveWrite(file, data) {
  fs.writeFileSync(file, data, {flag: 'wx', mode: 0o600});
}

function readRegularFile(file, parent) {
  const stat = fs.lstatSync(file);
  if (!stat.isFile() || stat.isSymbolicLink() || path.dirname(fs.realpathSync(file)) !== fs.realpathSync(parent)) {
    throw new Error(`refusing non-local probe artifact: ${path.basename(file)}`);
  }
  return fs.readFileSync(file);
}

export function fixedRoute(route) {
  if (typeof route !== 'string' || !route.startsWith('/') || route.startsWith('//') || /[\r\n]/.test(route)) {
    throw new Error('refusing non-fixed HTTP route');
  }
  return route;
}

function remaining(deadline) {
  const value = deadline - Date.now();
  if (value <= 0) throw new Error('120-second run deadline exceeded');
  return value;
}

function httpRequest(route, method = 'GET', body, contentType, deadline = Date.now() + HTTP_TIMEOUT_MS) {
  fixedRoute(route);
  const timeoutMs = Math.max(1, Math.min(HTTP_TIMEOUT_MS, remaining(deadline)));
  return new Promise((resolve, reject) => {
    let settled = false;
    const finish = (error, value) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      if (error) reject(error); else resolve(value);
    };
    const headers = body === undefined ? {} : {'Content-Type': contentType, 'Content-Length': Buffer.byteLength(body)};
    const req = http.request({hostname: HOST, port: PORT, path: route, method, agent: false, headers}, res => {
      const chunks = []; let size = 0;
      res.on('data', chunk => {
        size += chunk.length;
        if (size > RESPONSE_LIMIT) {
          req.destroy(new Error('HTTP response exceeds 128 KiB bound'));
          return;
        }
        chunks.push(chunk);
      });
      res.on('error', error => finish(error));
      res.on('end', () => finish(null, {status: res.statusCode, body: Buffer.concat(chunks)}));
    });
    const timer = setTimeout(() => req.destroy(new Error('HTTP request exceeded 3-second/deadline bound')), timeoutMs);
    req.on('error', error => finish(error));
    if (body !== undefined) req.write(body);
    req.end();
  });
}

async function jsonRequest(route, method, body, deadline) {
  const encoded = body === undefined ? undefined : Buffer.from(JSON.stringify(body));
  const response = await httpRequest(route, method, encoded, 'application/json', deadline);
  if (response.status !== 200) throw new Error(`HTTP ${response.status} ${method} ${route}`);
  try { return JSON.parse(response.body.toString('utf8')); }
  catch { throw new Error(`invalid JSON response for ${method} ${route}`); }
}

function openSocket(route, deadline, onMessage, onError) {
  if (typeof globalThis.WebSocket !== 'function') throw new Error('Node WebSocket API unavailable');
  const socket = new globalThis.WebSocket(`ws://${HOST}${route}`);
  if (onMessage) socket.addEventListener('message', onMessage);
  if (onError) socket.addEventListener('error', onError);
  if (onError) socket.addEventListener('close', onError);
  const timeoutMs = Math.min(5000, remaining(deadline));
  return new Promise((resolve, reject) => {
    const fail = error => {
      try { if (typeof socket.terminate === 'function') socket.terminate(); else socket.close(); } catch {}
      reject(error);
    };
    const timer = setTimeout(() => {
      fail(new Error(`WebSocket handshake timeout ${route}`));
    }, timeoutMs);
    socket.addEventListener('open', () => { clearTimeout(timer); resolve(socket); }, {once: true});
    socket.addEventListener('error', () => { clearTimeout(timer); fail(new Error(`WebSocket unavailable ${route}`)); }, {once: true});
  });
}

function safeDeviceEvent(line, probeId) {
  const call = line.match(/^I \(\d+\) claw_core: tool_call request=(\d+) name=(\S+) args=(.*)$/);
  if (call) {
    const expectedPath = `/nand/inbox/u_${probeId}.lua`;
    let parsed;
    try { parsed = JSON.parse(call[3]); } catch {}
    return {
      kind: 'tool_call', request_id: call[1], name: call[2],
      arguments_valid_json: Boolean(parsed && typeof parsed === 'object' && !Array.isArray(parsed)),
      arguments_exact: exactLuaArgs(call[3], expectedPath).ok,
      path_matches: parsed?.path === expectedPath,
      timeout_matches: parsed?.timeout_ms === 60000,
      extra_argument_count: parsed && typeof parsed === 'object' && !Array.isArray(parsed)
        ? Object.keys(parsed).filter(key => !['path', 'timeout_ms'].includes(key)).length : null,
    };
  }
  const result = line.match(/^I \(\d+\) claw_core: tool_result request=(\d+) name=(\S+) err=(\S+) output=(.*)$/);
  if (result) return {
    kind: 'tool_result', request_id: result[1], name: result[2], error: result[3],
    contains_probe_marker: Boolean(parseUiMarker(result[4], probeId)),
  };
  return null;
}

export function deviceEvidenceLine(line, probeId, complete = true) {
  const summary = safeDeviceEvent(line, probeId);
  if (!summary) return null;
  if (complete && summary.kind === 'tool_call' && summary.name === 'lua_run_script' && summary.arguments_exact) return line;
  const result = line.match(/^I \(\d+\) claw_core: tool_result request=(\d+) name=(\S+) err=(\S+) output=(.*)$/);
  if (complete && result && result[2] === 'lua_run_script' && result[3] === 'ESP_OK' && parseUiMarker(result[4], probeId)) return line;
  summary.frame_complete = complete;
  return JSON.stringify(summary);
}

function createLogCollector(probeId, append, onStarted) {
  const expectedPath = `/nand/inbox/u_${probeId}.lua`;
  const history = [];
  const evidence = [];
  const ownedRequests = new Set();
  let started = false;
  const remember = event => {
    history.push(event);
    if (history.length > 200) history.shift();
  };
  const persist = event => {
    const summary = safeDeviceEvent(event.line, probeId);
    if (!summary) return;
    const key = `${summary.kind}:${summary.request_id}:${event.complete}:${event.line}`;
    if (evidence.includes(key)) return;
    evidence.push(key);
    const output = deviceEvidenceLine(event.line, probeId, event.complete);
    if (output !== null) append(output);
  };
  return {
    receive(value) {
      // Firmware emits one vprintf item per WebSocket text frame; process each frame
      // independently, as the device's existing WebSocket client does.
      for (const {line, complete} of splitDeviceLogFrame(value)) {
        const call = line.match(/^I \(\d+\) claw_core: tool_call request=(\d+) name=(\S+) args=(.*)$/);
        const result = line.match(/^I \(\d+\) claw_core: tool_result request=(\d+) name=(\S+) err=(\S+) output=(.*)$/);
        if (!call && !result) continue;
        const event = call
          ? {kind: 'call', id: call[1], name: call[2], line, complete}
          : {kind: 'result', id: result[1], name: result[2], line, complete};
        remember(event);
        if (call && (call[3].includes(probeId) || call[3].includes(expectedPath))) {
          if (complete && call[2] === 'lua_run_script' && call[3].includes(expectedPath) && !started) {
            started = true;
            onStarted();
          }
          ownedRequests.add(call[1]);
          for (const prior of history) if (prior.id === call[1]) persist(prior);
        } else if (ownedRequests.has(event.id)) {
          persist(event);
        }
      }
    },
    lines() {
      const selected = [];
      for (const event of history) {
        if (!ownedRequests.has(event.id)) continue;
        if (event.kind === 'call') {
          if (!event.complete && (event.line.includes(probeId) || event.line.includes(expectedPath))) {
            selected.push(markTruncatedFrame(event.line, false));
          } else if (event.line.includes(probeId) || event.line.includes(expectedPath)) selected.push(event.line);
          else selected.push(`I (0) claw_core: tool_call request=${event.id} name=${event.name} args={}`);
        } else {
          const containsProbe = event.line.includes(probeId);
          if (!event.complete && containsProbe && event.name === 'lua_run_script') selected.push(markTruncatedFrame(event.line, false));
          else if (containsProbe && event.name === 'lua_run_script') selected.push(event.line);
          else {
            const parsed = event.line.match(/err=(\S+)/);
            selected.push(`I (0) claw_core: tool_result request=${event.id} name=${event.name} err=${parsed?.[1] ?? 'UNKNOWN'} output=`);
          }
        }
      }
      return selected;
    },
  };
}

function saveReport(fd, report) {
  const data = Buffer.from(JSON.stringify(report, null, 2) + '\n');
  fs.ftruncateSync(fd, 0);
  fs.writeSync(fd, data, 0, data.length, 0);
}

function safeError(error) {
  return error instanceof Error ? error.message.slice(0, 300) : 'unknown failure';
}

function prepare(sessionDir) {
  const session = requireSessionPath(sessionDir);
  const codeDir = path.join(session, ARTIFACT_DIR);
  ensureDirectory(codeDir);
  const templateBytes = fs.readFileSync(TEMPLATE_PATH);
  const probeId = crypto.randomBytes(6).toString('hex');
  const built = buildProbeArtifacts(templateBytes, probeId);
  const manifest = buildProbeManifest(templateBytes, probeId, built);
  const luaPath = path.join(codeDir, 'probe.lua');
  const manifestPath = path.join(codeDir, 'probe.json');
  exclusiveWrite(luaPath, built.source);
  exclusiveWrite(manifestPath, JSON.stringify(manifest, null, 2) + '\n');
  console.log(`PREPARED id=${probeId} bytes=${built.bytes} sha256=${built.source_sha256}`);
  console.log(`EVIDENCE ${luaPath} ${manifestPath}`);
  return 0;
}

async function runSession(sessionDir) {
  const deadline = Date.now() + RUN_LIMIT_MS;
  const session = requireSessionPath(sessionDir);
  const logDir = path.join(session, LOG_DIR);
  ensureDirectory(logDir);
  const reportPath = path.join(logDir, 'ui-probe-execution.json');
  const deviceLogPath = path.join(logDir, 'ui-probe-device.log');
  const requestPath = path.join(logDir, 'ui-probe-request.txt');
  const report = {
    started_at: new Date().toISOString(), target: `${HOST}:${PORT}`, protocol: 'legacy-webim-chat_id',
    execution: 'unverified', request_state: 'not_sent', upload_state: 'not_sent',
    isolation: 'The legacy Agent has no server-side single-request tool allowlist; exact single-tool evidence is verified after execution, not enforced by the server.',
  };
  let reportFd; let deviceLogFd; let logSocket; let chatSocket;
  let postStarted = false; let socketError = null; let collector; let chatTracker;
  const save = () => { if (reportFd !== undefined) saveReport(reportFd, report); };
  const append = line => { if (deviceLogFd !== undefined) fs.writeSync(deviceLogFd, line + '\n'); };
  try {
    reportFd = fs.openSync(reportPath, 'wx', 0o600);
    save();
    deviceLogFd = fs.openSync(deviceLogPath, 'wx', 0o600);
    const codeDir = path.join(session, ARTIFACT_DIR);
    const templateBytes = fs.readFileSync(TEMPLATE_PATH);
    const manifestBytes = readRegularFile(path.join(codeDir, 'probe.json'), codeDir);
    const sourceBytes = readRegularFile(path.join(codeDir, 'probe.lua'), codeDir);
    const manifest = JSON.parse(manifestBytes.toString('utf8'));
    const probe = validateProbeArtifacts(templateBytes, sourceBytes, manifest);
    Object.assign(report, probe);
    save();

    const status = await jsonRequest('/api/status', 'GET', undefined, deadline);
    if (status.ip !== HOST || status.storage_base_path !== '/nand') throw new Error('device IP or storage base did not match fixed target');
    const webimStatus = await jsonRequest('/api/webim/status', 'GET', undefined, deadline);
    const logsStatus = await jsonRequest('/api/logs/status', 'GET', undefined, deadline);
    if (webimStatus.bound !== true || logsStatus.enabled !== true) throw new Error('existing WebIM or live logs unavailable; no configuration changed');
    report.device = {ip: status.ip, storage_base_path: status.storage_base_path,
      webim_bound: webimStatus.bound, logs_enabled: logsStatus.enabled};

    const routes = probeRoutes(probe.probe_id);
    const listing = await jsonRequest(routes.collision, 'GET', undefined, deadline);
    if (!Array.isArray(listing.entries)) throw new Error('inbox listing has no entries array');
    const filename = `u_${probe.probe_id}.lua`;
    const collision = listing.entries.some(entry => entry && typeof entry === 'object' &&
      (entry.path === routes.remote_relative_path || entry.name === filename));
    report.collision_before_upload = collision;
    if (collision) { report.upload_state = 'refused_collision'; throw new Error('remote probe path already exists; refusing overwrite'); }

    report.upload_state = 'upload_attempted_unknown';
    report.upload_attempted_at = new Date().toISOString();
    save();
    const upload = await httpRequest(routes.upload, 'POST', sourceBytes, 'application/octet-stream', deadline);
    if (upload.status !== 200) throw new Error(`HTTP ${upload.status} POST ${routes.upload}`);
    report.upload_state = 'response_received';
    save();
    const readback = await httpRequest(routes.readback, 'GET', undefined, undefined, deadline);
    if (readback.status !== 200) throw new Error(`HTTP ${readback.status} GET ${routes.readback}`);
    report.readback_bytes = readback.body.length;
    report.readback_sha256 = sha256(readback.body);
    if (!readback.body.equals(sourceBytes)) throw new Error('uploaded probe readback does not exactly match source');
    report.upload_state = 'readback_verified';
    save();

    collector = createLogCollector(probe.probe_id, append, () => console.log('UI_TOOL_STARTED 请点击屏幕中央按钮一次'));
    const onWsError = () => { socketError ??= 'WebSocket error'; };
    logSocket = await openSocket('/ws/logs', deadline, event => {
      if (!postStarted) return;
      try { collector.receive(event.data); } catch (error) { socketError ??= safeError(error); }
    }, onWsError);
    const webimChatId = crypto.randomUUID();
    report.webim_chat_id = webimChatId;
    chatTracker = createLegacyChatEventTracker(webimChatId);
    chatSocket = await openSocket('/ws/webim', deadline, event => {
      chatTracker.receive(String(event.data), new Date().toISOString());
    }, onWsError);
    chatSocket.send(JSON.stringify({type: 'hello', chat_id: webimChatId}));
    await new Promise(resolve => setTimeout(resolve, Math.min(100, remaining(deadline))));
    if (socketError) throw new Error(socketError);

    const text = `请只完成一次 Mosaico UI 最小探针：只调用 lua_run_script 一次，参数必须精确为 {"path":"${probe.runtime_path}","timeout_ms":60000}，不得附加参数。只运行该路径中的脚本一次，不读取或写入其他文件，不修改配置、不初始化其他外设、不重启、不调用其他工具。原样返回工具输出，不得编造点击或结果。`;
    exclusiveWrite(requestPath, text + '\n');
    report.public_request_file = path.relative(session, requestPath);
    report.webim_chat_id = webimChatId;
    report.request_state = transitionSingleRequest(report.request_state, 'begin');
    report.post_started_at = new Date().toISOString();
    chatTracker.beginPost();
    postStarted = true;
    save();
    const receipt = await jsonRequest('/api/webim/send', 'POST', {chat_id: webimChatId, text, files: []}, deadline);
    report.request_state = transitionSingleRequest(report.request_state, 'accepted');
    report.send_http_status = 200;
    report.receipt_received = Boolean(receipt && typeof receipt === 'object');
    save();

    const waitUntil = Math.min(Date.now() + POST_WAIT_MS, deadline);
    let classification;
    while (Date.now() < waitUntil) {
      if (socketError) throw new Error(socketError);
      classification = classifyUiExecution(collector.lines(), probe.probe_id);
      if (legacyExchangeComplete(classification, chatTracker.hasAssistantReply())) break;
      await new Promise(resolve => setTimeout(resolve, Math.min(200, waitUntil - Date.now())));
    }
    classification = classifyUiExecution(collector.lines(), probe.probe_id);
    Object.assign(report, classification);
    report.assistant_reply_received = chatTracker.hasAssistantReply();
    report.legacy_event_metadata = chatTracker.snapshot();
    report.legacy_assistant_diagnostics = chatTracker.diagnostics();
    report.visual_recovery = 'not_verified';
    report.finished_at = new Date().toISOString();
    save();
    console.log(`UI_PROBE ${report.execution} outcome=${report.outcome ?? 'unknown'} D1=${report.deinit ?? 'unknown'} assistant_reply=${report.assistant_reply_received}`);
    console.log(`EVIDENCE ${reportPath}`);
    return report.execution === 'confirmed' && report.outcome === 'CLICK' && report.deinit === 'D1' && report.assistant_reply_received ? 0 : 2;
  } catch (error) {
    report.error = safeError(error);
    report.finished_at = new Date().toISOString();
    save();
    console.error(report.error);
    if (reportFd !== undefined) console.log(`EVIDENCE ${reportPath}`);
    return 1;
  } finally {
    for (const socket of [logSocket, chatSocket]) {
      try { if (typeof socket?.terminate === 'function') socket.terminate(); else socket?.close(); } catch {}
    }
    if (deviceLogFd !== undefined) fs.closeSync(deviceLogFd);
    if (reportFd !== undefined) fs.closeSync(reportFd);
    const sockets = [logSocket, chatSocket].filter(Boolean);
    const forceExit = setTimeout(() => {
      if (sockets.some(socket => socket.readyState !== 3)) process.exit(process.exitCode ?? 1);
    }, 1000);
    forceExit.unref();
  }
}

export async function main(argv = process.argv.slice(2)) {
  if (argv.length !== 2 || !['--prepare', '--run'].includes(argv[0]) || !path.isAbsolute(argv[1])) {
    console.error('usage: node tools/mosaico_ui_probe_transport.mjs --prepare|--run <absolute-session>');
    return 1;
  }
  try {
    return argv[0] === '--prepare' ? prepare(argv[1]) : await runSession(argv[1]);
  } catch (error) {
    console.error(safeError(error));
    return 1;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
