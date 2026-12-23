import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {
  REPO_ROOT, SUPPORT_FILES, EXPECTED_FILE_COUNT, EXPECTED_RUNTIME_COUNT, REQUIRE_SKIP,
  parseRuntimeFiles, safeRelativeLua, prepareSession, validateManifest,
  validateDeviceReport, assertFrontendFileContract, oneShotState,
  writeResponseConfirmed, redactAssistantText,
} from '../mosaico_runtime_stage.mjs';

const projectFile = (...parts) => path.join(REPO_ROOT, ...parts);

test('strictly parses the explicit Runtime path count with Lua comments', () => {
  const source = fs.readFileSync(projectFile('provision/runtime_files.lua'), 'utf8');
  const paths = parseRuntimeFiles(source);
  assert.equal(paths.length, EXPECTED_RUNTIME_COUNT);
  assert.equal(new Set(paths).size, EXPECTED_RUNTIME_COUNT);
  assert.ok(paths.includes('main.lua'));
  assert.ok(paths.includes('update/async_install_worker.lua'));
  assert.ok(paths.includes('system/http/control_worker.lua'));
  assert.equal(paths.filter((item) => !REQUIRE_SKIP[item]).length, EXPECTED_RUNTIME_COUNT - Object.keys(REQUIRE_SKIP).length);
});

test('rejects traversal, duplicates, and nonliteral runtime source', () => {
  const source = fs.readFileSync(projectFile('provision/runtime_files.lua'), 'utf8');
  assert.equal(safeRelativeLua('core/ui_runtime.lua'), true);
  for (const unsafe of ['/core/ui.lua', '../escape.lua', 'a/../b.lua', 'a\\b.lua', 'a.txt', '']) assert.equal(safeRelativeLua(unsafe), false);
  assert.throws(() => parseRuntimeFiles(source.replace('"core/app_runtime.lua"', '"../app_runtime.lua"')));
  assert.throws(() => parseRuntimeFiles(source.replace('"core/app_runtime.lua"', '"core/apps.lua"')));
  assert.throws(() => parseRuntimeFiles(source.replace('return {', 'return { os.execute("bad") ,')));
});

test('prepare freezes all inputs without creating the capture-owned log directory', () => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'loom-runtime-stage-'));
  try {
    const session = path.join(temp, 'session');
    fs.mkdirSync(session);
    fs.mkdirSync(path.join(session, '代码证据'));
    fs.writeFileSync(path.join(session, '代码证据', 'device_task.py'), 'capture-owned\n', { flag: 'wx' });
    const report = prepareSession(session);
    const evidence = path.join(session, '代码证据');
    const manifest = JSON.parse(fs.readFileSync(path.join(evidence, 'runtime-manifest.json'), 'utf8'));
    assert.equal(report.files_count, EXPECTED_FILE_COUNT);
    assert.equal(manifest.files.length, EXPECTED_FILE_COUNT);
    assert.equal(manifest.runtime_paths.length, EXPECTED_RUNTIME_COUNT);
    assert.equal(manifest.require_modules.length, EXPECTED_RUNTIME_COUNT - Object.keys(REQUIRE_SKIP).length);
    assert.ok(!manifest.require_modules.includes('system.http.control_worker'));
    assert.deepEqual(manifest.support_paths, SUPPORT_FILES);
    assert.equal(fs.readFileSync(path.join(evidence, 'device_task.py'), 'utf8'), 'capture-owned\n');
    assert.equal(fs.existsSync(path.join(session, '日志')), false);
    assert.equal(fs.existsSync(report.prepared_report_path), true);
    assert.equal(fs.existsSync(report.report_path), false);
    const frozen = validateManifest(manifest, path.join(evidence, 'runtime-source'), path.join(evidence, 'runtime-validator.lua'));
    assert.equal(frozen.files.length, EXPECTED_FILE_COUNT);
    assert.match(frozen.validatorBytes.toString('utf8'), new RegExp(`local NONCE = "${manifest.id}"`));
    assert.doesNotMatch(frozen.validatorBytes.toString('utf8'), /__MOSAICO_[A-Z_]+__/);
  } finally {
    fs.rmSync(temp, { recursive: true, force: true });
  }
});

