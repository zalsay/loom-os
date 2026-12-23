#!/usr/bin/env node
// Read-only, bounded inspection of the already-uploaded Lua validation artifacts.
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import crypto from 'node:crypto';
import zlib from 'node:zlib';

const HOST = '10.0.0.129';
const PORT = 80;
const REQUEST_TIMEOUT_MS = 3_000;
const TOTAL_BUDGET_MS = 35_000;
const MAX_RESPONSE_BYTES = 1024 * 1024;
const EXPECTED_NONCE = 'cd7a83b472ef';
const EXPECTED_VALIDATOR_SHA256 = 'bec32f5c2bbe75109a34f359e95a8a8d46fba4651c8da5179ce10c647183f48e';
const REPORT_NAME = 'direct-lua-inspect.json';

function fail(code) {
  const error = new Error(code);
  error.code = code;
  throw error;
}

function parseArgs(argv) {
  if (argv.length !== 2 || argv[0] !== '--session-dir') {
    fail('usage: node tools/mosaico_direct_lua_inspect.mjs --session-dir ABSOLUTE_SESSION_PATH');
  }
  const session = argv[1];
  if (!path.isAbsolute(session) || path.resolve(session) !== session) {
    fail('session_path_must_be_absolute_normalized');
  }
  const sessionStat = fs.lstatSync(session);
  if (sessionStat.isSymbolicLink() || !sessionStat.isDirectory()) fail('session_directory_invalid');
  const logDir = path.join(session, '日志');
  const logStat = fs.lstatSync(logDir);
  if (logStat.isSymbolicLink() || !logStat.isDirectory()) fail('capture_log_directory_missing_or_invalid');
  const reportPath = path.join(logDir, REPORT_NAME);
  if (fs.existsSync(reportPath)) fail('report_exists_refusing_overwrite');
  return { session, logDir, reportPath };
}

function requestGet(route, deadline) {
  if (typeof route !== 'string' || !route.startsWith('/') || route.startsWith('//')) {
    return Promise.reject(Object.assign(new Error('invalid_route'), { code: 'invalid_route' }));
  }
  const remaining = deadline - Date.now();
  if (remaining <= 0) return Promise.reject(Object.assign(new Error('total_budget_exceeded'), { code: 'total_budget_exceeded' }));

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
    const req = http.request({
      hostname: HOST,
      port: PORT,
      path: route,
      method: 'GET',
      agent: false,
      headers: { Connection: 'close', 'Accept-Encoding': 'gzip, deflate, br' },
    }, (res) => {
      const statusCode = res.statusCode || 0;
      if (statusCode >= 300 && statusCode < 400) {
        res.destroy();
        finish(Object.assign(new Error('redirect_refused'), { code: 'redirect_refused' }));
        return;
      }
      if (statusCode === 401 || statusCode === 403) {
        res.destroy();
        finish(Object.assign(new Error(`http_${statusCode}`), { code: `http_${statusCode}`, authStop: true }));
        return;
      }
      res.on('data', (chunk) => {
        size += chunk.length;
        if (size > MAX_RESPONSE_BYTES) {
          res.destroy();
          finish(Object.assign(new Error('response_limit_exceeded'), { code: 'response_limit_exceeded' }));
          return;
        }
        chunks.push(chunk);
      });
      res.on('end', () => finish(null, {
        statusCode,
        headers: res.headers,
        bytes: Buffer.concat(chunks),
      }));
      res.on('error', () => finish(Object.assign(new Error('response_read_failed'), { code: 'response_read_failed' })));
    });
    timer = setTimeout(() => {
      req.destroy();
      finish(Object.assign(new Error('request_timeout'), { code: 'request_timeout' }));
    }, Math.min(REQUEST_TIMEOUT_MS, remaining));
    req.on('error', () => finish(Object.assign(new Error('request_failed'), { code: 'request_failed' })));
    req.end();
  });
}

function decodeBody(response) {
  const encoding = String(response.headers['content-encoding'] || '').trim().toLowerCase();
  let bytes = response.bytes;
  try {
    if (encoding === 'gzip') bytes = zlib.gunzipSync(bytes, { maxOutputLength: MAX_RESPONSE_BYTES });
    else if (encoding === 'deflate') bytes = zlib.inflateSync(bytes, { maxOutputLength: MAX_RESPONSE_BYTES });
    else if (encoding === 'br') bytes = zlib.brotliDecompressSync(bytes, { maxOutputLength: MAX_RESPONSE_BYTES });
    else if (encoding && encoding !== 'identity') fail('unsupported_content_encoding');
  } catch (error) {
    if (error.code === 'unsupported_content_encoding') throw error;
    fail('content_decode_failed_or_limit_exceeded');
  }
  if (bytes.length > MAX_RESPONSE_BYTES) fail('decoded_response_limit_exceeded');
  return bytes;
}

