"""Production C gateway + Lua bridge + packed modules. ESP transport, clock and UI simulated."""
import inspect, json, shutil, tempfile, subprocess, zlib
from pathlib import Path
from resident import HERE,OUT,FORM,voice,extract,route,once
import test_form

def lua_value(x):
    if type(x)==dict: return '{'+','.join(k+'='+lua_value(v) for k,v in x.items())+'}'
    return json.dumps(x)

def harness(c):
    changes=[
        ('int keep_alive_enable;', 'int keep_alive_enable, lru_purge_enable;'),
        ('regs[4];','regs[5];\nstatic bool sandboxed;\nstatic const char *mime;'),
        ('!conf->uri_match_fn && conf->server_port==80','conf->uri_match_fn && conf->server_port==80 && conf->lru_purge_enable && conf->max_uri_handlers==5'),
        ('count<4 && !strcmp(u->uri,"/loom/config")','count<5 && !strcmp(u->uri,count<3?"/loom/config":"/loom/apps/*")'),
        ('assert(!strcmp(s,"text/html; charset=utf-8"));','mime=s;'),
        ('static char reply[150];','static char reply[4097];'),
        ('if(r->method==HTTP_POST && s)', 'if(s && (r->method==HTTP_POST || strcmp(r->uri,"/loom/config")))'),
        ('(void)name; (void)value;', 'if(!strcmp(name,"Content-Security-Policy") && strstr(value,"sandbox;")) sandboxed=true;'),
        ('assert(!strcmp(name,"Content-Type"));','assert(!strcmp(name,"Content-Type") || !strcmp(name,"X-Loom-App"));'),
        ('#include "sta_static.c"','#include "test_bridge.inc"'),
        ('assert(count==3);','assert(count==5);'),
        ('    #define POST(text,code)', '    #define RAW(text,code)'),
        ('    req.has_encoding=1;', '''    char encoded[1400];
    #define POST(text,code) do { snprintf(encoded,sizeof encoded,"c=12345678&%s",text); RAW(encoded,code); } while(0)
    req.has_encoding=1;'''),
        ('    POST(body,200);','''    RAW(body,403);
    for(int i=0;i<4;i++) RAW("c=12345679&p=3",403);
    POST(body,429);
    assert(m575_load(&p)==M575_EMPTY);
    now+=30000001;
    POST(body,200);
    puts("PASS config write code, lockout, recovery and redaction");
    check_apps();'''),
        ('    POST("s=1&u=https://speech.example.org/v1&m=demo', '''    RAW("s=1&u=https://speech.example.org/v1&m=demo&r=1&k=fake&t=&v=",403);
    assert(v641_load(&speech)==M575_EMPTY);
    POST("s=1&u=https://speech.example.org/v1&m=demo''')]
    for a,b in changes: c=once(c,a,b)
    return c

def test(d):
    modules=extract()
    assert zlib.decompress((OUT/'loom_system.bin').read_bytes(),-15)==b''.join(modules.values())
    for k,v in modules.items():
        path=d/k
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(v)
    for f in ('test_bridge.inc','test.lua','example/main.lua'):
        (d/f).parent.mkdir(exist_ok=True)
        shutil.copyfile(HERE/f,d/f)
    (d/'manifest.lua').write_text('return '+lua_value(json.loads((HERE/'example/manifest.json').read_text())))
    src=inspect.getsource(test_form.test).split('    subprocess.run(')[0]
    src=src.replace("list('pumerrk')","list('cpumerrk')").replace("list('sumrrktv')","list('csumrrktv')")
    src=once(src,"(d/'http.c').write_text(c)","(d/'http.c').write_text(harness(c))")
    scope=dict(vars(test_form),route=route,OUT=OUT,harness=harness)
    exec(src,scope)
    scope['test'](d)
    lua=HERE.parents[1]/'.deps/display-build-496-stable-display/vendor/loom_frozen_components/georgik__lua'
    subprocess.run(['clang','-std=gnu11','-g','-I',FORM,'-I',lua/'lua','-I',lua/'include','-DMAKE_LIB',
        '-DCONFIG_LUA_MAXSTACK=1000000','-fsanitize=address,undefined','http.c',lua/'lua/onelua.c','-o','http'],cwd=d,check=True)
    subprocess.run([d/'http'],cwd=d,check=True,timeout=15)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp: test(Path(tmp))
