"""Exercise the packed SYSTEM using the existing LVGL touch fixture and store mocks."""
from pathlib import Path
import sys, tempfile, zlib, subprocess
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_loading import OUT, HERE, extract, old, once, public
import test_route as host


def preview():
    modules = extract()
    assert zlib.decompress((OUT/'loom_system.bin').read_bytes(), -15) == b''.join(modules.values())
    assert {k for k, v in public.extract().items() if modules[k] != v} == {'api/ui.lua', 'ui/launcher.lua'}
    fixture = old.base.OUT/'preview'
    setup = (fixture/'test.lua').read_text().split('\nlaunch(9)')[0]
    setup = once(setup, 'lv.label(screen,{text="Loom OS",x=28,y=7,text_color="#FFFFFF"})', '')
    prior = (old.HERE/'preview.py').read_text().split('src+"""')[1].split('"""')[0]
    mocks, rest = prior.split('tap(190,165);capture("setup")')
    mocks = once(mocks, 'assert(source==base)', 'assert(source==(base~="" and base or "'+public.URL+'"))')
    mocks = once(mocks, 'function owner.store(source,digest)', 'local starts,offline=0,false\nfunction owner.store(source,digest)')
    mocks = once(mocks, 'return p,"10.0.0.129"', 'return p,offline and "" or "10.0.0.129"')
    mocks = once(mocks, 'if source then assert', 'if source then starts=starts+1;assert')
    tests = (HERE/'touch.lua').read_text()
    rest = 'code=200;capture("catalog")'+rest.split('code=200;capture("catalog")')[1]
    rest = once(rest, 'kb=12;capture("progress")', '''local transfer=current
kb=12;capture("progress");assert(current==transfer and current.card.loading)''')
    rest = once(rest, 'print("PASS LVGL App Store: local, setup, approve, pages, update, failure, retry, cancel, install and open")', '''print("PASS LVGL: local, approve, pages, update, failure, retry, cancel, install and open")''')
    with tempfile.TemporaryDirectory() as work:
        d = Path(work)
        for key, data in modules.items():
            f = d/key
            f.parent.mkdir(exist_ok=True, parents=True)
            f.write_bytes(data)
        (d/'test.lua').write_text(setup+mocks+tests+rest)
        subprocess.run([fixture/'fixture', d/'test.lua', d], cwd=d, timeout=20, check=True)
        for name in ['loading', 'moving', 'waiting']:
            assert (d/(name+'.ppm')).is_file()
        assert (d/'loading.ppm').read_bytes() != (d/'moving.ppm').read_bytes()
        # One real 1.6 s cycle at 25 fps, captured by the LVGL fixture.
        import os
        subprocess.run([os.environ.get('FFMPEG', 'ffmpeg'), '-loglevel', 'error',
                        '-framerate', '25', '-i', d/'frame%02d.ppm', '-filter_complex',
                        'split[a][b];[a]palettegen[p];[b][p]paletteuse',
                        '-loop', '0', '-y', OUT/'loading.gif'], check=True, timeout=20)
        for img in d.glob('*.ppm'):
            if img.stem.startswith('frame'):
                continue
            (OUT/(img.stem+'.png')).write_bytes(host.old.reef.fixture.preview.png(img))

if __name__=='__main__':
    preview()
