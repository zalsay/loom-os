"""354: source-bound host probes of unsafe completion claims, NOT a fix.

Extract exact real function definitions; only types, RTOS scheduling, backend,
and resource release are fakes. Never runs Lua VM/IDF/device/353 overlay.
"""
from pathlib import Path
import argparse, hashlib, importlib.util, json, os, subprocess, time

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parents[1]
UPSTREAM = PROJECT / '.deps/display-build-343'
SDK = ROOT / 'firmware/.build-cache/builds/2026-10-27-native-control-01/esp-idf'
LUA = 'third-party/esp-claw/components/lua_modules/lua_module_lvgl/src/lua_lvgl_runtime.c'
VM = 'third-party/esp-claw/components/claw_capabilities/cap_lua/src/cap_lua_runtime.c'
JOB = 'third-party/esp-claw/components/claw_capabilities/cap_lua/src/cap_lua_async.c'
ADAPTER = 'components/esp_lvgl_present/src/adapter/esp_lv_adapter.c'
RAW = 'components/display_service/src/display_service_raw.c'
LVGL = 'components/display_service/src/display_service_lvgl.c'
PINS = {
    LUA: 'b53edb2c84d03de3eaaf7e36f3c142178e5fb397f46dcb04272ab556b3ff487a',
    VM: 'd66d6054df20b269e4cb8be2658d889831b2d68cd18a1f4fe89f860ff4db54e7',
    JOB: '15eeb15ce438cd0a18ef837955740a053c14199f6a4b850a7ab2984c63e0cdd3',
    ADAPTER: '149a93025f20f7f6a381895a97a844a3a296495d978dc0d19a21c8f14ce75825',
    'components/esp_lvgl_present/src/adapter/adapter_internal.h': '8ab72e62a8422bbc445a64a04aac365086b0fe3bcb553e33e4702a84cc576288',
    'components/esp_lvgl_present/src/input/esp_lv_adapter_input_touch.c': '579732d4f11b871cc7f6827445103cd82bcae8c9e599a13479b9bc7f4fbed67c',
    RAW: '0f734e6c8e475f8703a674308d80313d04392a88ec51b2623154c7c859ef0868',
    LVGL: '2fca7ee0e4e67b9d585095ae453962c416dd14824538f77eac48093b69bf2e4d',
    'third-party/esp-claw/components/claw_capabilities/cap_lua/include/cap_lua.h': 'f3608f2c68dc86442f12b39893cd156e63591e2cf0a12e80a69f2e31b457f492',
}
DYNAMIC = (
    (LUA, 'lua_lvgl_quiesce_runtime'),
    (LUA, 'lua_lvgl_session_cleanup_cb'),
    (LUA, 'lua_lvgl_deinit_runtime'),
    (LUA, 'lua_lvgl_exit_cleanup'),
    (VM, 'cap_lua_run_exit_cleanups'),
    (ADAPTER, 'esp_lv_adapter_pause'),
    (RAW, 'display_service_raw_touch_stop'),
    (JOB, 'cap_lua_status_is_terminal'),
    (JOB, 'cap_lua_slot_is_terminal'),
    (JOB, 'cap_lua_wait_for_terminal'),
    (JOB, 'cap_lua_stop_slot_and_wait'),
    (LVGL, 'display_service_lvgl_prepare_close_internal'),
)
STATIC = (
    (LUA, 'lua_lvgl_release_runtime_locked'),
    (VM, 'cap_lua_runtime_execute_file'),
    (JOB, 'cap_lua_job_task'),
    (JOB, 'cap_lua_finish_job'),
    (ADAPTER, 'esp_lv_adapter_deinit'),
    ('components/esp_lvgl_present/src/input/esp_lv_adapter_input_touch.c', 'lvgl_touch_read'),
    ('components/esp_lvgl_present/src/input/esp_lv_adapter_input_touch.c', 'esp_lv_adapter_unregister_touch'),
)
CASES = (
    ('clean_exit', 'control'),
    ('close_busy_exit', 'hazard'),
    ('quiesce_then_skipped_cleanup', 'hazard'),
    ('cleanup_lock_failure', 'hazard'),
    ('cleanup_success', 'control'),
    ('adapter_pending_ack', 'hazard'),
    ('adapter_self_pause', 'hazard'),
    ('adapter_external_ack', 'control'),
    ('adapter_timeout', 'control'),
    ('raw_stop_timeout', 'control'),
    ('raw_stop_ack', 'limited_ack'),
    ('job_already_terminal_retained', 'hazard'),
    ('job_becomes_terminal_retained', 'hazard'),
    ('job_wait_timeout', 'control'),
    ('job_identity_reject', 'control'),
)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def save(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--output', type=Path, required=True)
    args = ap.parse_args()
    started = time.monotonic()
    report = dict(schema=1, passed=False, device_requests=0, sdk_compile=False,
                  production_changes=False, runtime_ready=False, deployment_ready=False,
                  real_vm_executed=False, real_rtos_executed=False,
                  threaded_interleavings=False, hazards_fixed=False,
                  compile=[], scenarios=[], source_audit=[])
    artifacts = args.output.parent / 'handoff-artifacts'
    artifacts.mkdir()
    def run(command, timeout):
        start = time.monotonic()
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                                timeout=timeout, env={**os.environ,
                                'ASAN_OPTIONS': 'detect_leaks=1:abort_on_error=1',
                                'UBSAN_OPTIONS': 'halt_on_error=1:print_stacktrace=1'})
        output = result.stdout + result.stderr
        print(output, end='' if output.endswith('\n') else '\n', flush=True)
        return dict(command=[str(p) for p in command], exit=result.returncode,
                    output=output, seconds=round(time.monotonic()-start, 6))
    try:
        helper = PROJECT / 'tools/display_receipts.py'
        assert sha(helper) == 'd2bebeae30f99bc5c8582e2fb5ef50959e107e39589250a4bd20bbcf175535d7'
        spec = importlib.util.spec_from_file_location('extract354', helper)
        extract = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(extract)
        for name, expected in PINS.items():
            assert sha(UPSTREAM / name) == expected, name
        bodies = {}
        for mode, items in (('executed_with_fakes', DYNAMIC), ('static_only', STATIC)):
            for path, name in items:
                source = (UPSTREAM / path).read_text()
                body = extract.function(source, name)
                bodies[name] = body
                (artifacts / (name + '.c.txt')).write_text(body + '\n')
                report['source_audit'].append(dict(path=path, name=name, mode=mode,
                    file_sha256=PINS[path], function_sha256=hashlib.sha256(body.encode()).hexdigest(),
                    line=source[:source.index(body)].count('\n')+1))
        def ordered(name, *tokens):
            body = bodies[name]
            position = -1
            for token in tokens:
                position = body.index(token, position+1)
        ordered('lua_lvgl_deinit_runtime', 'lua_lvgl_quiesce_runtime()',
                'display_service_close(session)', 'if (err != ESP_OK)', 'return err;')
        ordered('cap_lua_runtime_execute_file', 'cap_lua_run_exit_cleanups(L);', 'lua_close(L);')
        ordered('cap_lua_job_task', 'cap_lua_runtime_execute_file', 'cap_lua_finish_job(ctx, err == ESP_OK')
        ordered('cap_lua_finish_job', 'CAP_LUA_JOB_STOPPED', 'task_handle = NULL', 'CAP_LUA_JOB_EVENT_TERMINAL')
        assert '(void)lua_lvgl_deinit_runtime();' in bodies['lua_lvgl_exit_cleanup']
        assert 'cleanup_cb(session, cleanup_user_ctx);' in bodies['display_service_lvgl_prepare_close_internal']
        assert 's_lvgl.runtime_owner = NULL;' in bodies['lua_lvgl_release_runtime_locked']
        assert 'vTaskDeleteWithCaps' in bodies['esp_lv_adapter_deinit']
        (artifacts / 'extracted.inc').write_text('\n\n'.join(bodies[n] for _, n in DYNAMIC)+'\n')
        save(artifacts / 'source-audit.json', dict(inputs=PINS, functions=report['source_audit'],
            dynamic_functions=len(DYNAMIC), static_functions=len(STATIC),
            static_checks='textual call ordering only; not VM/worker execution'))
        # esp_err.h -> esp_compiler.h needs a config header. This is an empty
        # host-only fake, not a generated or edited firmware configuration.
        (artifacts / 'sdkconfig.h').write_text('/* 354 empty HOST FAKE config */\n')
        executable = artifacts / 'test_exit_handoff'
        command = ['/usr/bin/clang', '-std=c11', '-g', '-O1', '-Wall', '-Wextra', '-Werror',
                   '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                   '-I'+str(artifacts), '-I'+str(SDK/'components/esp_common/include'),
                   str(PROJECT/'tests/test_exit_handoff.c'), '-o', str(executable)]
        print('354 ONE ASAN/UBSAN HOST COMPILE; EXACT FUNCTIONS + FAKE DEPENDENCIES', flush=True)
        receipt = run(command, 25)
        report['compile'].append(receipt)
        assert receipt['exit'] == 0, 'first compile failure retained; no retry'
        report['executable_sha256'] = sha(executable)
        for case, kind in CASES:
            print('354 probe '+case+' ['+kind+']', flush=True)
            receipt = run([str(executable), case], 3)
            receipt.update(case=case, classification=kind)
            report['scenarios'].append(receipt)
            assert receipt['exit'] == 0 and receipt['output'].endswith('PASS '+case+'\n'), case
        report['passed'] = True
        print('354 PASS: 15 EXPECTED-BEHAVIOR PROBES; HAZARDS STILL PRESENT; DEVICE0; RUNTIME_NOT_READY', flush=True)
    except Exception as error:
        report['error'] = dict(type=type(error).__name__, detail=str(error))
        raise
    finally:
        report['seconds'] = round(time.monotonic()-started, 6)
        save(args.output, report)

if __name__ == '__main__':
    main()