test('frozen source and manifest mutations fail closed', () => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'loom-runtime-stage-hash-'));
  try {
    const session = path.join(temp, 'session');
    fs.mkdirSync(session);
    const report = prepareSession(session);
    const evidence = path.join(session, '代码证据');
    const manifestPath = path.join(evidence, 'runtime-manifest.json');
    const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
    const frozenPath = path.join(evidence, 'runtime-source', manifest.files[0].path);
    fs.appendFileSync(frozenPath, '\n-- mutation\n');
    assert.throws(() => validateManifest(manifest, path.join(evidence, 'runtime-source'), path.join(evidence, 'runtime-validator.lua')), /frozen source changed/);
    fs.writeFileSync(frozenPath, fs.readFileSync(projectFile(...manifest.files[0].path.split('/'))));
    manifest.files[0].path = '../escape.lua';
    assert.throws(() => validateManifest(manifest, path.join(evidence, 'runtime-source'), path.join(evidence, 'runtime-validator.lua')));
  } finally {
    fs.rmSync(temp, { recursive: true, force: true });
  }
});

test('device report requires exact nonce, paths, compile/require counts, and expected blocked UI gate', () => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'loom-runtime-stage-report-'));
  try {
    const session = path.join(temp, 'session');
    fs.mkdirSync(session);
    const prepared = prepareSession(session);
    const evidence = path.join(session, '代码证据');
    const manifest = JSON.parse(fs.readFileSync(path.join(evidence, 'runtime-manifest.json'), 'utf8'));
    const valid = {
      nonce: manifest.id, source_root: manifest.runtime_root, runtime_root: manifest.runtime_root,
      validator_path: manifest.validator_device_path, files_count: EXPECTED_FILE_COUNT,
      syntax: manifest.files.map(({ path: itemPath }) => ({ path: itemPath, ok: true })),
      requires: manifest.require_modules.map((module) => ({ module, ok: true })),
      ui_gate: {
        code: 'BLOCKED', touch_availability: 'unavailable', message: 'touch unavailable',
        lvgl_initialized: false, indev_registered: false, touch_function_tested: false,
      },
      compile_ok: true, require_ok: true, boot_started: false,
      lvgl_initialized: false, indev_registered: false, touch_function_tested: false,
      status: 'COMPILE_REQUIRE_ONLY', marker: `LOOM ${manifest.id} COMPILE_REQUIRE_ONLY`,
    };
    assert.equal(validateDeviceReport(valid, manifest).ok, true);
    const touchAvailable = {
      ...valid,
      ui_gate: { ...valid.ui_gate, code: 'READY_FOR_SEPARATE_UI_TEST', touch_availability: 'available' },
    };
    assert.equal(validateDeviceReport(touchAvailable, manifest).ok, true);
    assert.equal(validateDeviceReport({ ...valid, nonce: '000000000000' }, manifest).ok, false);
    assert.equal(validateDeviceReport({ ...valid, syntax: valid.syntax.slice(0, -1) }, manifest).ok, false);
    assert.equal(validateDeviceReport({ ...valid, requires: valid.requires.slice(0, -1) }, manifest).ok, false);
    assert.equal(validateDeviceReport({ ...valid, marker: `LOOM ${manifest.id} VALIDATED` }, manifest).ok, false);
    assert.equal(validateDeviceReport({ ...valid, ui_gate: { ...valid.ui_gate, code: 'UNEXPECTED_SUCCESS' } }, manifest).ok, false);
    assert.equal(validateDeviceReport({ ...valid, ui_gate: { ...valid.ui_gate, touch_availability: 'available' } }, manifest).ok, false);
    assert.equal(validateDeviceReport({ ...valid, lvgl_initialized: true }, manifest).ok, false);
    assert.equal(validateDeviceReport({ ...touchAvailable, ui_gate: { ...touchAvailable.ui_gate, indev_registered: true } }, manifest).ok, false);
    assert.equal(validateDeviceReport({ ...valid, status: 'BLOCKED' }, manifest).ok, false);
    assert.equal(prepared.files_count, EXPECTED_FILE_COUNT);
  } finally {
    fs.rmSync(temp, { recursive: true, force: true });
  }
});

