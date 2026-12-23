"""353: real exit dispatch pin candidate; one attempt, objects only, no device."""
from pathlib import Path
import argparse,difflib,hashlib,json,shlex,tempfile,time
import display_receipts as frozen
import display_receipts_compile as context

PROJECT,ROOT,UPSTREAM,COMP,SDK=frozen.PROJECT,frozen.ROOT,frozen.UPSTREAM,frozen.COMP,frozen.SDK
DEST=PROJECT/'.deps/display-dispatch-353'
RAW='src/display_service_raw.c'
RAW_SHA='0f734e6c8e475f8703a674308d80313d04392a88ec51b2623154c7c859ef0868'
SCENARIOS=('explicit_success','gesture_once','invalid_and_closed','copied_before_callback',
    'callback_inflight','self_close_rejected','capacity_reject','return_lock_failure',
    'dispatcher_lock_failure','close_wins','concurrent_requests')

DISPATCH=r'''/* Caller holds present_handoff_mutex; helper attempts release on every path.
 * A failed return-lock keeps the pin permanently: never replay the callback.
 * Pin covers callback/context use, NOT the enclosing touch task/ISR lifetime. */
static esp_err_t display_service_exit_dispatch_locked(
    struct display_service_session_t *session)
{
    esp_err_t ret = ESP_OK;
    if (!session->active) ret = ESP_ERR_NOT_FOUND;
    else if (session->closing || session->failure.quarantined)
        ret = ESP_ERR_INVALID_STATE;
    else if (!session->exit_request_cb) ret = ESP_ERR_NOT_SUPPORTED;
    else if (session->exit_in_flight >= DISPLAY_SERVICE_EXIT_DISPATCH_LIMIT)
        ret = ESP_ERR_TIMEOUT;
    if (ret != ESP_OK) {
        if (xSemaphoreGive(s_display.present_handoff_mutex) != pdTRUE)
            return ESP_FAIL;
        return ret;
    }
    ++session->exit_in_flight;
    display_service_session_exit_request_cb_t callback = session->exit_request_cb;
    void *user_ctx = session->cleanup_user_ctx;
    if (xSemaphoreGive(s_display.present_handoff_mutex) != pdTRUE)
        return ESP_FAIL; /* retained pin; no callback */
    callback(session, user_ctx);
    if (xSemaphoreTake(s_display.present_handoff_mutex,
            pdMS_TO_TICKS(1000)) != pdTRUE)
        return ESP_ERR_TIMEOUT; /* callback ran; retained pin; no retry */
    if (session->exit_in_flight == 0) {
        xSemaphoreGive(s_display.present_handoff_mutex);
        return ESP_ERR_INVALID_STATE;
    }
    --session->exit_in_flight;
    if (xSemaphoreGive(s_display.present_handoff_mutex) != pdTRUE) {
        ++session->exit_in_flight; /* failed Give retains ownership */
        return ESP_FAIL;
    }
    return ESP_OK;
}'''

REQUEST=r'''esp_err_t display_service_request_exit(void)
{
    if (!s_display.present_handoff_mutex) return ESP_ERR_INVALID_STATE;
    if (xSemaphoreTake(s_display.present_handoff_mutex,
            pdMS_TO_TICKS(1000)) != pdTRUE) return ESP_ERR_TIMEOUT;
    return display_service_exit_dispatch_locked(&s_display.sessions[0]);
}'''

