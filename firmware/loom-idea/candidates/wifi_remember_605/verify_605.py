"""Prove 605 actual target image, unchanged settings assets and original display lock."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

from link_605_compact import content
from render_source_605 import AT, exact, once

OLD=AT.with_name("local_setup_display_lock_594")
VERIFY="db925cc24f41a7788fe4f1ae1d184200530f0c88455594a9c6b27b7d4d3fc189"
sys.path.insert(0,str(OLD))

def verify(build, elf587, elf588, elf603, report, payload):
    from link_603 import elf_resources
    old=elf_resources(elf603)
    new=elf_resources(build/"sta.elf")
    assert content(old)==content(new) and len(new[1])<len(old[1])
    script=OLD/"verify_594.py"
    raw=once(exact(script,VERIFY).decode(),
             'assert elf_resources(elf) == elf_resources(elf588)',
             'assert content(elf_resources(elf)) == content(elf_resources(elf588))')
    def adapt_model(text):
        old='assert re.search(r"m584_queue_storage|<xTaskCreate",body)'
        new='assert "<m584_queue>" in body and "<m584_storage_worker>" in asm("m584_queue")'
        text=once(text,old,new)
        # Extend the inherited body patch, rather than changing the verified
        # ancestor file or sidestepping its original storage/boot/asset checks.
        text=once(text,"    fix('        assert page in raw_bytes and stored in raw_bytes',",
'''    fix('    with TemporaryDirectory(prefix="loom575-exact-image-readback-") as tmp:',
        """    watch=asm("l605_observe_connect")
    assert "<l605_crypt>" in work and "<rename>" in work
    assert "<m584_queue>" in watch and "<esp_wifi_sta_get_ap_info>" in watch
    assert not re.search(r"l605_|m584_storage_worker|nvs_commit|<rename>",boot)
    assert not re.search(r"<l605_crypt>|<rename>|<esp_hmac_calculate>|<nvs_commit>",ui_body+watch)
    with TemporaryDirectory(prefix="loom575-exact-image-readback-") as tmp:""")
    fix('        assert page in raw_bytes and stored in raw_bytes',''')
        return text
    def adapt_588(text):
        return once(text,'    code = exact(verify_path, VERIFY_PIN).decode()',
                    '    code = adapt_model(exact(verify_path, VERIFY_PIN).decode())')
    raw=once(raw,'checked=dict(__name__="verify_588_for_594",__file__=str(recipe))',
             'checked=dict(__name__="verify_588_for_594",__file__=str(recipe),adapt_model=adapt_model)')
    raw=once(raw,'exec(compile(exact(recipe,RECIPE_PIN),recipe,"exec"),checked)',
             'exec(compile(adapt_588(exact(recipe,RECIPE_PIN).decode()),recipe,"exec"),checked)')
    scope=dict(__name__="verify_605_actual_target",__file__=str(script),content=content,
               adapt_588=adapt_588, adapt_model=adapt_model)
    exec(compile(raw,script,"exec"),scope)
    scope["verify"](build,elf587,elf588,report,payload)
    r=json.loads(report.read_text())
    raw=payload.read_bytes()
    assert b"/nand/loom-os/wifi-sta-v1\0" in raw
    assert b"loom/settings/wifi-sta/v1/key\0" in raw
    assert b"loom/settings/wifi-sta/v1/record\0" in raw
    assert b"/nand/loom-os/model-profile-v1\0" in raw
    assert b"loom/settings/model/v1/key\0" in raw
    r.update(candidate_number=605, baseline_603_elf_sha256=sha256(elf603.read_bytes()).hexdigest(),
             unchanged_603_decoded_assets=74, only_fixed_asset_encoding_changed=True,
             fixed_deflate_before=len(old[1]), fixed_deflate_after=len(new[1]),
             wifi_record_aead_backed=True, wifi_credential_storage_path_in_image=True,
             wifi_boot_auto_join=False, same_model_record_format=True,
             wifi_persistence_real_device_tested=False, production_ready=False)
    report.write_text(json.dumps(r,ensure_ascii=False,indent=2)+"\n")

if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    for name in ("build","elf587","elf588","elf603","report","payload"):
        a.add_argument(name,type=Path)
    run=a.parse_args()
    verify(*(p.absolute() for p in vars(run).values()))
