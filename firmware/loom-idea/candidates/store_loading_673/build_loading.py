"""673: animate the pending store request using the existing launcher tick."""
from pathlib import Path
import inspect, json, sys, types, zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.with_name('public_store_671')))
import build_public as public
from build_public import old, once

OUT = public.OUT.with_name('loom673')
BASE = old.BASE.with_name('2026-12-22-ep04-idea-671-public-store')


def extract():
    modules = public.extract()
    assert zlib.decompress((BASE/'loom_system.bin').read_bytes(), -15) == b''.join(modules.values())
    src = modules['ui/launcher.lua'].decode()
    start = src.index('        local previous=-1', src.index('    local function fetch(item,verb)'))
    end = src.index('            pending=nil', start)
    src = src[:start] + (HERE/'loading.lua').read_text() + src[end:]
    src = once(src, 'local pending,elapsed,items,base,page', 'local pending,items,base,page')
    src = once(src, '        pending()\n    end\n    inspect=', '    end\n    inspect=')
    src = once(src, '''        if pending then
            elapsed=elapsed+ms
            if elapsed>=250 then elapsed=0; pending() end
        end''', '        if pending then pending(ms) end')
    modules['ui/launcher.lua'] = src.encode()

    # Retain the same page and Back button throughout a request. The only
    # moving object is a segment inside the track; it does not imply a total.
    ui = modules['api/ui.lua'].decode()
    ui = once(ui, '''        label(p, spec.detail, pad, pad + 52, t.body, t.muted)
        if spec.action then''', '''        local detail=label(p, spec.detail, pad, pad + 52, t.body, t.muted)
        if launcher and spec.loading then
            local width=g.width-2*pad
            local track=box(p,pad,g.height-pad-12,width,12,t.line,6)
            local span=math.floor(width/4)
            local bar=box(track,0,0,span,12,t.accent,6)
            local phase=0
            spec.loading.detail=detail
            function spec.loading.advance(ms)
                phase=(phase+ms)%1600
                local x=(width-span)*(800-math.abs(800-phase))/800
                bar:set_pos(math.floor(x+0.5),0)
            end
        elseif spec.action then''')
    modules['api/ui.lua'] = ui.encode()
    return modules


def build():
    scope = dict(vars(old), OUT=OUT, extract=extract, extend=public.extend)
    scope['prepare'] = types.FunctionType(old.prepare.__code__, scope)
    exec(inspect.getsource(old.build).replace('669', '673'), scope)
    scope['build']()
    meta = OUT/'BUILD.json'
    doc = json.loads(meta.read_bytes())
    prior = json.loads((BASE/'BUILD.json').read_bytes())
    assert (OUT/'config.html').read_bytes() == (BASE/'config.html').read_bytes()
    assert len((OUT/'loom_system.bin').read_bytes()) <= 0x12000
    assert len((OUT/'loom_app.bin').read_bytes()) <= 0x2e9000
    doc['resident_http'] = prior['resident_http']
    doc['store_loading'] = dict(base=671, changed=['ui/launcher.lua','api/ui.lua'], poll_ms=250, cycle_ms=1600)
    meta.write_text(json.dumps(doc, indent=2)+'\n')


if __name__ == '__main__':
    if not __debug__: raise RuntimeError('checks required')
    build()
