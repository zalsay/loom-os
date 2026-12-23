"""Build the 630 Agent using the frozen 629 board/link pipeline. No device I/O."""
import importlib.util
import json
import re
import shutil
import tempfile
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SKILL = ROOT / 'system/agent/skills/loom_app_development/SKILL.md'


def pipeline():
    spec = importlib.util.spec_from_file_location('wifi629', HERE.with_name('wifi_autojoin_629')/'build.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


parent = pipeline()
agent = parent.agent
BASE = parent.BASE
CACHE = parent.CACHE
edit = parent.edit


def document():
    raw = SKILL.read_bytes()
    match = re.fullmatch(r'---\n(.+?)\n---\n(.+)', raw.decode('utf-8'), re.S)
    if not match or len(raw) > 6144 or b'\0' in raw:
        raise ValueError('invalid or oversized ESP-Claw skill')
    meta = json.loads(match[1])
    if (set(meta) != {'name', 'description'} or meta['name'] != SKILL.parent.name
            or not isinstance(meta['description'], str) or not meta['description'].strip()
            or not match[2].startswith('# Loom App ')):
        raise ValueError('invalid skill metadata or body')
    return meta, match[2]


def integrate(main):
    parent.integrate(main)
    meta, body = document()
    name = meta['name']
    tool = dict(type='function', function=dict(
        name='load_skill', description=f"Read {name}: {meta['description']}",
        parameters=dict(type='object', properties=dict(name=dict(type='string', enum=[name])),
                        required=['name'], additionalProperties=False)))
    schema = json.dumps(tool, ensure_ascii=False, separators=(',', ':'))
    def literal(text):
        return json.dumps(text, ensure_ascii=False)
    (main/'skill_data.h').write_text(
        f'#define S630_ID {literal(name)}\n#define S630_TOOL {literal(schema)}\n'
        f'static const char s630_body[] = {literal(body)};\n', encoding='utf-8')
    shutil.copyfile(HERE/'skill.inc', main/'skill.inc')
    path = main/'agent.inc'
    edit(path, 'bool local, clear;', 'bool local, clear, skill_loaded;')
    edit(path, 'static const char a627_tools[]', '#include "skill.inc"\nstatic const char a627_tools[]')
    edit(path, 'false}}}]";', 'false}}}," S630_TOOL "]";')
    edit(path, 'if(!name || !args || strlen(args)>32)', '''if(name && args && !strcmp(name,"load_skill")) return s630_load(j,args,out);
    if(!name || !args || strlen(args)>32)''')
    edit(path, '"Use short plain text.', '''"Before answering Loom App development, review, debugging, packaging or standards "
            "questions in any language, call load_skill once with name " S630_ID " and follow it. "
            "For other requests skip this skill. Give compact complete files when asked for code. "
            "Otherwise use short plain text.''')


def build():
    if not __debug__:
        raise RuntimeError('checks required')
    dest = CACHE/'loom630'
    # Run a private copy of the builder with its fixed 629 filenames confined
    # to staging. Neither the frozen sources nor the 629 outputs are changed.
    with tempfile.TemporaryDirectory(dir=CACHE, prefix='skill630-') as tmp:
        builder = pipeline()
        builder.CACHE = Path(tmp)
        builder.integrate = integrate
        builder.build()
        staged = builder.CACHE/'loom629'
        info = json.loads((staged/'BUILD.json').read_bytes())
        data = (staged/'loom_app.bin').read_bytes()
        meta, body = document()
        assert data.count(body.encode() + b'\0') == 1
        assert b'"name":"load_skill"' in data and meta['description'].encode() in data
        assert sha256(data[:-32]).digest() == data[-32:]
        info.update(skill=meta['name'], body_bytes=len(body.encode()),
                    document_sha256=sha256(SKILL.read_bytes()).hexdigest(),
                    delta_vs_629=len(data)-2138144)
        dest.mkdir(exist_ok=True)
        for ext in ('map', 'elf'):
            (staged/f'629.{ext}').replace(dest/f'630.{ext}')
        (staged/'loom_app.bin').replace(dest/'loom_app.bin')
        (dest/'BUILD.json').write_text(json.dumps(info, indent=2)+'\n')
        print(json.dumps(info))


if __name__ == '__main__':
    build()
