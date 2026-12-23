"""Fixed upstream overlay and one-shot offline verification. Never modifies 343."""
from pathlib import Path
import argparse,difflib,hashlib,json,re,shlex,subprocess,tempfile,time

PROJECT=Path(__file__).resolve().parents[1]
ROOT=PROJECT.parents[1]
UPSTREAM=PROJECT/'.deps/display-build-343'
DEST=PROJECT/'.deps/display-receipts-347'
COMP=Path('components/display_service')
SDK=ROOT/'firmware/.build-cache/builds/2026-10-27-native-control-01/esp-idf'
PINS={
 'src/display_service.c':'1cd3d1d09bfdd566349fe2ccb4d0c73a379c13ffcddc993727166bf094e03e3a',
 'src/display_service_lvgl.c':'2fca7ee0e4e67b9d585095ae453962c416dd14824538f77eac48093b69bf2e4d',
 'src/display_service_internal.h':'a378ee77b7aa02a9f63ae17a4cf3eff3c1eeaf1a07b59bf4fafec5882c3ee856',
 'include/display_service.h':'93dcf6015f45d012bf2af738fed475b112e6b05eff46631f368d9053e5846c1c'}
SCENARIOS=('teardown_ok','teardown_empty','home_lock_error','touch_error',
 'display_error','deinit_error','sticky_no_retry','quiesce_teardown_error',
 'pause_error','presenter_error','failed_open_retains_slot','failed_open_dual_errors',
 'successful_acquire','receipt_bad_handle','receipt_null','receipt_busy',
 'quarantine_not_valid','quarantine_not_free','quarantine_not_reallocated',
 'quarantine_abort_no_reopen','handoff_cleanup_error','handoff_restore_error',
 'handoff_clean_rollback','handoff_success','quarantined_validation',
 'close_cleanup_error','close_slot_error','close_success')

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):
    with p.open('x') as f:json.dump(v,f,ensure_ascii=False,indent=2)
def once(s,old,new):
    assert s.count(old)==1,old[:90]
    return s.replace(old,new)
def function(s,name):
    # Match a definition, not a forward declaration. Token scanning ignores
    # comments/quoted strings, preserving the exact source bytes in the body.
    pattern=r'(?m)^(?:static )?[A-Za-z_][A-Za-z_0-9 *]*\s'+re.escape(name)+r'\([^;]*?\)\n\{'
    match=re.search(pattern,s);assert match,name
    depth=1;start=match.end()
    for token in re.finditer(r'/\*[\s\S]*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\x27(?:\\.|[^\x27\\])*\x27|[{}]',s[start:]):
        if token.group()=='{':depth+=1
        elif token.group()=='}':
            depth-=1
            if depth==0:return s[match.start():start+token.end()]
    raise ValueError('Unclosed '+name)
def replace_function(s,name,new):return once(s,function(s,name),new.strip())

