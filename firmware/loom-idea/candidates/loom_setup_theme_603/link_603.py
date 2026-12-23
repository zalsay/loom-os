"""Apply the sealed 594 LoomUI theme to its native setup pages, without changing assets."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import sys

AT = Path(__file__).resolve().parent
PREV = AT.with_name("local_setup_display_lock_594")
sys.path.insert(0, str(AT.with_name("idle_cleanup_588")))
from link_588 import elf_resources, exact
from runtime_588 import once

SEALED_ELF = "a60325f7df1df1d81900a30aab236f3641e43ad8f2b4deeb377ea88d7d5794de"
SEALED_LINK = "c7d4a8dfd1bbddbf800ab3c450e7ea39aae1867fed0010444df4221698b0c6db"
SEALED_UI = "cfc491f334eda6f459b697ef18182e294d7d524c0149dae0deb27ef5c8a4c8ed"
COLOR = ("bg", "panel", "raised", "line", "ink", "muted", "accent", "primary")
METRICS = ("radius", "buttonRadius", "target", "footer", "body", "title")

def native_source(sealed_elf):
    exact(sealed_elf, SEALED_ELF)
    resources = elf_resources(sealed_elf)
    text = resources[0]["api/ui.lua"].decode()
    marker = re.search(r"local theme\s*=\s*\{([^}]+)\}", text, re.S)
    if not marker:
        raise ValueError("missing LoomUI theme in the sealed system asset")
    values = {}
    for key in COLOR + METRICS:
        pattern = r"\b" + key + r'\s*=\s*'
        pattern += r'"#([0-9a-fA-F]{6})"' if key in COLOR else r'([0-9]+)\b'
        raw, = re.findall(pattern, marker.group(1))
        values[key] = ("0x" if key in COLOR else "") + raw
    if (values["body"], values["title"]) != ("24", "36"):
        raise ValueError("the native overlay requires the retained LoomUI 24/36px fonts")
    values["button_radius"] = values.pop("buttonRadius")
    tokens = "enum { " + ", ".join("L603_" + key.upper() + "=" + val for key, val in values.items()) + " };"
    source = once((AT/"ui_603.inc").read_text(), "/* LOOM_603_SHARED_TOKENS */", tokens)
    return source, resources, values

def build(sta_map, elf575, elf587, elf588, elf594, output):
    if output.exists():
        raise ValueError("fresh output required")
    exact(PREV/"ui_594.inc", SEALED_UI)
    source, resources, values = native_source(elf594)
    generated = output.with_name(output.name + "-ui_603.inc")
    with generated.open("x") as f:
        f.write(source)
    path = PREV/"link_594.py"
    linker = once(exact(path, SEALED_LINK).decode(), 'repr(str(AT/"ui_594.inc"))', repr(repr(str(generated))))
    program = {"__file__": str(path), "__name__": "sealed_594_native_ui_overlay"}
    exec(compile(linker, path, "exec"), program)
    program["build"](sta_map, elf575, elf587, elf588, output)
    if elf_resources(output/"sta.elf") != resources:
        raise ValueError("603 must preserve all 74 Lua entries, fonts and the exact static config page")
    print("native_theme_from_sealed_594", values, "source", sha256(source.encode()).hexdigest())

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("sta_map", "elf575", "elf587", "elf588", "elf594", "fresh_build"):
        cli.add_argument(name,type=Path)
    a=cli.parse_args()
    build(*(x.absolute() for x in vars(a).values()))
