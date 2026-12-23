// One finite request to the device's existing Agent; never an execution RPC.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import crypto from 'node:crypto';

const HOST = '10.0.0.129';
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const now = () => new Date().toISOString();

function jsonRequest(route, method = 'GET', body, timeoutMs = 5000) {
  return new Promise((resolve, reject) => {
    const data = body === undefined ? null : Buffer.from(JSON.stringify(body));
    const req = http.request({hostname: HOST, port: 80, path: route, method,
      agent: false, headers: data ? {'Content-Type': 'application/json', 'Content-Length': data.length} : {}}, res => {
      const chunks = []; let size = 0;
      res.on('data', chunk => {
        size += chunk.length;
        if (size > 128 * 1024) res.destroy(new Error('response exceeds evidence bound'));
        else chunks.push(chunk);
      });
      res.on('error', error => {clearTimeout(timer); reject(error);});
      res.on('end', () => {
        clearTimeout(timer);
        if (res.statusCode < 200 || res.statusCode >= 300) return reject(new Error(`HTTP ${res.statusCode} ${method} ${route}`));
        try { resolve(JSON.parse(Buffer.concat(chunks).toString('utf8'))); } catch (e) { reject(e); }
      });
    });
    const timer = setTimeout(() => req.destroy(new Error('HTTP wall-time timeout')), timeoutMs);
    req.on('error', error => {clearTimeout(timer); reject(error);});
    if (data) req.write(data);
    req.end();
  });
}

export function classify(lines, nonce) {
  const calls = lines.flatMap(line => {
    const m = line.match(/^I \(\d+\) claw_core: tool_call request=(\d+) name=(\S+) args=(.*)/);
    return m ? [{id: m[1], name: m[2], raw: m[3]}] : [];
  });
  const candidates = calls.filter(call => call.raw.includes(nonce));
  if (candidates.length !== 1) return {execution: candidates.length ? 'unexpected_tool_sequence' : 'unverified'};
  const candidate = candidates[0];
  if (candidate.name !== 'lua_run_script' || calls.filter(call => call.id === candidate.id).length !== 1) return {execution: 'unexpected_tool_sequence'};
  let args;
  try { args = JSON.parse(candidate.raw); } catch { return {execution: 'unverified-truncated-arguments'}; }
  if (args.path !== `/nand/inbox/mosaico_lua_probe_${nonce}.lua` || args.timeout_ms !== 5000 ||
      Object.keys(args).some(key => !['path', 'timeout_ms'].includes(key))) return {execution: 'unexpected_tool_arguments'};
  for (const line of lines) {
    const result = line.match(/^I \(\d+\) claw_core: tool_result request=(\d+) name=lua_run_script err=(\S+) output=(.*)/);
    if (!result || result[1] !== candidate.id) continue;
    const mark = result[3].match(new RegExp(`MOSAICO_LUA_PROBE ${nonce} (PASS|MISSING)([^"\\\\]*)`));
    if (mark && result[2] === 'ESP_OK') return {execution: 'confirmed', surface: mark[1], detail: mark[2].trim(), request_id: result[1]};
    return {execution: 'tool-error-or-truncated', request_id: result[1], tool_error: result[2]};
  }
  return {execution: 'unverified'};
}

