"""Build a compact 22 px fallback from the board's bundled Source Han Sans."""
import json,subprocess
from hashlib import sha256
from pathlib import Path

def generate(out):
    tool=out/'font-tools/node_modules/lv_font_conv'
    src=Path(__file__).resolve().parents[2]/'.deps/display-build-496-stable-display/vendor/loom_frozen_components/lvgl__lvgl/scripts/built_in_font/SourceHanSansSC-Normal.otf'
    assert sha256(src.read_bytes()).hexdigest()=='1ee89e1669362dee13851129c0a8a791a87521eb4148e5efbf5d26596738e25b'
    assert json.loads((tool/'package.json').read_text())['version']=='1.5.3'
    han=sorted({bytes([hi,lo]).decode("gb2312","ignore") for hi in range(0xb0,0xf8) for lo in range(0xa1,0xff)}-{""})
    assert len(han)==6763
    symbols="，。？！：；、（）【】《》“”‘’—…％＋－×÷＝￥°℃·"+"".join(han)
    dest=out/'voice_han.c'
    subprocess.run([tool.parent/'.bin/lv_font_conv','--size','22','--bpp','2','--no-compress','--no-kerning',
        '--format','lvgl','--font',src,'--symbols',symbols,'--lv-include','lvgl.h','--lv-font-name','voice_han','-o',dest],
        check=True,timeout=45)
    text=dest.read_text()
    assert all('U+%04X'%ord(c) in text for c in "语音识别你好今天") and text.count('/* U+')>=6763
    return dest

if __name__=='__main__':
    from build_voice import OUT
    print(generate(OUT))
