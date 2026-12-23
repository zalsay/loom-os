"""Lossless experiment for high-byte-count LVGL glyph planes, with pinned fonts."""
from pathlib import Path
import re
from hashlib import sha256
from solid_assets import deflate

CAND = Path(__file__).resolve().parent
FONT = "vendor/loom_frozen_components/lvgl__lvgl/src/font/"
PINS = {
    14: ("a050906a9d05b51d4678b8beecf41bdb353d161729c34fe9c930856a3036d353", 8832),
    36: ("2388d7a652aa52a479c6410bd0ebdf31e2e6d0f8be58f61ecf5b41e1981fc159", 52589),
}


def compress(body, point):
    pin, wanted = PINS[point]
    if sha256(body).hexdigest() != pin:
        raise ValueError("LVGL font changed")
    c = body.decode("utf-8")
    pattern = r"(static LV_ATTRIBUTE_LARGE_CONST const uint8_t glyph_bitmap\[\] = \{)(.*?)(\};)"
    found = list(re.finditer(pattern, c, re.S))
    if len(found) != 1:
        raise ValueError("font bitmap anchor changed")
    a = found[0]
    tokens = re.sub(r"/\*.*?\*/", "", a[2], flags=re.S)
    raw = bytes(int(x.strip(), 16) for x in tokens.split(",") if x.strip())
    if len(raw) != wanted:
        raise ValueError("font bitmap length changed")
    packed = deflate(raw)
    import zlib
    assert zlib.decompress(packed, wbits=-15) == raw
    content = "\n".join("    " + ", ".join(f"0x{v:02x}" for v in packed[i:i+16]) + ","
                        for i in range(0,len(packed),16))
    fp = "{ " + ", ".join(f"0x{v:02x}" for v in sha256(raw).digest()) + " }"
    replacement = ('#include "loom_571_inflate.inc"\n'
                   'static const unsigned char loom_571_font_sha[32] = ' + fp + ';\n'
                   f'#define LOOM_571_FONT_RAW_BYTES {len(raw)}U\n'
                   'static LV_ATTRIBUTE_LARGE_CONST const uint8_t loom_571_font_deflate[] = {\n' +
                   content + '\n};')
    c = c[:a.start()] + replacement + c[a.end():]
    assert c.count(".glyph_bitmap = glyph_bitmap,")==1
    c = c.replace(".glyph_bitmap = glyph_bitmap,", ".glyph_bitmap = NULL,", 1)
    marker = "/*Initialize a public general font descriptor*/"
    assert c.count(marker)==1 and c.count(".get_glyph_bitmap = lv_font_get_bitmap_fmt_txt,")==1
    c = c.replace(marker, '#include "loom_571_font_decoder.inc"\n\n' + marker, 1)
    c = c.replace(".get_glyph_bitmap = lv_font_get_bitmap_fmt_txt,",
                  ".get_glyph_bitmap = loom_571_font_get_bitmap,", 1)
    return c.encode("utf-8"), raw, packed


def apply(changes, base):
    for size in (14, 36):
        p = FONT + f"lv_font_montserrat_{size}.c"
        changes[p], _, _ = compress((base / p).read_bytes(), size)
    for f in ("loom_571_inflate.inc", "loom_571_font_decoder.inc"):
        changes[FONT + f] = (CAND / f).read_bytes()