function parseJson(response, label) {
  try {
    return JSON.parse(decodeBody(response).toString('utf8'));
  } catch {
    fail(`${label}_invalid_json`);
  }
}

function safeIpv4(value) {
  if (typeof value !== 'string' || !/^(?:\d{1,3}\.){3}\d{1,3}$/.test(value)) return null;
  const octets = value.split('.').map(Number);
  return octets.every((part) => part >= 0 && part <= 255) ? value : null;
}

function safeBasePath(value) {
  return typeof value === 'string' && /^\/[A-Za-z0-9_/-]{1,80}$/.test(value) && !value.includes('//') ? value : null;
}

function projectStatus(body) {
  if (!body || typeof body !== 'object' || Array.isArray(body)) return null;
  return {
    wifi_connected: typeof body.wifi_connected === 'boolean' ? body.wifi_connected : null,
    ip: safeIpv4(body.ip),
    storage_base_path: safeBasePath(body.storage_base_path),
  };
}

function projectValidation(body) {
  if (!body || typeof body !== 'object' || Array.isArray(body)) return { valid_json: false };
  const result = {};
  if (typeof body.nonce === 'string' && /^[a-f0-9]{12}$/.test(body.nonce)) {
    result.nonce = body.nonce;
    result.nonce_matches_expected = body.nonce === EXPECTED_NONCE;
  }
  for (const key of ['phase', 'status']) {
    if (typeof body[key] === 'string' && /^[A-Za-z0-9_-]{1,32}$/.test(body[key])) {
      result[key] = body[key];
    }
  }
  for (const key of ['count', 'files_count', 'syntax_count', 'require_count']) {
    if (Number.isSafeInteger(body[key]) && body[key] >= 0 && body[key] <= 1_000_000) result[key] = body[key];
  }
  for (const key of ['compile_ok', 'require_ok', 'boot_started']) {
    if (typeof body[key] === 'boolean') result[key] = body[key];
  }
  if (typeof body.marker === 'string') {
    result.marker_matches_expected = body.marker === `LOOM ${EXPECTED_NONCE} BLOCKED`;
  }
  if (body.ui_gate && typeof body.ui_gate === 'object' && !Array.isArray(body.ui_gate)) {
    if (typeof body.ui_gate.code === 'string') result.ui_gate_code = body.ui_gate.code === 'E_UNSUPPORTED' ? 'E_UNSUPPORTED' : 'other';
    if (typeof body.ui_gate.unexpected_success === 'boolean') result.ui_gate_unexpected_success = body.ui_gate.unexpected_success;
  }
  for (const [sourceKey, resultKey] of [['syntax', 'syntax_results'], ['requires', 'require_results']]) {
    if (Array.isArray(body[sourceKey])) {
      const values = body[sourceKey].filter((item) => item && typeof item === 'object' && typeof item.ok === 'boolean');
      result[resultKey] = {
        count: body[sourceKey].length,
        checked: values.length,
        ok: values.filter((item) => item.ok).length,
        failed: values.filter((item) => !item.ok).length,
      };
    }
  }
  return result;
}