GESTURE=r'''bool display_service_process_exit_gesture_internal(
    struct display_service_session_t *session,
    const display_service_touch_snapshot_t *snapshot,
    int32_t display_height)
{
    if (!session || !display_service_session_slot_contains(session) ||
            !snapshot || display_height <= 0 || !s_display.present_handoff_mutex)
        return false;
    if (xSemaphoreTake(s_display.present_handoff_mutex,
            pdMS_TO_TICKS(1000)) != pdTRUE) return false;
    if (!session->active || session->closing || session->failure.quarantined) {
        xSemaphoreGive(s_display.present_handoff_mutex);
        return false;
    }
    const bool pressed = snapshot->count > 0;
    const int32_t y = pressed ? snapshot->points[0].y : 0;
    if (pressed && !session->exit_gesture_tracking) {
        session->exit_gesture_tracking = true;
        session->exit_gesture_captured = false;
        session->exit_request_sent = false;
        session->exit_gesture_start_y = y;
    }
    if (pressed && session->exit_gesture_tracking &&
            session->exit_gesture_start_y >=
                (int64_t)display_height - DISPLAY_SERVICE_EXIT_GESTURE_START_HEIGHT &&
            (int64_t)session->exit_gesture_start_y - y >=
                DISPLAY_SERVICE_EXIT_GESTURE_MIN_DY)
        session->exit_gesture_captured = true;
    const bool captured = session->exit_gesture_captured;
    const bool dispatch = captured && !session->exit_request_sent &&
        session->exit_request_cb != NULL;
    if (dispatch) session->exit_request_sent = true;
    if (!pressed) {
        session->exit_gesture_tracking = false;
        session->exit_gesture_captured = false;
    }
    if (dispatch) {
        esp_err_t ret = display_service_exit_dispatch_locked(session);
        if (ret != ESP_OK) ESP_LOGW(TAG, "exit dispatch failed: %d", (int)ret);
    } else {
        xSemaphoreGive(s_display.present_handoff_mutex);
    }
    return captured; /* no session access after dispatch releases its pin */
}'''

def overlay():
    _,old=frozen.overlay()
    assert all(hashlib.sha256(body.encode()).hexdigest()==frozen.sha(context.PREVIOUS/COMP/n) for n,body in old.items())
    assert frozen.sha(UPSTREAM/COMP/RAW)==RAW_SHA
    old[RAW]=(UPSTREAM/COMP/RAW).read_text()
    out=dict(old)
    n='src/display_service_internal.h'
    out[n]=frozen.once(out[n],'struct display_service_session_t {',
        '#define DISPLAY_SERVICE_EXIT_DISPATCH_LIMIT 8U\n\nstruct display_service_session_t {')
    out[n]=frozen.once(out[n],'    bool closing;',
        '    bool closing;\n    /* All accesses under present_handoff_mutex. No whole-task join proof. */\n    uint32_t exit_in_flight;')
    n='src/display_service.c';s=out[n]
    s=frozen.once(s,'bool display_service_process_exit_gesture_internal(',DISPATCH+'\n\nbool display_service_process_exit_gesture_internal(')
    s=frozen.replace_function(s,'display_service_request_exit',REQUEST)
    s=frozen.replace_function(s,'display_service_process_exit_gesture_internal',GESTURE)
    for name,anchor in (
        ('display_service_session_begin_close_internal','    session->closing = true;'),
        ('display_service_session_free_internal','    SemaphoreHandle_t raw_io_mutex = session->raw_io_mutex;')):
        body=frozen.function(s,name)
        body=frozen.once(body,anchor,
            '    if (session->exit_in_flight != 0) {\n'
            '        xSemaphoreGive(s_display.present_handoff_mutex);\n'
            '        return ESP_ERR_TIMEOUT; /* no close state/cleanup/free */\n'
            '    }\n'+anchor)
        s=frozen.replace_function(s,name,body)
    out[n]=s
    n='include/display_service.h'
    out[n]=frozen.once(out[n],'esp_err_t display_service_request_exit(void);',
        '/* Task context only. Owner serializes lifecycle and keeps callback context\n'
        ' * alive until successful close plus external producer joins. Exit dispatch\n'
        ' * pins copied callback/context. Close returns ESP_ERR_TIMEOUT BEFORE\n'
        ' * cleanup if pinned (including synchronous self-close); no implicit retry.\n'
        ' * Request may report timeout AFTER callback ran if return-lock failed;\n'
        ' * never replay it on that basis. Gesture bool does not report this error.\n'
        ' * This does not fence outer touch callers, observers, ISR or renderers. */\n'
        'esp_err_t display_service_request_exit(void);')
    assert out['src/display_service_lvgl.c']==old['src/display_service_lvgl.c'] and out[RAW]==old[RAW]
    return old,out