RECEIPT_TYPE='''typedef enum {
    DISPLAY_SERVICE_CLEANUP_NONE = 0,
    DISPLAY_SERVICE_CLEANUP_HOME_LOCK,
    DISPLAY_SERVICE_CLEANUP_TOUCH,
    DISPLAY_SERVICE_CLEANUP_DISPLAY,
    DISPLAY_SERVICE_CLEANUP_ADAPTER,
    DISPLAY_SERVICE_CLEANUP_QUIESCE,
} display_service_cleanup_step_t;

typedef struct {
    esp_err_t operation_error;
    esp_err_t cleanup_error;
    esp_err_t restore_error;
    display_service_cleanup_step_t failed_step;
    bool cleanup_attempted;
    bool teardown_reported_ok; /* leaf return codes only, not hardware proof */
    bool quarantined;          /* terminal: no retry, free, or slot reuse */
} display_service_failure_receipt_t;

/* Lifecycle and this query must be serialized by the same owning task.
 * Not an ISR/callback API. On failed open, a non-NULL output is a retained
 * receipt-only handle, NOT a usable session or permission to call close. */
esp_err_t display_service_session_get_failure(
    display_service_session_handle_t session,
    display_service_failure_receipt_t *out_failure);

'''
QUERY='''esp_err_t display_service_session_get_failure(
    display_service_session_handle_t session,
    display_service_failure_receipt_t *out_failure)
{
    if (!out_failure) return ESP_ERR_INVALID_ARG;
    memset(out_failure, 0, sizeof(*out_failure));
    if (!session || !display_service_session_slot_contains(session) ||
            !s_display.present_handoff_mutex) return ESP_ERR_INVALID_ARG;
    if (xSemaphoreTake(s_display.present_handoff_mutex,
            pdMS_TO_TICKS(1000)) != pdTRUE) return ESP_ERR_TIMEOUT;
    esp_err_t ret = session->active ? ESP_OK : ESP_ERR_INVALID_STATE;
    if (ret == ESP_OK) *out_failure = session->failure;
    xSemaphoreGive(s_display.present_handoff_mutex);
    return ret;
}'''
TEARDOWN='''static esp_err_t display_service_lvgl_present_teardown(
    struct display_service_session_t *session)
{
    if (session->failure.quarantined) {
        return session->failure.cleanup_error != ESP_OK ?
            session->failure.cleanup_error : ESP_ERR_INVALID_STATE;
    }
    session->failure.cleanup_attempted = true;
    session->failure.teardown_reported_ok = false;
    esp_err_t ret = ESP_OK;
    display_service_cleanup_step_t step = DISPLAY_SERVICE_CLEANUP_NONE;
    display_service_touch_forward_stop_internal(session);
    if (session->lvgl_home_indicator) {
        step = DISPLAY_SERVICE_CLEANUP_HOME_LOCK;
        ret = esp_lv_adapter_lock(1000);
        if (ret != ESP_OK) goto failed;
        if (lv_obj_is_valid(session->lvgl_home_indicator)) {
            lv_obj_delete(session->lvgl_home_indicator);
        }
        session->lvgl_home_indicator = NULL;
        esp_lv_adapter_unlock();
    }
    if (session->lvgl_touch_indev) {
        step = DISPLAY_SERVICE_CLEANUP_TOUCH;
        ret = esp_lv_adapter_unregister_touch(session->lvgl_touch_indev);
        if (ret != ESP_OK) goto failed;
        session->lvgl_touch_indev = NULL;
    }
    if (session->lvgl_display) {
        step = DISPLAY_SERVICE_CLEANUP_DISPLAY;
        ret = esp_lv_adapter_unregister_display(session->lvgl_display);
        if (ret != ESP_OK) goto failed;
        session->lvgl_display = NULL;
    }
    if (s_adapter_initialized) {
        step = DISPLAY_SERVICE_CLEANUP_ADAPTER;
        ret = esp_lv_adapter_deinit();
        if (ret != ESP_OK) goto failed;
        s_adapter_initialized = false;
        s_adapter_started = false;
    }
    session->producer_generation = 0;
    session->failure.teardown_reported_ok = true;
    return ESP_OK;
failed:
    session->failure.cleanup_error = ret;
    session->failure.failed_step = step;
    session->failure.quarantined = true;
    session->closing = true;
    return ret;
}'''

