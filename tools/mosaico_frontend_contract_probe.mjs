#!/usr/bin/env node
// Read-only, narrowly scoped probe of the device's served file-management UI.
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import zlib from 'node:zlib';
import { fileURLToPath } from 'node:url';

const HOST = '10.0.0.129';
const PORT = 80;
const REQUEST_MS = 3_000;
const WALL_MS = 15_000;
const HOME_LIMIT = 1024 * 1024;
const SCRIPT_LIMIT = 256 * 1024;
const REPORT_NAME = 'frontend-contract-probe.json';

function fail(message) { throw new Error(message); }

function checkedSession(session) {
  if (!path.isAbsolute(session) || path.resolve(session) !== session) fail('session path must be absolute and normalized');
  const sessionStat = fs.lstatSync(session);
  if (sessionStat.isSymbolicLink() || !sessionStat.isDirectory()) fail('session must be a real directory');
  const logs = path.join(session, '日志');
  const logsStat = fs.lstatSync(logs);
  if (logsStat.isSymbolicLink() || !logsStat.isDirectory()) fail('日志 must already exist as a real capture-owned directory');
  const reportPath = path.join(logs, REPORT_NAME);
  if (fs.existsSync(reportPath)) fail(`${REPORT_NAME} already exists; refusing overwrite`);
  return reportPath;
}

function fetchDirect(urlPath, limit, deadline) {
  const remaining = deadline - Date.now();
  if (remaining <= 0) return Promise.reject(new Error('15-second probe deadline exceeded'));
  return new Promise((resolve, reject) => {
    let settled = false;
    let timer;
    let size = 0;
    const chunks = [];
    const finish = (error, result) => {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      if (error) reject(error); else resolve(result);
    };
    const request = http.request({
      hostname: HOST, port: PORT, path: urlPath, method: 'GET', agent: false,
      headers: { Connection: 'close', 'Accept-Encoding': 'gzip, deflate, br' },
    }, (response) => {
      if (response.statusCode >= 300 && response.statusCode < 400) {
        response.destroy();
        finish(new Error('redirect refused'));
        return;
      }
      response.on('data', (chunk) => {
        size += chunk.length;
        if (size > limit) {
          response.destroy(new Error('response size limit exceeded'));
          return;
        }
        chunks.push(chunk);
      });
      response.on('end', () => {
        if (response.statusCode < 200 || response.statusCode >= 300) {
          finish(new Error(`HTTP ${response.statusCode}`));
          return;
        }
        finish(null, { headers: response.headers, bytes: Buffer.concat(chunks) });
      });
      response.on('error', (error) => finish(error));
    });
    timer = setTimeout(() => {
      request.destroy(new Error('3-second request timeout'));
      finish(new Error('3-second request timeout'));
    }, Math.min(REQUEST_MS, remaining));
    request.on('error', (error) => finish(error));
    request.end();
  });
}

function decode(response, limit) {
  const encoding = String(response.headers['content-encoding'] || '').toLowerCase();
  let bytes = response.bytes;
  if (encoding === 'gzip') bytes = zlib.gunzipSync(bytes);
  else if (encoding === 'deflate') bytes = zlib.inflateSync(bytes);
  else if (encoding === 'br') bytes = zlib.brotliDecompressSync(bytes);
  else if (encoding && encoding !== 'identity') fail(`unsupported content encoding: ${encoding}`);
  if (bytes.length > limit) fail('decoded response size limit exceeded');
  return bytes;
}