def compile_argv(entry,source,output):
    assert source in ('display_service.c','display_service_lvgl.c','display_service_raw.c')
    old=UPSTREAM/COMP/'src'/source
    assert Path(entry['directory']).resolve()==(UPSTREAM/'build').resolve() and entry['file']==str(old)
    command=shlex.split(entry['command'])
    assert command[0]==str(context.COMPILER) and command.count('-c')==command.count('-o')==1
    assert command[command.index('-c')+1]==str(old)
    forbidden=('-M','-save-temps','-fprofile','--coverage','-ftest-coverage','-fstack-usage','-fdump','-fopt-info','-Wp,')
    assert not any(x.startswith(forbidden) or 'shim' in x for x in command)
    assert all(x=='@'+str(context.CFLAGS) for x in command if x.startswith('@'))
    assert output.is_absolute() and output.name==source+'.riscv.o' and not output.exists()
    assert not output.resolve().is_relative_to(PROJECT.resolve())
    command[command.index('-c')+1]=str(DEST/COMP/'src'/source)
    command[command.index('-o')+1]=str(output)
    command[1:1]=['-I'+str(DEST/COMP/'include'),'-I'+str(DEST/COMP/'src'),'-I'+str(UPSTREAM/COMP/'src')]
    return command

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',required=True,type=Path);args=ap.parse_args()
    output=args.output.resolve();assert not output.is_relative_to(PROJECT.resolve())
    started=time.monotonic()
    report=dict(passed=False,device_requests=0,full_idf_link=False,runtime_ready=False,deployment_ready=False,
        host_compiles=[],host_receipts=[],cross_compile=[],objects=[],scenarios=[],cross_status={n:'not_run' for n in
        ('display_service.c','display_service_lvgl.c','display_service_raw.c')})
    sources={PROJECT/n:frozen.sha(PROJECT/n) for n in ('tools/display_dispatch.py','tests/test_display_dispatch.c','DISPATCH.md','tests/test_display_receipts.c')}
    with output.open('x') as stream:
        try:
            assert all(frozen.sha(p)==h for p,h in context.PINS.items())
            response=shlex.split(context.CFLAGS.read_text())
            assert not any(x.startswith(('@','-M','-o','-save-temps','-fdump','-fprofile')) for x in response)
            old,patched=overlay();DEST.mkdir()
            for n,body in patched.items():
                path=DEST/COMP/n;path.parent.mkdir(parents=True,exist_ok=True)
                with path.open('x') as f:f.write(body)
            report['input_pins']={str(p.relative_to(ROOT)):h for p,h in (context.PINS|sources).items()}
            report['raw_pin']=RAW_SHA
            report['overlay_sha256']={n:frozen.sha(DEST/COMP/n) for n in patched}
            with output.with_suffix('.patch').open('x') as f:
                f.write(''.join(''.join(difflib.unified_diff(old[n].splitlines(True),patched[n].splitlines(True),fromfile='347-or-343/'+n,tofile='353/'+n)) for n in patched))
            regression=('display_service_session_slot_contains','display_service_session_valid_internal',
                'display_service_session_alloc_internal','display_service_session_free_internal',
                'display_service_session_begin_close_internal','display_service_session_abort_close_internal',
                'display_service_session_get_failure','display_service_session_acquire_producer_internal',
                'display_service_handoff','display_service_presenter_validate','display_service_close')
            lvgl=('display_service_lvgl_present_teardown','display_service_lvgl_present_quiesce')
            dispatch=('display_service_session_slot_contains','display_service_session_valid_internal',
                'display_service_session_alloc_internal','display_service_session_free_internal',
                'display_service_session_begin_close_internal','display_service_exit_dispatch_locked',
                'display_service_request_exit','display_service_process_exit_gesture_internal','display_service_close')
            generated={}
            for label,names in (('regression',regression),('dispatch',dispatch)):
                pairs=[(n,frozen.function(patched['src/display_service.c'],n)) for n in names]
                if label=='regression':pairs.extend((n,frozen.function(patched['src/display_service_lvgl.c'],n)) for n in lvgl)
                path=output.with_name(label+'.functions.inc');generated[label]=path
                with path.open('x') as f:f.write('\n\n'.join(b for _,b in pairs)+'\n')
                report[label+'_functions']={n:hashlib.sha256(b.encode()).hexdigest() for n,b in pairs}
            includes=[PROJECT/'tests/receipt_shim',PROJECT/'tests/display_shim',DEST/COMP/'include',DEST/COMP/'src',
                UPSTREAM/COMP/'src',SDK/'components/esp_common/include',UPSTREAM/'build/config',output.parent]
            with tempfile.TemporaryDirectory(prefix='loom-dispatch353-') as temp:
                for label,sanitizer in (('regression','address,undefined'),('dispatch','address,undefined'),('dispatch','thread')):
                    binary=Path(temp)/(label+sanitizer.replace(',','-'))
                    command=['/usr/bin/clang','-std=c11','-Wall','-Wextra','-Werror','-pthread','-fsanitize='+sanitizer,'-g',
                        '-DFUNCTIONS_INCLUDE="'+str(generated[label])+'"',*['-I'+str(p) for p in includes],
                        str(PROJECT/('tests/test_display_receipts.c' if label=='regression' else 'tests/test_display_dispatch.c'))]
                    if label=='regression':command.append(str(UPSTREAM/COMP/'src/display_present_lease.c'))
                    command+=['-o',str(binary)]
                    r=frozen.run(command);report['host_compiles'].append(r);assert r['exit']==0,'first compile failure; no retry'
                    for name in (frozen.SCENARIOS if label=='regression' else SCENARIOS):
                        print(label+'/'+sanitizer+'/'+name,flush=True)
                        r=frozen.run([str(binary),name],timeout=15);report['host_receipts'].append(dict(label=label,sanitizer=sanitizer,scenario=name,**r))
                        assert r['exit']==0 and r['output']=='PASS '+name+'\n',name+' failed; no retry'
                        report['scenarios'].append(label+'/'+sanitizer+'/'+name)
            entries=json.loads(context.DATABASE.read_text())
            for source in report['cross_status']:
                matches=[e for e in entries if e['file']==str(UPSTREAM/COMP/'src'/source)];assert len(matches)==1
                obj=output.with_name(source+'.riscv.o');command=compile_argv(matches[0],source,obj)
                report['cross_status'][source]='started'
                r=frozen.run(command,cwd=UPSTREAM/'build');report['cross_compile'].append(r)
                report['cross_status'][source]='passed' if r['exit']==0 else 'failed';assert r['exit']==0,source+' failed; no retry'
                report['objects'].append(dict(path=str(obj),bytes=obj.stat().st_size,sha256=frozen.sha(obj)))
            assert all(frozen.sha(p)==h for p,h in (context.PINS|sources).items())
            assert all(frozen.sha(UPSTREAM/COMP/n)==h for n,h in frozen.PINS.items())
            assert frozen.sha(UPSTREAM/COMP/RAW)==RAW_SHA
            assert all(frozen.sha(DEST/COMP/n)==h for n,h in report['overlay_sha256'].items())
            report['passed']=len(report['scenarios'])==len(frozen.SCENARIOS)+2*len(SCENARIOS) and len(report['objects'])==3
        except Exception as e:report.update(exception_class=type(e).__name__,detail=str(e))
        finally:
            report['actual_tests']=len(report['scenarios']);report['seconds']=round(time.monotonic()-started,6)
            json.dump(report,stream,ensure_ascii=False,indent=2)
    print('353 PASS='+str(report['passed'])+'; SCENARIOS='+str(report['actual_tests'])+'; OBJECTS='+str(len(report['objects']))+'; EXIT PIN ONLY; NOT WIRED; DEVICE0; RUNTIME_NOT_READY',flush=True)
    return 0 if report['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