def overlay():
    original={n:(UPSTREAM/COMP/n).read_text() for n in PINS}
    assert all(sha(UPSTREAM/COMP/n)==v for n,v in PINS.items())
    out=dict(original)
    n='include/display_service.h'
    out[n]=once(out[n],'esp_err_t display_service_open(',RECEIPT_TYPE+'esp_err_t display_service_open(')
    n='src/display_service_internal.h'
    out[n]=once(out[n],'    bool closing;','    bool closing;\n    display_service_failure_receipt_t failure;')
    out[n]=once(out[n],'On failure the session is freed.','On failure the session is retained and quarantined (receipt-only handle).')
    n='src/display_service.c';s=out[n]
    s=once(s,'session->active;\n}', 'session->active && !session->failure.quarantined;\n}')
    s=once(s,'    SemaphoreHandle_t raw_io_mutex = session->raw_io_mutex;',
        '    if (session->failure.quarantined) {\n        xSemaphoreGive(s_display.present_handoff_mutex);\n        return ESP_ERR_INVALID_STATE;\n    }\n    SemaphoreHandle_t raw_io_mutex = session->raw_io_mutex;')
    s=once(s,'    if (session->active) {\n        session->closing = false;',
        '    if (session->active && !session->failure.quarantined) {\n        session->closing = false;')
    s=once(s,'    if (!session->active || session->closing) {',
        '    if (!session->active || session->closing || session->failure.quarantined) {')
    s=once(s,'        (void)display_service_session_free_internal(session);\n        return ret;',
        '        /* No proof that failed acquisition left no live resources. */\n        session->failure.operation_error = ret;\n        session->failure.quarantined = true;\n        session->closing = true;\n        *ret_session = session; /* receipt-only, never a usable session */\n        return ret;')
    s=once(s,'static esp_err_t display_service_recover_baseline(uint32_t timeout_ms)\n{',
        'static esp_err_t display_service_recover_baseline(uint32_t timeout_ms)\n{\n    if (s_display.sessions[0].failure.quarantined) return ESP_ERR_INVALID_STATE;')
    s=once(s,'    const display_service_present_producer_t *previous_p =',
        '    if (s_display.sessions[0].failure.quarantined) return ESP_ERR_INVALID_STATE;\n    const display_service_present_producer_t *previous_p =')
    s=once(s,'        display_present_lease_abort_handoff(&s_display.present_lease);\n        return ret;',
        '        if (s_display.sessions[0].failure.quarantined)\n            display_present_lease_fault(&s_display.present_lease);\n        else\n            display_present_lease_abort_handoff(&s_display.present_lease);\n        return ret;')
    s=once(s,'                 next->identity, esp_err_to_name(failed_quiesce));\n    }',
        '                 next->identity, esp_err_to_name(failed_quiesce));\n        if (next->identity == &s_display.sessions[0]) {\n            struct display_service_session_t *s = &s_display.sessions[0];\n            if (s->failure.cleanup_error == ESP_OK) {\n                s->failure.cleanup_error = failed_quiesce;\n                s->failure.failed_step = DISPLAY_SERVICE_CLEANUP_QUIESCE;\n            }\n            s->failure.quarantined = true;\n            s->closing = true;\n        }\n        display_present_lease_fault(&s_display.present_lease);\n        return ret; /* never reactivate baseline over unquiesced resources */\n    }')
    s=once(s,'        (void)display_service_recover_baseline(timeout_ms);',
        '        s_display.sessions[0].failure.restore_error = restore_ret;\n        s_display.sessions[0].failure.quarantined = true;\n        s_display.sessions[0].closing = true;\n        /* Terminal this attempt: no automatic recovery/retry. */')
    validate=function(s,'display_service_presenter_validate')
    s=once(s,validate,validate.replace('    return display_present_lease_validate(',
        '    if (s_display.sessions[0].failure.quarantined) return false;\n    return display_present_lease_validate('))
    close=function(s,'display_service_close')
    close=close.replace('            display_service_session_abort_close_internal(session);',
        '            session->failure.operation_error = err;\n            session->failure.quarantined = true;\n            session->closing = true;')
    close=close.replace('        display_service_session_abort_close_internal(session);',
        '        session->failure.operation_error = err;\n        session->failure.quarantined = true;\n        session->closing = true;')
    close=once(close,'    ESP_RETURN_ON_ERROR(\n        display_service_session_free_internal(session),\n        TAG, "release display session slot");',
        '    err = display_service_session_free_internal(session);\n    if (err != ESP_OK) {\n        session->failure.operation_error = err;\n        session->failure.quarantined = true;\n        session->closing = true;\n        return err;\n    }')
    s=replace_function(s,'display_service_close',close)
    s=once(s,'bool display_service_session_is_valid(',QUERY+'\n\nbool display_service_session_is_valid(')
    out[n]=s
    n='src/display_service_lvgl.c';s=out[n]
    s=replace_function(s,'display_service_lvgl_present_teardown',TEARDOWN)
    q=function(s,'display_service_lvgl_present_quiesce')
    q=once(q,'    ESP_RETURN_ON_FALSE(',
        '    if (session && session->failure.quarantined) return\n        session->failure.cleanup_error != ESP_OK ? session->failure.cleanup_error : ESP_ERR_INVALID_STATE;\n    ESP_RETURN_ON_FALSE(')
    q=once(q,'    display_service_lvgl_present_teardown(session);\n    return ESP_OK;',
        '    return display_service_lvgl_present_teardown(session);')
    s=replace_function(s,'display_service_lvgl_present_quiesce',q)
    # Activation keeps its primary error; teardown stores secondary error.
    out[n]=s
    return original,out

