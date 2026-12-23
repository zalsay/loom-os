import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { prepareManualCheck, renderManualCheck } from '../mosaico_runtime_manual_check.mjs';

const identity = { id: '0123456789ab', runtime_root: '/nand/inbox/r_0123456789ab',
  validator_device_path: '/nand/inbox/r_0123456789ab/v.lua' };

test('manual artifact set has a new identity, exact sentinel and no legacy exporter/Agent', () => {
  const a = renderManualCheck(identity);
  assert.deepEqual(Object.keys(a), ['launcher.json', 'scripts/check.lua', 'manual.pending.json']);
  const launcher = JSON.parse(a['launcher.json']);
  assert.equal(launcher.display_name, 'Loom Runtime Check 012345');
  assert.equal(launcher.entry, 'scripts/check.lua');
  assert.equal(a['manual.pending.json'].toString(), '{"schema":1,"nonce":"0123456789ab","state":"PENDING"}\n');
  assert.doesNotMatch(a['scripts/check.lua'].toString(), /2679edd93d70|exporter\.export|ui\.init|lvgl\.init|require_touch\s*=\s*false|api\/chat/);
});

test('rejects invalid identities and foreign validator roots', () => {
  for (const id of ['', '../escape', 'ABCDEF123456', '0123456789ab0']) {
    assert.throws(() => renderManualCheck({...identity, id}));
  }
  assert.throws(() => renderManualCheck({...identity, validator_device_path: '/other/v.lua'}));
  assert.throws(() => renderManualCheck({...identity, runtime_root: '/nand/inbox/old'}));
});

test('fresh preparation freezes 73 sources/66 dependencies and never creates device logs', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'loom-runtime-manual-'));
  try {
    const { plan } = prepareManualCheck(dir);
    assert.equal(plan.files_count, 73);
    assert.equal(plan.require_count, 66);
    assert.equal(plan.files_to_upload, 77);
    assert.equal(plan.scope, 'offline_prepare_only');
    for (const key of ['device_deploy_authorized','device_execute_authorized','runtime_boot_requested','install_requested','autostart_requested','restart_requested']) assert.equal(plan[key], false);
    assert.equal(plan.require_touch, true);
    assert.equal(fs.existsSync(path.join(dir,'日志')), false);
    assert.throws(() => prepareManualCheck(dir), /EEXIST/);
  } finally {
    fs.rmSync(dir, {recursive: true, force: true});
  }
});

test('actual rendered entry passes fail-closed in-memory Lua scenarios without device access', () => {
  const lua = process.env.LOOM_TEST_LUA;
  assert.ok(lua && path.isAbsolute(lua), 'LOOM_TEST_LUA is required; never skip actual Lua execution');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'loom-runtime-entry-'));
  try {
    const file = path.join(dir, 'check.lua');
    fs.writeFileSync(file, renderManualCheck(identity)['scripts/check.lua'], {flag:'wx'});
    const child = spawnSync(lua, ['tests/mosaico_runtime_manual_check_test.lua', file], {encoding:'utf8', timeout:30000});
    process.stdout.write(child.stdout || '');
    process.stderr.write(child.stderr || '');
    assert.ifError(child.error);
    assert.equal(child.status, 0);
    assert.match(child.stdout, /MANUAL_RUNTIME_ENTRY_PASS 13 scenarios/);
  } finally {
    fs.rmSync(dir, {recursive:true,force:true});
  }
});