function extractFrontendPaths(html) {
  const paths = new Set();
  const pattern = /(\\\/|\/)(?:api|ws)(?:(?:\\\/|\/)[A-Za-z0-9_.:@-]{1,48}){0,8}/g;
  for (const match of html.matchAll(pattern)) {
    const normalized = match[0].replaceAll('\\/', '/').split(/[?#]/, 1)[0].replace(/\/$/, '');
    if (normalized.length <= 160 && /(?:^|\/)(?:app|apps|lua|works?|launcher|run|start|publish|files|status|script|job|install|manage)(?:\/|$)/i.test(normalized)) {
      paths.add(normalized);
    }
  }
  return [...paths].sort();
}

function projectDirectoryListing(body) {
  if (!body || !Array.isArray(body.entries)) fail('directory_listing_invalid');
  const entries = new Map();
  for (const entry of body.entries) {
    if (!entry || typeof entry.name !== 'string') continue;
    if (['apps', 'system', 'inbox'].includes(entry.name)) entries.set(entry.name, entry.is_dir === true);
  }
  return entries;
}

async function inspect(sessionInfo) {
  const deadline = Date.now() + TOTAL_BUDGET_MS;
  const report = {
    format: 'mosaico-direct-lua-inspect-v1',
    inspected_at: new Date().toISOString(),
    device_host: HOST,
    session_id: path.basename(sessionInfo.session),
    budget_ms: TOTAL_BUDGET_MS,
    status: null,
    frontend_paths: [],
    artifacts: {},
    storage: { root_listed: false, directories: {}, apps_listed: false, app_directory_count: null },
    stopped_reason: null,
  };
  const recordHttpError = (error) => {
    if (error?.authStop) report.stopped_reason = error.code;
    else if (!report.stopped_reason) report.stopped_reason = error?.code || 'inspection_failed';
  };
  const request = async (route) => {
    const response = await requestGet(route, deadline);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      const error = new Error(`http_${response.statusCode}`);
      error.code = `http_${response.statusCode}`;
      if (response.statusCode === 401 || response.statusCode === 403) error.authStop = true;
      throw error;
    }
    return response;
  };
  const isAuthStop = (error) => Boolean(error?.authStop || error?.code === 'http_401' || error?.code === 'http_403');

  try {
    try {
      const response = await request('/api/status');
      report.status = projectStatus(parseJson(response, 'status'));
    } catch (error) {
      recordHttpError(error);
      if (isAuthStop(error)) return report;
    }

    try {
      const response = await request('/');
      report.frontend_paths = extractFrontendPaths(decodeBody(response).toString('utf8'));
    } catch (error) {
      recordHttpError(error);
      if (isAuthStop(error)) return report;
    }

    for (const [name, remotePath] of [
      ['started', '/files/inbox/r_cd7a83b472ef/started.json'],
      ['result', '/files/inbox/r_cd7a83b472ef/result.json'],
    ]) {
      try {
        const response = await request(remotePath);
        report.artifacts[name] = { exists: true, fields: projectValidation(parseJson(response, name)) };
      } catch (error) {
        if (error?.code === 'http_404') report.artifacts[name] = { exists: false };
        else {
          recordHttpError(error);
          report.artifacts[name] = { exists: null, error: error?.code || 'request_failed' };
          if (isAuthStop(error)) return report;
        }
      }
    }

    try {
      const response = await request('/files/inbox/r_cd7a83b472ef/v.lua');
      const validatorBytes = decodeBody(response);
      const digest = crypto.createHash('sha256').update(validatorBytes).digest('hex');
      report.artifacts.validator = {
        exists: true,
        sha256: digest,
        sha256_matches_expected: digest === EXPECTED_VALIDATOR_SHA256,
        bytes: validatorBytes.length,
      };
    } catch (error) {
      if (error?.code === 'http_404') report.artifacts.validator = { exists: false };
      else {
        recordHttpError(error);
        report.artifacts.validator = { exists: null, error: error?.code || 'request_failed' };
        if (isAuthStop(error)) return report;
      }
    }

    try {
      const rootResponse = await request('/api/files?path=%2F');
      const rootEntries = projectDirectoryListing(parseJson(rootResponse, 'root_listing'));
      report.storage.root_listed = true;
      for (const name of ['apps', 'system', 'inbox']) report.storage.directories[name] = rootEntries.get(name) === true;
      if (rootEntries.get('apps') === true) {
        const appsResponse = await request('/api/files?path=%2Fapps');
        const appsBody = parseJson(appsResponse, 'apps_listing');
        if (!Array.isArray(appsBody?.entries)) fail('apps_listing_invalid');
        report.storage.apps_listed = true;
        report.storage.app_directory_count = appsBody.entries.filter((entry) => entry && entry.is_dir === true).length;
      }
    } catch (error) {
      recordHttpError(error);
      if (isAuthStop(error)) return report;
    }
  } catch (error) {
    recordHttpError(error);
  }

  return report;
}

function saveReport(reportPath, report) {
  const descriptor = fs.openSync(reportPath, 'wx', 0o600);
  try {
    fs.writeFileSync(descriptor, `${JSON.stringify(report, null, 2)}\n`, 'utf8');
  } finally {
    fs.closeSync(descriptor);
  }
}

async function main() {
  let sessionInfo;
  try {
    sessionInfo = parseArgs(process.argv.slice(2));
  } catch (error) {
    console.error(JSON.stringify({ ok: false, error: error.code || 'invalid_arguments' }));
    process.exitCode = 2;
    return;
  }
  let report;
  try {
    report = await inspect(sessionInfo);
  } catch (error) {
    report = {
      format: 'mosaico-direct-lua-inspect-v1',
      inspected_at: new Date().toISOString(),
      device_host: HOST,
      session_id: path.basename(sessionInfo.session),
      stopped_reason: error?.code || 'inspection_failed',
    };
  }
  try {
    saveReport(sessionInfo.reportPath, report);
  } catch (error) {
    console.error(JSON.stringify({ ok: false, error: error?.code === 'EEXIST' ? 'report_exists_refusing_overwrite' : 'report_write_failed' }));
    process.exitCode = 1;
    return;
  }
  console.log(JSON.stringify({ ok: report.stopped_reason === null, report_path: sessionInfo.reportPath, summary: report }));
  if (report.stopped_reason !== null) process.exitCode = 1;
}

await main();