def run(command,cwd=None,timeout=30):
    r=subprocess.run(command,cwd=cwd,capture_output=True,text=True,timeout=timeout)
    body=r.stdout+r.stderr;print(body,end='' if body.endswith('\n') else '\n',flush=True)
    return dict(command=command,cwd=str(cwd) if cwd else None,exit=r.returncode,output=body)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',required=True,type=Path);args=ap.parse_args()
    start=time.monotonic();report=dict(passed=False,device_requests=0,full_idf_link=False,scenarios=[],cross_compile=[])
    with args.output.open('x') as stream:
        try:
            original,patched=overlay()
            DEST.mkdir() # exclusive: one candidate, no previous stage reuse
            for n,body in patched.items():
                p=DEST/COMP/n;p.parent.mkdir(parents=True,exist_ok=True)
                with p.open('x') as f:f.write(body)
            diff=''.join(''.join(difflib.unified_diff(original[n].splitlines(True),patched[n].splitlines(True),fromfile='343/'+n,tofile='347/'+n)) for n in PINS)
            with args.output.with_suffix('.patch').open('x') as f:f.write(diff)
            report['upstream_pins']=PINS
            report['overlay_sha256']={n:sha(DEST/COMP/n) for n in PINS}
            # Execute exact definition bytes, not a hand-reimplemented policy.
            names=('display_service_session_slot_contains','display_service_session_valid_internal',
                'display_service_session_alloc_internal','display_service_session_free_internal',
                'display_service_session_begin_close_internal','display_service_session_abort_close_internal',
                'display_service_session_get_failure','display_service_session_acquire_producer_internal',
                'display_service_handoff','display_service_presenter_validate','display_service_close')
            pieces=[function(patched['src/display_service.c'],n) for n in names]
            pieces += [function(patched['src/display_service_lvgl.c'],n) for n in
                ('display_service_lvgl_present_teardown','display_service_lvgl_present_quiesce')]
            report['extracted_functions']={n:hashlib.sha256(body.encode()).hexdigest() for n,body in zip(names+('display_service_lvgl_present_teardown','display_service_lvgl_present_quiesce'),pieces)}
            generated=args.output.with_suffix('.functions.inc')
            with generated.open('x') as f:f.write('\n\n'.join(pieces)+'\n')
            includes=[PROJECT/'tests/receipt_shim',PROJECT/'tests/display_shim',DEST/COMP/'include',DEST/COMP/'src',
                UPSTREAM/COMP/'src',SDK/'components/esp_common/include',UPSTREAM/'build/config',args.output.resolve().parent]
            with tempfile.TemporaryDirectory(prefix='loom-receipts-') as temp:
                binary=Path(temp)/'test'
                command=['/usr/bin/clang','-std=c11','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-g',
                    '-DFUNCTIONS_INCLUDE="'+str(generated.resolve())+'"',*['-I'+str(p) for p in includes],
                    str(PROJECT/'tests/test_display_receipts.c'),str(UPSTREAM/COMP/'src/display_present_lease.c'),'-o',str(binary)]
                report['host_compile']=run(command);assert report['host_compile']['exit']==0,'host compile failed; no retry'
                for name in SCENARIOS:
                    r=run([str(binary),name],timeout=3);report.setdefault('host_receipts',[]).append(r)
                    assert r['exit']==0 and r['output']=='PASS '+name+'\n',name
                    report['scenarios'].append(name)
            entries=json.loads((UPSTREAM/'build/compile_commands.json').read_text())
            for source in ('display_service.c','display_service_lvgl.c'):
                old=UPSTREAM/COMP/'src'/source
                entry=[e for e in entries if e['file']==str(old)];assert len(entry)==1
                entry=entry[0];command=shlex.split(entry['command'])
                assert Path(entry['directory']).resolve()==(UPSTREAM/'build').resolve()
                assert command.count('-c')==command.count('-o')==1
                assert command[command.index('-c')+1]==str(old)
                assert not any(x in command for x in ('-MF','-MD','-MMD','-MJ','-save-temps'))
                output=args.output.with_name(source+'.riscv.o').resolve();assert not output.exists()
                command[command.index('-c')+1]=str(DEST/COMP/'src'/source)
                command[command.index('-o')+1]=str(output)
                command[1:1]=['-I'+str(DEST/COMP/'include'),'-I'+str(DEST/COMP/'src')]
                assert not any('shim' in x for x in command)
                r=run(command,cwd=UPSTREAM/'build');report['cross_compile'].append(r);assert r['exit']==0
                report.setdefault('objects',[]).append(dict(path=str(output),bytes=output.stat().st_size,sha256=sha(output)))
            assert all(sha(UPSTREAM/COMP/n)==v for n,v in PINS.items())
            assert report['overlay_sha256']=={n:sha(DEST/COMP/n) for n in PINS}
            report['actual_tests']=len(report['scenarios']);report['passed']=tuple(report['scenarios'])==SCENARIOS
        except Exception as e:report.update(exception_class=type(e).__name__,detail=str(e))
        finally:
            report['seconds']=round(time.monotonic()-start,6)
            json.dump(report,stream,ensure_ascii=False,indent=2)
    print('347 UPSTREAM OFFLINE PASS='+str(report['passed'])+'; OBJECTS ONLY; DEVICE0; RUNTIME_NOT_READY',flush=True)
    return 0 if report['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
