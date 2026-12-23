"""Read back the actual cross-linked candidate and its exact resource delta."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from link_588 import BASE_ELF_SHA, PREVIOUS, elf_resources, exact, packed_assets
from runtime_588 import CHANGED, once

VERIFY_PIN = "0567149e8253dab92aef8f8169731e330203b4495bb4d9c868ae5dcfca3a9cae"

def verify(build, sealed, report, payload):
    exact(sealed, BASE_ELF_SHA)
    old, old_compressed, old_fonts, old_page = elf_resources(sealed)
    new, new_compressed, new_fonts, new_page = elf_resources(build/"sta.elf")
    assert list(old) == list(new)
    assert {n for n in new if old[n] != new[n]} == set(CHANGED)
    assert new == packed_assets(old)
    assert old_fonts == new_fonts and old_page == new_page
    verify_path = PREVIOUS/"verify_587.py"
    code = exact(verify_path, VERIFY_PIN).decode()
    marker = '    fix(\'    assert "Protected storage ready." in facts.decode("latin-1")\','
    code = once(code, marker, '''    fix('        assert zlib.decompress(stored,-15)==b"".join(assets.values()) and len(assets)==74',
        '        assert zlib.decompress(stored,-15)==SYSTEM_588 and len(assets)==74')
'''+marker)
    marker = 'glob={"__file__":str(BASE),"__name__":"candidate_584_verify", "PAYLOAD":payload}'
    code = once(code, marker, marker[:-1]+', "SYSTEM_588":SYSTEM_588}')
    scope = dict(__file__=str(verify_path), __name__="verify_588_in_587",
                 SYSTEM_588=b"".join(new.values()))
    exec(compile(code, verify_path, "exec"), scope)
    scope["verify"](build, report, payload)
    sealed_payload = payload.read_bytes()
    facts = json.loads(report.read_text())
    assert facts["image_sha256"] == sha256(sealed_payload).hexdigest()
    assert facts["actual_image_bytes"] == len(sealed_payload) <= facts["main_app_capacity_bytes"]
    facts.update(
        baseline_elf_sha256=BASE_ELF_SHA,
        declared_changed_modules=[dict(path=n, before_sha256=sha256(old[n]).hexdigest(),
                                       after_sha256=sha256(new[n]).hexdigest()) for n in CHANGED],
        unchanged_modules=len(new)-len(CHANGED), retained_both_fonts_and_static_page=True,
        compressed_system_bytes_before=len(old_compressed), compressed_system_bytes_after=len(new_compressed))
    report.write_text(json.dumps(facts,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(facts,ensure_ascii=False,indent=2))

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("build", "sealed_587_elf", "new_report", "new_payload"):
        cli.add_argument(name, type=Path)
    a = cli.parse_args()
    if a.new_report.exists() or a.new_payload.exists():
        cli.error("fresh outputs required")
    verify(*(p.absolute() for p in vars(a).values()))
