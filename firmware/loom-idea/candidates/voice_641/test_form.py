"""Compile the 641 GET/HEAD/POST handlers with the existing STA request simulator."""
import subprocess, tempfile, re, gzip
from pathlib import Path
from build_voice import FORM,OUT,storage,route,once

def test(d):
    storage(d)
    route(d)
    raw=(OUT/'config.html').read_bytes()
    assert gzip.compress(raw,mtime=0) in (OUT/'loom_app.bin').read_bytes()
    chat,speech=re.findall(r'<form .*?>(.*?)</form>',raw.decode(),re.S)
    assert re.findall('name="(.)"',chat)==list('pumerrk')
    assert re.findall('name="(.)"',speech)==list('sumrrktv')
    assert '<input type="hidden" name="s" value="1">' in speech
    c=(FORM/'test_sta_static_606.c').read_text()
    c=once(c,'#include "model_store_606.inc"\n#include "model_submit_606.inc"','#include "profiles.inc"')
    c=once(c,'#include "sta_static_606.c"','#include "sta_static.c"')
    (d/'public_config_page_571.h').rename(d/'public_config_page_606.h')
    c=once(c,'    assert(!atomic_flag_test_and_set(&m606_busy));','''    v641_profile speech;
    assert(v641_load(&speech)==M575_EMPTY);
    POST("s=1&u=https://speech.example.org/v1&m=demo&r=1&k=fake%2Bspeech&t=&v=",200);
    assert(v641_load(&speech)==M575_OK && !strcmp(speech.asr.key,"fake+speech"));
    POST("s=1&u=https://speech.example.org/v1&m=edited&r=0&k=&t=tts&v=sample",200);
    POST("s=1&u=https://speech.example.org/v1&m=edited&r=0&k=&t=tts&v=&r=1",422);
    POST("s=1&u=https://other.example.org/v1&m=edited&r=0&k=&t=&v=",409);
    assert(v641_load(&speech)==M575_OK && !strcmp(speech.asr.model,"edited") &&
           !strcmp(speech.asr.key,"fake+speech") && !strcmp(speech.tts,"tts") && !strcmp(speech.voice,"sample"));
    assert(!atomic_flag_test_and_set(&m606_busy));
    POST("s=1&u=https://speech.example.org/v1&m=other&r=0&k=&t=&v=",503);
    puts("PASS linked speech form and fragmented POST, saved ASR + TTS, bad form, conflict, busy");''')
    (d/'http.c').write_text(c)
    subprocess.run(['cc','-I',FORM,'-fsanitize=address,undefined','http.c','-o','http'],cwd=d,check=True)
    subprocess.run([d/'http'],cwd=d,check=True)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp: test(Path(tmp))
