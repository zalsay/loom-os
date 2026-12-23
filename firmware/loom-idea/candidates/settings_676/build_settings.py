"""676: launcher display and audio controls on the MiMo 675 image."""
import inspect, json, re, shutil, sys, types, zlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.with_name('mimo_voice_675')))
import build_mimo as prior
from build_mimo import old, once, change
OUT=prior.OUT.with_name('loom676')
BASE=prior.BASE.with_name('2026-12-22-ep04-idea-675-mimo-voice')
# Preserve line numbers while making room in the existing 18 SYSTEM sectors.
TRIM=['ui/settings.lua']

def extract():
    modules=prior.base.extract()
    assert zlib.decompress((BASE/'loom_system.bin').read_bytes(),-15)==b''.join(modules.values())
    for key in TRIM:
        assert not re.search(rb'\[=*\[|\\\r?\n|\\z',modules[key])
        modules[key]=re.sub(rb'(?m)^[ \t]*--[^\n]*',b'',modules[key])
    s=modules['ui/launcher.lua'].decode()
    s=once(s,'    local function idea_settings()', '''    local more
    local function idea_settings()
        if owner.disarm_install then owner.disarm_install() end
        local function level(label, id, min)
            return {label=label, level=owner.level(id), min=min,
                adjust=function(n) return owner.level(id,n) end}
        end
        view.show {title="Settings", rows={level("Brightness",0,5),level("Volume",1,0)},
            actions={action("Back",home),action("More",more)}}
    end
    more = function()''')
    s=once(s,'view.show {title="Settings", rows=rows, actions={action("Back", home)}}',
             'view.show {title="More", rows=rows, actions={action("Back", idea_settings)}}')
    modules['ui/launcher.lua']=s.replace('action("Cancel", idea_settings)','action("Cancel", more)').replace('pair_install_revoke() then idea_settings()', 'pair_install_revoke() then more()').encode()
    modules['api/ui.lua']=once(modules['api/ui.lua'],b'            if row.onChange then\n',(HERE/'controls.lua').read_bytes())
    return modules

def levels(main):
    # Reuse NAND's existing atomic profile write, readback and CRC implementation.
    src=(main/'speech_io.inc').read_text()
    for a,b in [('V641_FILE','LEVEL_FILE'),('speech-profile-dev-641','device-levels'),('0x56363431u','0x4c564c31u'),
                ('v641_profile','levels676'),('v641_valid','valid676'),('v641_load','load676'),('v641_write','write676')]:
        assert a in src,a
        src=src.replace(a,b)
    (main/'levels_io.inc').write_text(src)
    shutil.copyfile(HERE/'levels.inc',main/'levels.inc')
    with (main/'profiles.inc').open('a') as f: f.write('#include "levels.inc"\n')
    change(main/'playback.inc',[
        ('    atomic_store(&j->phase,V641_TTS);','''    unsigned volume=atomic_load(&volume676);
    if(!volume) return true;
    atomic_store(&j->phase,V641_TTS);'''),
        ('esp_codec_dev_set_out_vol(speaker,40)','esp_codec_dev_set_out_vol(speaker,volume)')])

def prepare(main):
    types.FunctionType(old.prepare.__code__,dict(vars(old),OUT=OUT,extract=extract,extend=prior.extend))(main)
    prior.storage(main)
    prior.audio(main)
    change(main/'ui_575.inc',[('OpenAI-compatible speech API','Speech API / MiMo 2.5')])
    levels(main)
    change(main/'loom_platform_display.c',[
        ('    if (touch == NULL) {','''    restore676();
    if (touch == NULL) {'''),
        ('#include "display_service.h"','#include "display_service.h"\nstatic void restore676(void);')])
    change(main/'loom_launcher_control_lua.inc',[
        ('#include "owner.inc"','''#include "owner.inc"
static int level_lua(lua_State *L) {
    if (!l565_owner(L)) return 0;
    lua_Integer which=luaL_checkinteger(L,1);
    if (which!=0 && which!=1) return 0;
    bool update=lua_gettop(L)>1;
    if (update) lua_pushboolean(L,change676(which,luaL_checkinteger(L,2)));
    lua_pushinteger(L,which ? atomic_load(&volume676) : brightness676);
    return update ? 2 : 1;
}'''), ('{"store",store_lua}', '{"level",level_lua},{"store",store_lua}')])

def build():
    scope=dict(vars(old),OUT=OUT,extract=extract,prepare=prepare,CHANGED=old.CHANGED+TRIM)
    exec(inspect.getsource(old.build).replace('669','676'),scope)
    scope['build']()
    meta=OUT/'BUILD.json'
    doc=json.loads(meta.read_bytes()); prev=json.loads((BASE/'BUILD.json').read_bytes())
    assert (OUT/'config.html').read_bytes()==(BASE/'config.html').read_bytes()
    app=(OUT/'loom_app.bin').read_bytes()
    assert len(app)<=0x2f0000 and all(x in app for x in [b'mimo-v2.5-asr',b'mimo-v2.5-tts',b'/nand/loom-os/device-levels'])
    for k in ('resident_http','store_loading','voice'): doc[k]=prev[k]
    doc.update(base=675,requires_system_write=True,settings=dict(brightness=[5,100],volume=[0,100],step=5,storage='NAND'))
    doc['system'].update(base=675,changed=['api/ui.lua','ui/launcher.lua']+TRIM)
    meta.write_text(json.dumps(doc,indent=2)+'\n')
    print('PASS 676 settings, MiMo, App Store; space remaining:',0x2f0000-len(app),0x12000-doc['system']['size'])

if __name__=='__main__':
    if not __debug__: raise RuntimeError('checks required')
    build()