test('rendered validator only reads touch availability and cannot initialize UI or test registration', () => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'loom-runtime-validator-contract-'));
  try {
    const session = path.join(temp, 'session');
    fs.mkdirSync(session);
    prepareSession(session);
    const source = fs.readFileSync(path.join(session, '代码证据', 'runtime-validator.lua'), 'utf8');
    assert.match(source, /pcall\(require, "loom_touch"\)/);
    assert.match(source, /pcall\(touch\.is_available\)/);
    assert.match(source, /READY_FOR_SEPARATE_UI_TEST/);
    assert.doesNotMatch(source, /ui_module\.init|ui_module\.shutdown|lvgl\.init|is_registered/);
    assert.match(source, /lvgl_initialized = false/);
    assert.match(source, /indev_registered = false/);
    assert.match(source, /touch_function_tested = false/);
  } finally {
    fs.rmSync(temp, { recursive: true, force: true });
  }
});

test('frontend contract binds legacy template-string endpoints to their own request options', () => {
  const html = '<html><script>/* app */</script></html>';
  const actual = [
    'function listFiles(e,t){return Lt(`/api/files?path=`+encodeURIComponent(e),{signal:t})}',
    'async function uploadFile(e,n){return Lt(`/api/files/upload?path=`+encodeURIComponent(e),{method:`POST`,body:n})}',
    'async function qt(e,t={}){let n={path:e};return t.recursive&&(n.recursive=!0),Lt(`/api/files/mkdir`,{method:`POST`,headers:{"Content-Type":`application/json`},body:JSON.stringify(n)})}',
  ].join('');
  assert.deepEqual(assertFrontendFileContract(html, [actual]), { script_count: 1, file_list: true, raw_upload: true, mkdir_json: true });

  const wrongUploadMethod = actual.replace('method:`POST`,body:n', 'method:`GET`,body:n');
  assert.throws(() => assertFrontendFileContract(html, [wrongUploadMethod]));
  const wrongMkdirMethod = actual.replace('method:`POST`,headers:', 'method:`PUT`,headers:');
  assert.throws(() => assertFrontendFileContract(html, [wrongMkdirMethod]));
  const missingPath = actual.replace('let n={path:e}', 'let n={recursive:!0}');
  assert.throws(() => assertFrontendFileContract(html, [missingPath]));

  const separatedEvidence = [
    'function listFiles(e){return Lt(`/api/files?path=`+encodeURIComponent(e),{})}',
    'function uploadEndpoint(e,n){return Lt(`/api/files/upload?path=`+e,{body:n})}',
    'function unrelatedPost(e,n){return Lt(`/api/unrelated`,{method:`POST`,body:n})}',
    'function mkdirEndpoint(e,n){return Lt(`/api/files/mkdir`,{body:JSON.stringify(n)})}',
    'function pathElsewhere(e){let n={path:e};return Lt(`/api/unrelated`,{method:`POST`,body:JSON.stringify(n)})}',
  ].join('');
  assert.throws(() => assertFrontendFileContract(html, [separatedEvidence]));
  assert.throws(() => assertFrontendFileContract(html, ['function f(){return Lt(`/api/files?path=`,{})}']));
});

test('POST evidence is single-shot and acceptance requires HTTP success plus explicit ok', () => {
  const attempt = oneShotState();
  assert.equal(attempt.state, 'not_attempted');
  attempt.before();
  assert.equal(attempt.state, 'attempted_unknown');
  assert.throws(() => attempt.before(), /single-shot/);
  attempt.accepted();
  assert.equal(attempt.state, 'accepted');
  assert.throws(() => attempt.before(), /single-shot/);
  assert.equal(writeResponseConfirmed(200, { ok: true }), true);
  assert.equal(writeResponseConfirmed(302, { ok: true }), false);
  assert.equal(writeResponseConfirmed(200, { accepted: true }), false);
  assert.equal(writeResponseConfirmed(500, { ok: true }), false);
});

test('assistant reply redaction is bounded-label aware', () => {
  assert.equal(redactAssistantText('token=abc123 password: secret'), 'token=[REDACTED] password: [REDACTED]');
});
