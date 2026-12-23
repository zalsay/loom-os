// Offline preparation only. Importing this module cannot contact a device.
// The legacy stage runner/WebIM path is deliberately not used.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { prepareSession, validateManifest } from './mosaico_runtime_stage.mjs';

const digest = (bytes) => crypto.createHash('sha256').update(bytes).digest('hex');
const encoded = (value) => Buffer.from(JSON.stringify(value) + '\n');

export function renderManualCheck(manifest) {
  const id = manifest?.id;
  if (!/^[a-f0-9]{12}$/.test(id || '') || manifest.runtime_root !== `/nand/inbox/r_${id}`
      || manifest.validator_device_path !== `/nand/inbox/r_${id}/v.lua`) throw new Error('invalid Runtime identity');
  const pending = encoded({ schema: 1, nonce: id, state: 'PENDING' });
  const started = encoded({ schema: 1, nonce: id, state: 'STARTED' });
  const source = `-- One-shot manual compile/require check. No exporter, installer, boot or UI init.
local NONCE = ${JSON.stringify(id)}
local ROOT = ${JSON.stringify(manifest.runtime_root)}
local VALIDATOR = ROOT .. "/v.lua"
local SLOT = ROOT .. "/manual-check.json"
local PENDING = ${JSON.stringify(pending.toString('ascii'))}
local STARTED = ${JSON.stringify(started.toString('ascii'))}
local storage = require("storage")
local json = require("json")
local function marker(code) print("LOOM_RUNTIME_CHECK_" .. NONCE .. "_" .. code) end
local function read_exact(expected)
    local ok, body = pcall(storage.read_file, SLOT)
    return ok and type(body) == "string" and body == expected
end
if type(storage.read_file) ~= "function" or type(storage.write_file) ~= "function"
    or type(json.encode) ~= "function" or type(json.decode) ~= "function" then
    marker("API_UNAVAILABLE"); return
end
if not read_exact(PENDING) then marker("PENDING_NOT_OWNED"); return end
local wrote_ok, wrote = pcall(storage.write_file, SLOT, STARTED)
if not wrote_ok or wrote ~= true or not read_exact(STARTED) then marker("STARTED_GATE_FAILED"); return end
local function finish(state, code)
    -- Sequential ownership guard, not an atomic compare-and-swap.
    if not read_exact(STARTED) then marker("OWNER_CHANGED"); return end
    local ok, body = pcall(json.encode, {schema=1, nonce=NONCE, state=state, code=code,
        runtime_boot_requested=false, install_requested=false, autostart_requested=false})
    if not ok or type(body) ~= "string" or #body > 1024 then marker("ENCODE_FAILED"); return end
    local saved, value = pcall(storage.write_file, SLOT, body)
    if saved and value == true and read_exact(body) then marker(state) else marker("FINAL_UNKNOWN") end
end
local env = setmetatable({}, {__index=_G})
local load_ok, chunk = pcall(loadfile, VALIDATOR, "t", env)
if not load_ok or type(chunk) ~= "function" then finish("ERROR", "validator_load_failed"); return end
local ran = pcall(chunk)
if not ran then finish("ERROR", "validator_failed"); return end
local read_ok, text = pcall(storage.read_file, ROOT .. "/result.json")
if not read_ok or type(text) ~= "string" or #text > 32768 then finish("ERROR", "result_unavailable"); return end
local parsed_ok, result = pcall(json.decode, text)
if not parsed_ok or type(result) ~= "table" or result.nonce ~= NONCE
    or result.runtime_root ~= ROOT or result.source_root ~= ROOT or result.validator_path ~= VALIDATOR
    or result.status ~= "COMPILE_REQUIRE_ONLY" or result.boot_started ~= false
    or result.marker ~= "LOOM " .. NONCE .. " COMPILE_REQUIRE_ONLY"
    or result.lvgl_initialized ~= false or result.indev_registered ~= false or result.touch_function_tested ~= false then
    finish("ERROR", "result_rejected"); return
end
-- COMPLETED means only that a matching validator returned. The host must validate
-- every syntax/require item and UI gate; compile failures do not become PASS here.
finish("COMPLETED", "validator_returned")
`;
  const app = `loom_runtime_check_${id}`;
  return {
    'launcher.json': encoded({ schema_version: 1, id: app, entry: 'scripts/check.lua',
      display_name: `Loom Runtime Check ${id.slice(0, 6)}`, args: {}, order: 93, visible: true }),
    'scripts/check.lua': Buffer.from(source),
    'manual.pending.json': pending,
  };
}

export function prepareManualCheck(session) {
  const prepared = prepareSession(session);
  const evidence = path.join(session, '代码证据');
  const manifest = JSON.parse(fs.readFileSync(path.join(evidence, 'runtime-manifest.json'), 'utf8'));
  validateManifest(manifest, path.join(evidence, 'runtime-source'), path.join(evidence, 'runtime-validator.lua'));
  const artifacts = renderManualCheck(manifest);
  const artifactDir = path.join(evidence, 'manual-artifacts');
  fs.mkdirSync(artifactDir, { mode: 0o700 });
  fs.mkdirSync(path.join(artifactDir, 'scripts'), { mode: 0o700 });
  for (const [name, body] of Object.entries(artifacts)) {
    fs.writeFileSync(path.join(artifactDir, name), body, { flag: 'wx', mode: 0o600 });
  }
  const plan = {
    format: 'loom-runtime-manual-check-plan-v1', nonce: manifest.id,
    scope: 'offline_prepare_only', display_name: `Loom Runtime Check ${manifest.id.slice(0, 6)}`,
    runtime_manifest_sha256: manifest.manifest_sha256,
    runtime_root: manifest.runtime_root, app_root: `/nand/apps/loom_runtime_check_${manifest.id}`,
    files_count: manifest.files.length, require_count: manifest.require_modules.length,
    manual_report_path: `${manifest.runtime_root}/manual-check.json`,
    validator_result_path: `${manifest.runtime_root}/result.json`,
    artifacts: Object.fromEntries(Object.entries(artifacts).map(([name, body]) => [name, {bytes: body.length, sha256: digest(body)}])),
    deployment_order: ['73 source files; exact readback', 'v.lua; exact readback',
      'manual-check.json PENDING; exact readback', 'scripts/check.lua; exact readback', 'launcher.json LAST; exact readback'],
    files_to_upload: manifest.files.length + 4,
    device_requests: 0, device_deploy_authorized: false, device_execute_authorized: false,
    exporter_calls: 0, runtime_boot_requested: false, install_requested: false,
    autostart_requested: false, restart_requested: false, require_touch: true,
    limitation: 'Sequential PENDING/STARTED guards are not atomic CAS. Only one manual click after a fresh recorded baseline. COMPLETED is not Runtime acceptance.',
  };
  fs.writeFileSync(path.join(evidence, 'manual-check-plan.json'), encoded(plan), {flag: 'wx', mode: 0o600});
  return {prepared, plan};
}