export function createLegacyChatEventTracker(chatId, maxEvents = 200) {
  let postStarted = false;
  let assistantReplyReceived = false;
  const metadata = [];
  const assistantDiagnostics = [];
  const maxDiagnostics = 20;
  const classifyAssistantText = text => {
    if (typeof text !== 'string') return 'unknown';
    const boundedText = text.slice(0, 4096);
    if (/\bHTTP(?:\/\d(?:\.\d)?)?\s*(?:401|403)\b|\bunauthori[sz]ed\b|\binvalid\s+api\s+key\b/i.test(boundedText)) {
      return 'model_authentication_hint';
    }
    if (/\btool not found\b|\bunknown tool\b|工具不可用/i.test(boundedText)) return 'tool_unavailable_hint';
    if (/\btimeout\b|\btimed out\b|超时/i.test(boundedText)) return 'timeout_hint';
    if (/\bESP_ERR_[A-Z0-9_]+\b|\bHTTP(?:\/\d(?:\.\d)?)?\s*5\d\d\b/i.test(boundedText)) {
      return 'upstream_failure_hint';
    }
    return 'unknown';
  };
  return {
    beginPost() {
      postStarted = true;
    },
    receive(raw, receivedAt = now()) {
      let message;
      try { message = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch { return false; }
      if (!message || message.chat_id !== chatId) return false;
      const safeString = value => typeof value === 'string' ? value.slice(0, 64) : null;
      metadata.push({
        type: safeString(message.type),
        role: safeString(message.role),
        seq: typeof message.seq === 'number' && Number.isFinite(message.seq)
          ? message.seq : safeString(message.seq),
        received_before_post: !postStarted,
        received_after_post: postStarted,
        received_at: receivedAt,
        text_bytes: typeof message.text === 'string' ? Buffer.byteLength(message.text, 'utf8') : 0,
      });
      if (metadata.length > maxEvents) metadata.shift();
      if (postStarted && message.role === 'assistant') {
        assistantReplyReceived = true;
        assistantDiagnostics.push(classifyAssistantText(message.text));
        if (assistantDiagnostics.length > maxDiagnostics) assistantDiagnostics.shift();
      }
      return true;
    },
    hasAssistantReply() {
      return assistantReplyReceived;
    },
    snapshot() {
      return metadata.map(event => ({...event}));
    },
    diagnostics() {
      return [...assistantDiagnostics];
    },
  };
}

export function legacyExchangeComplete(classification, assistantReplyReceived) {
  const hasAssociatedResult = ['confirmed', 'tool-error-or-truncated'].includes(classification?.execution);
  return hasAssociatedResult && assistantReplyReceived === true;
}

async function main() {
  const [sessionDir, uploadManifest, mode] = process.argv.slice(2);
  const legacy = mode === '--legacy-webim';
  if (mode && !legacy) throw new Error('unknown WebIM mode');
  if (!sessionDir || !uploadManifest || !path.isAbsolute(sessionDir) || !path.isAbsolute(uploadManifest)) {
    throw new Error('usage: node mosaico_lua_execute_probe.mjs <absolute-session-dir> <absolute-upload-manifest>');
  }
  const manifest = JSON.parse(fs.readFileSync(uploadManifest, 'utf8'));
  const nonce = manifest.nonce;
  if (!/^[a-f0-9]{32}$/.test(nonce) || manifest.device_host !== HOST ||
      manifest.remote_relative_path !== `/inbox/mosaico_lua_probe_${nonce}.lua`) throw new Error('unexpected probe manifest');
  const previous = JSON.parse(fs.readFileSync(uploadManifest.replace('.manifest.json', '.upload-readback.json'), 'utf8'));
  if (previous.state !== 'pass' || previous.readback_sha256 !== manifest.sha256 ||
      previous.runtime_path !== `/nand${manifest.remote_relative_path}`) throw new Error('uploaded probe was not verified');
  const outputDir = path.join(sessionDir, '日志');
  fs.mkdirSync(outputDir, {recursive: true});
  const reportPath = path.join(outputDir, 'lua-execution.json');
  const logPath = path.join(outputDir, 'lua-execution-device.log');
  const lock = fs.openSync(reportPath, 'wx'); fs.closeSync(lock);
  const logfile = fs.openSync(logPath, 'wx');
  const report = {started_at: now(), nonce, target: HOST, path: previous.runtime_path, timeout_ms: 5000,
    execution: 'unverified', request_state: 'not_sent', notes: 'Agent execution is model controlled, without a server tool allowlist. Queued or assistant text is insufficient evidence. Never retry an ambiguous POST.'};
  const lines = []; const recentCalls = []; const ownRequests = new Set();
  let socket; let chatSocket; let chatTracker; let postStarted = false; let hardTimer;
  const save = () => {
    if (chatTracker) {
      report.legacy_event_metadata = chatTracker.snapshot();
      report.legacy_assistant_diagnostics = chatTracker.diagnostics();
    }
    fs.writeFileSync(reportPath, JSON.stringify(report, null, 2) + '\n');
  };
  try {
    const status = await jsonRequest('/api/webim/status');
    const logStatus = await jsonRequest('/api/logs/status');
    if (status.bound !== true || logStatus.enabled !== true) throw new Error('Agent or existing live logs unavailable; configuration unchanged');
    report.boot_id = status.boot_id ?? null;
    socket = new WebSocket(`ws://${HOST}/ws/logs`);
    socket.addEventListener('message', event => {
      // Logs are live-only. Do not let anything observed before this POST
      // participate in nonce/request correlation for this execution.
      if (!postStarted) return;
      const text = String(event.data).replace(/\x1b\[[0-9;]*m/g, '');
      // Persist only records tied to this unique probe, never unrelated live logs.
      for (const line of text.split('\n')) {
        const call = line.match(/^I \(\d+\) claw_core: tool_call request=(\d+) name=(\S+) args=(.*)/);
        if (call) {
          recentCalls.push({line, id: call[1], name: call[2]});
          if (recentCalls.length > 100) recentCalls.shift();
          if (line.includes(nonce)) {
            ownRequests.add(call[1]);
            // Prior tools in the same turn invalidate single-tool acceptance.
            for (const prior of recentCalls) if (prior.id === call[1] && prior.line !== line) {
              lines.push(`I (0) claw_core: tool_call request=${prior.id} name=${prior.name} args={}`);
            }
          }
          if (ownRequests.has(call[1]) && !line.includes(nonce)) {
            lines.push(`I (0) claw_core: tool_call request=${call[1]} name=${call[2]} args={}`);
          }
        }
        const result = line.match(/^I \(\d+\) claw_core: tool_result request=(\d+) name=lua_run_script /);
        const ownResult = result && ownRequests.has(result[1]);
        if ((!line.includes(nonce) && !ownResult) || lines.length >= 100) continue;
        lines.push(line); fs.writeSync(logfile, line + '\n');
        if (/tool_(call|result)/.test(line)) console.log(line);
      }
    });
    await new Promise((resolve, reject) => {
      const timeout = setTimeout(() => reject(new Error('log WebSocket handshake timeout')), 5000);
      socket.addEventListener('open', () => {clearTimeout(timeout); resolve();}, {once: true});
      socket.addEventListener('error', () => {clearTimeout(timeout); reject(new Error('log WebSocket unavailable'));}, {once: true});
    });
    let conversation;
    if (legacy) {
      // Contract verified from the HTML/JS actually served by this device.
      // The legacy browser uses a UUID chat_id and {type:'hello',chat_id}.
      conversation = {session: crypto.randomUUID(), boot_id: null};
      report.protocol = 'legacy-chat-id-from-device-frontend';
      chatTracker = createLegacyChatEventTracker(conversation.session);
      chatSocket = new WebSocket(`ws://${HOST}/ws/webim`);
      chatSocket.addEventListener('message', event => {
        // Keep only bounded metadata for the matching legacy chat_id. Never
        // persist message text or events from other conversations.
        chatTracker.receive(String(event.data), now());
      });
      await new Promise((resolve, reject) => {
        const timeout = setTimeout(() => reject(new Error('chat WebSocket handshake timeout')), 5000);
        chatSocket.addEventListener('open', () => {clearTimeout(timeout); resolve();}, {once: true});
        chatSocket.addEventListener('error', () => {clearTimeout(timeout); reject(new Error('chat WebSocket unavailable'));}, {once: true});
      });
      chatSocket.send(JSON.stringify({type: 'hello', chat_id: conversation.session}));
      await sleep(100);
    } else {
      conversation = await jsonRequest('/api/webim/sessions', 'POST');
      if (!/^[a-f0-9]{32}$/.test(conversation.session) || conversation.can_send !== true || conversation.run_state !== 'idle') {
        throw new Error('new device conversation unavailable');
      }
    }
    report.device_session = conversation.session;
    report.boot_id = conversation.boot_id ?? report.boot_id;
    const client_message_id = crypto.randomUUID();
    const text = `请只做一次设备 Lua 执行测试：使用 lua_run_script 工具，参数 path=${previous.runtime_path}，timeout_ms=5000。只运行这个已经上传的脚本一次，不重新生成或改写脚本，不读取或修改其他文件，不初始化显示或外设，不修改配置，不安装任何 Runtime，不重启，不调用其他工具。完成后原样返回该工具的输出；若工具不可用请说明，不得编造结果。`;
    fs.writeFileSync(path.join(outputDir, 'device-agent-request.txt'), text + '\n', {flag: 'wx'});
    report.request_state = 'send_attempted_unknown'; save();
    const body = legacy ? {chat_id: conversation.session, text, files: []} : {session: conversation.session, client_message_id, text, files: []};
    report.post_started_at = now();
    if (legacy) chatTracker.beginPost();
    postStarted = true;
    const receipt = await jsonRequest('/api/webim/send', 'POST', body);
    report.request_state = 'accepted'; report.receipt = receipt; save();
    const runId = receipt && (typeof receipt.run_id === 'number' ||
      (typeof receipt.run_id === 'string' && receipt.run_id.length > 0)) ? receipt.run_id : undefined;
    if (runId === undefined) console.log('AGENT_REQUEST accepted; run_id unavailable; waiting for actual tool evidence');
    else console.log(`AGENT_REQUEST queued run_id=${runId}; waiting for actual tool evidence`);
    const end = Date.now() + 90000;
    while (Date.now() < end) {
      if (legacy) {
        Object.assign(report, classify(lines, nonce));
        report.run_state = chatTracker.hasAssistantReply() ? 'assistant-replied' : 'unknown';
        report.assistant_reply_received = chatTracker.hasAssistantReply();
        if (legacyExchangeComplete(report, report.assistant_reply_received)) break;
        await sleep(Math.max(0, Math.min(500, end - Date.now())));
        continue;
      }
      const history = await jsonRequest(`/api/webim/sessions/${conversation.session}/messages`, 'GET', undefined, Math.min(5000, end - Date.now()));
      report.run_state = history.run_state;
      if (report.boot_id && history.boot_id && report.boot_id !== history.boot_id) throw new Error('device boot identity changed');
      Object.assign(report, classify(lines, nonce));
      if (history.run_state === 'idle' && history.messages?.some(m => m.role === 'assistant')) {
        report.assistant_reply_received = true;
        break;
      }
      await sleep(Math.max(0, Math.min(2000, end - Date.now())));
    }
    Object.assign(report, classify(lines, nonce));
    report.finished_at = now(); save();
    console.log(`LUA_EXECUTION ${report.execution} surface=${report.surface ?? 'unknown'} run_state=${report.run_state}`);
    console.log(`EVIDENCE ${reportPath}`);
    process.exitCode = report.execution === 'confirmed' && report.surface === 'PASS' && ['idle', 'assistant-replied'].includes(report.run_state) ? 0 : 2;
  } catch (error) {
    report.error = String(error); report.finished_at = now(); save();
    console.error(report.error); process.exitCode = 1;
  } finally {
    socket?.close(); chatSocket?.close(); fs.closeSync(logfile);
    // The request is sent once. There is no retry, reset, or configuration fallback.
    hardTimer = setTimeout(() => process.exit(process.exitCode ?? 1), 1000);
    hardTimer.unref();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await main();