function scrub(text) {
  return String(text)
    .replace(/((?:api[_-]?key|token|password|passwd|secret|ssid)\s*["'`]?\s*[:=]\s*)(["'`])(.*?)\2/gi, '$1"[REDACTED]"')
    .replace(/((?:api[_-]?key|token|password|passwd|secret|ssid)\s*["'`]?\s*[:=]\s*)[^\s,"'`}&;]+/gi, '$1[REDACTED]')
    .replace(/([?&](?:api[_-]?key|token|password|passwd|secret|ssid)=)[^&\s"'`]+/gi, '$1[REDACTED]');
}

function scriptBodies(html) {
  const bodies = [];
  const sources = [];
  for (const match of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi)) {
    const src = match[1].match(/\bsrc\s*=\s*(["'])(.*?)\1/i);
    if (src) sources.push(src[2]);
    else if (match[2]) bodies.push(match[2]);
  }
  return { bodies, sources };
}

function inspectSnippets(text, endpoint, kind) {
  const escaped = endpoint.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const matches = [...text.matchAll(new RegExp(escaped, 'g'))];
  const candidates = [];
  for (const match of matches) {
    const start = Math.max(0, match.index - 260);
    const end = Math.min(text.length, match.index + endpoint.length + 260);
    const context = text.slice(start, end);
    const post = /method\s*:\s*(["'`])POST\1/.test(context);
    const bodyIdentifier = /body\s*:\s*[A-Za-z_$][\w$]*/.test(context);
    const jsonBody = /body\s*:\s*JSON\.stringify\s*\(\s*([A-Za-z_$][\w$]*)\s*\)/.exec(context);
    const inlinePathObject = /JSON\.stringify\s*\(\s*\{[^{}]{0,240}\bpath\s*(?=[,:}])/.test(context);
    let pathVariable = false;
    if (jsonBody) {
      const variable = jsonBody[1].replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      pathVariable = new RegExp(`\\b(?:let|const|var)\\s+${variable}\\s*=\\s*\\{[^{}]{0,240}\\bpath\\s*(?=[,:}])`).test(context);
    }
    let confirmed = false;
    if (kind === 'list') confirmed = /encodeURIComponent\s*\(/.test(context);
    if (kind === 'raw_upload') confirmed = post && bodyIdentifier;
    if (kind === 'mkdir') confirmed = post && Boolean(jsonBody || inlinePathObject) && (inlinePathObject || pathVariable);
    const snippet = scrub(text.slice(Math.max(0, match.index - 150), Math.min(text.length, match.index + endpoint.length + 190))).slice(0, 420);
    candidates.push({ confirmed, snippet });
  }
  candidates.sort((a, b) => Number(b.confirmed) - Number(a.confirmed));
  return candidates[0] || { confirmed: false, snippet: '' };
}

function redactError(error) {
  return scrub(String(error?.message || error)).replace(/10\.0\.0\.129/g, HOST).slice(0, 240);
}

export async function probeFrontendContract(session) {
  const reportPath = checkedSession(session);
  const started = Date.now();
  const deadline = started + WALL_MS;
  const report = {
    format: 'mosaico-frontend-contract-probe-v1',
    host: HOST,
    read_only: true,
    overall: false,
    interfaces: {
      list: { endpoint: '/api/files?path=', confirmed: false, snippet: '' },
      raw_upload: { endpoint: '/api/files/upload?path=', confirmed: false, snippet: '' },
      mkdir: { endpoint: '/api/files/mkdir', confirmed: false, snippet: '' },
    },
  };
  try {
    const home = await fetchDirect('/', HOME_LIMIT, deadline);
    const html = decode(home, HOME_LIMIT).toString('utf8');
    const { bodies, sources } = scriptBodies(html);
    if (!bodies.length && !sources.length) fail('served page contains no inspectable scripts');
    const base = new URL(`http://${HOST}:${PORT}/`);
    let fetchedScripts = 0;
    for (const source of sources) {
      const url = new URL(source, base);
      if (url.origin !== base.origin) continue;
      const response = await fetchDirect(`${url.pathname}${url.search}`, SCRIPT_LIMIT, deadline);
      bodies.push(decode(response, SCRIPT_LIMIT).toString('utf8'));
      fetchedScripts += 1;
    }
    if (!bodies.length) fail('page scripts are external-only and no same-origin script was inspectable');
    const scripts = bodies.join('\n');
    for (const [key, endpoint, kind] of [
      ['list', '/api/files?path=', 'list'],
      ['raw_upload', '/api/files/upload?path=', 'raw_upload'],
      ['mkdir', '/api/files/mkdir', 'mkdir'],
    ]) {
      const evidence = inspectSnippets(scripts, endpoint, kind);
      report.interfaces[key] = { endpoint, confirmed: evidence.confirmed, snippet: evidence.snippet };
    }
    report.inline_script_count = scriptBodies(html).bodies.length;
    report.same_origin_script_count = fetchedScripts;
    report.elapsed_ms = Date.now() - started;
    report.overall = Object.values(report.interfaces).every((item) => item.confirmed === true);
  } catch (error) {
    report.error = redactError(error);
    report.elapsed_ms = Date.now() - started;
  }
  fs.writeFileSync(reportPath, `${JSON.stringify(report, null, 2)}\n`, { flag: 'wx', mode: 0o600 });
  return { report, reportPath };
}

async function main(argv) {
  const [session, ...extra] = argv;
  if (!session || extra.length || !path.isAbsolute(session)) {
    process.stderr.write('usage: node tools/mosaico_frontend_contract_probe.mjs <absolute-session>\n');
    process.exitCode = 1;
    return;
  }
  try {
    const { report, reportPath } = await probeFrontendContract(session);
    process.stdout.write(`${JSON.stringify({ report_path: reportPath, overall: report.overall, interfaces: report.interfaces, error: report.error })}\n`);
    if (!report.overall) process.exitCode = 2;
  } catch (error) {
    process.stderr.write(`frontend-contract-probe: ${String(error?.message || error)}\n`);
    process.exitCode = 1;
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) await main(process.argv.slice(2));
