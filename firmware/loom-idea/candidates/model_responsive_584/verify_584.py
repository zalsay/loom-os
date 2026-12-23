"""Reinspect candidate-only RISC-V ELF and produce a sealed offline image."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import sys

CAND=Path(__file__).resolve().parent
BASE=CAND.with_name("local_onboarding_575")/"verify_575.py"
PIN="238d6a50fb5ce8be6cb5f67bb0636c5476791f78c8b00fbce1627cabfbf3131a"

def verify(directory, report, payload):
    source=BASE.read_bytes()
    if sha256(source).hexdigest()!=PIN:
        raise ValueError("unrecognized exact image verification helper")
    source=source.decode()
    def fix(a,b):
        nonlocal source
        if source.count(a)!=1: raise ValueError("verification anchor changed")
        source=source.replace(a,b,1)
    fix('        assert "loom_system_prepare" not in names',
        '''        assert "loom_system_prepare" not in names
        assert {"m584_storage_worker","m584_poll_storage"} <= names''')
    fix('    assert "m575_load" in settings or "m575_probe_crypto" in settings',
        '''    ui_body=settings+asm("m575_do")+asm("m584_poll_storage")
    work=asm("m584_storage_worker")
    assert not re.search(r"m575_(load|probe_crypto|save)|<esp_hmac_calculate>|<rename>|<nvs_commit>",ui_body)
    assert re.search(r"m575_save|<rename>",work)
    assert re.search(r"m575_probe_crypto|m575_load|m575_crypto|<esp_hmac_calculate>",work)''')
    fix('    assert re.search(r"m575_save|<rename>",body)',
        '    assert re.search(r"m584_queue_storage|<xTaskCreate",body)')
    fix('        assert page in raw_bytes and stored in raw_bytes',
        '''        assert page in raw_bytes and stored in raw_bytes
        assert len(raw_bytes) <= recipe.LIMIT, "candidate does not fit the existing main_app"
        with PAYLOAD.open("xb") as out: out.write(raw_bytes)
        PAYLOAD.chmod(0o400)''')
    fix('            static_page_exact=True,boot_starts_wifi_http=False,compiled_explicit_device_wifi=True,',
        '''            model_storage_runs_off_display_thread=True, certified_on_device=False,
            static_page_exact=True,boot_starts_wifi_http=False,compiled_explicit_device_wifi=True,''')
    sys.path.insert(0,str(BASE.parent))
    try:
        glob={"__file__":str(BASE),"__name__":"candidate_584_verify", "PAYLOAD":payload}
        exec(compile(source,str(BASE),"exec"),glob)
        glob["verify"](directory,report)
    finally:
        sys.path.pop(0)

if __name__=="__main__":
    a=ArgumentParser()
    a.add_argument("directory",type=Path); a.add_argument("new_report",type=Path); a.add_argument("new_payload",type=Path)
    f=a.parse_args()
    if f.new_report.exists() or f.new_payload.exists(): a.error("fresh outputs required")
    verify(*map(Path.absolute,(f.directory,f.new_report,f.new_payload)))
