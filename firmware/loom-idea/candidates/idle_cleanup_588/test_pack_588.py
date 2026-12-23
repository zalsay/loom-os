"""Host filesystem-only packaging regression and enumeration counts."""
import argparse
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

AT=Path(__file__).resolve().parent
PACK=AT.parents[1]/"tools/pack_runtime_candidate.py"

def run(report):
    spec=spec_from_file_location("host_588_pack", PACK)
    p=module_from_spec(spec)
    spec.loader.exec_module(p)
    with TemporaryDirectory(prefix="loom588-host-pack-") as t:
        tmp=Path(t)
        originals=tmp/"fixture"
        fixture={"bootstrap.lua": b"return 1\n", "main.lua": b"return 2\n",
                 "ui/launcher.lua": b"return 3\n"}
        for name, body in fixture.items():
            dest=originals/name
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(body)
        listing=originals/"provision/runtime_files.lua"
        listing.parent.mkdir()
        listing.write_text('return {\n    "main.lua",\n    "ui/launcher.lua",\n}\n')
        p.ROOT=originals
        binding=p.collect()
        def enumeration(dest, legacy):
            with patch.object(p,"_runtime_names",wraps=p._runtime_names) as names:
                if legacy:
                    assert(binding==p.collect())
                    result=p.stage(dest)
                else:
                    result=p.copy_to(dest,originals,binding)
                calls=names.call_count
            assert(result==binding)
            assert(json.loads((dest/p.MANIFEST).read_text()) == binding)
            for n,raw in fixture.items():
                assert((dest/n).read_bytes()==raw and
                       binding["files"][n]["sha256"]==sha256(raw).hexdigest())
            return calls
        old=enumeration(tmp/"legacy",True)
        new=enumeration(tmp/"new",False)
        assert(old,new)==(2,1)
        try:
            p.copy_to(tmp/"wrong",originals,{})
        except ValueError as e:
            assert "binding changed" in str(e) and not (tmp/"wrong").exists()
        else:
            raise AssertionError("mismatched expected snapshot accepted")
        try:
            p.copy_to(tmp/"new",originals,binding)
        except FileExistsError:
            pass
        else:
            raise AssertionError("existing destination accepted")
        genuine=p.shutil.copyfile
        def changed_copy(source,target):
            genuine(source,target)
            if Path(source).name=="main.lua":
                Path(target).write_bytes(b"return 99\n")
        with patch.object(p.shutil,"copyfile",changed_copy):
            try:
                p.copy_to(tmp/"bad-copy",originals,binding)
            except ValueError as e:
                assert "readback changed: main.lua" in str(e)
                assert not (tmp/"bad-copy"/p.MANIFEST).exists()
            else:
                raise AssertionError("wrong copied bytes accepted")

    result={"manifest_enumerations_before":old,"manifest_enumerations_after":new,
            "independent_readback_rejects_mismatch":True,"existing_destination_rejected":True,
            "expected_manifest_binding_checked":True,"network_or_device_io":0}
    with report.open("x") as out:
        json.dump(result,out,indent=2); out.write("\n")
    print(json.dumps(result,indent=2))

if __name__ == "__main__":
    p=argparse.ArgumentParser(); p.add_argument("report",type=Path)
    run(p.parse_args().report)
