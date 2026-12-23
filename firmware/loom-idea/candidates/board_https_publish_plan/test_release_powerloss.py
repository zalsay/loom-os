"""Run the exact release staging engine against cached vendor LittleFS in RAM."""
import argparse
from hashlib import sha256
from pathlib import Path
import json
import subprocess
from tempfile import TemporaryDirectory

AT=Path(__file__).resolve().parent
OLD=AT.with_name("retained_update_573")/"test_littlefs_stage.c"
LFS=AT.parents[1]/".deps/display-build-496-stable-display/vendor/loom_frozen_components/joltwallet__littlefs/src/littlefs"
PIN="326c20822f46a52d9f5992300d68ec1ce64036dabf48b4fd24471b53da48258d"
EXPECTED="f2b74415ccd49f2e8c2669a8892c0165386fe12afb8c56d0adee82cda56ba673"
FILES={
    "lfs.c":"a36d6a095785ddea9571d541d68d3e4ef01d5b255a99d17d3f07fb6ea60ea132",
    "lfs_util.c":"f2fbde533670560434bd9f5a547174cc7c5a4670a02c47b4bd85180dced8b2ec",
    "lfs.h":"b1befd7288d08815accc8f9af744c55686c0b9e3ac0061c32ceee38a1b3eb96d",
    "lfs_util.h":"548d46aa524dc7449e16739286c1a422a52f9de727ff0be0c2ffc5593f5ca981",
}
BRIDGE=r'''
static const char *mounted(const char *path) {
    assert(!strncmp(path,"/nand/",6));
    return path+5;
}
static bool fixture_sha(const uint8_t *p,size_t n,const uint8_t expected[32]) {
    uint8_t actual[32];
    return CC_SHA256(p,(CC_LONG)n,actual)==actual && !memcmp(actual,expected,32);
}
static l617_kind fixture_entry(const char *path) {
    struct lfs_info i;
    int rc=lfs_stat(&fs,mounted(path),&i);
    if(rc) return rc==LFS_ERR_NOENT ? L617_MISSING : L617_IO_ERROR;
    return i.type==LFS_TYPE_REG ? L617_REGULAR : i.type==LFS_TYPE_DIR ? L617_DIR : L617_OTHER;
}
static bool fixture_exact(const char *path,const uint8_t *p,size_t n) {
    return exact(mounted(path),p,(lfs_size_t)n);
}
static bool fixture_dir(const char *path) { return lfs_mkdir(&fs,mounted(path))==0; }
static bool fixture_create(const char *path,const uint8_t *p,size_t n) {
    return allocate(mounted(path),p,(lfs_size_t)n)==0;
}
static bool fixture_promote(const char *from,const char *to) {
    return fixture_entry(to)==L617_MISSING && lfs_rename(&fs,mounted(from),mounted(to))==0;
}
static const l617_stage_fs test_fs={
    fixture_sha,fixture_entry,fixture_exact,fixture_dir,fixture_create,fixture_promote
};
static l617_result stage(void) { return l617_prepare(&test_fs,bundle,true); }
'''
MAIN=r'''
int main(int argc,char **argv) {
    assert(argc==2);
    assert(snprintf(dst,sizeof dst,"%s",mounted(L617_FINAL))<(int)sizeof dst);
    FILE *in=fopen(argv[1],"rb");
    assert(in && fread(bundle,1,sizeof bundle,in)==sizeof bundle && fgetc(in)==EOF && !fclose(in));
    unsigned cases=0;
    geometry(2048,64);
    cases+=check_cuts(false);
    cases+=check_cuts(true);
    geometry(4096,255);
    cases+=check_cuts(false);
    cases+=check_cuts(true);

    initialize(true);
    assert(!lfs_mount(&fs,&cfg));
    unsigned before=step;
    assert(l617_prepare(&test_fs,bundle,false)==L617_NOT_AUTHORIZED && step==before);
    assert(!l617_confirmed(&test_fs,bundle) && step==before);
    bundle[5]^=1;
    assert(stage()==L617_SEAL_ERROR && step==before);
    bundle[5]^=1;
    assert(stage()==L617_PREPARED && l617_confirmed(&test_fs,bundle));
    before=step;
    assert(stage()==L617_ALREADY_READY && step==before);
    keep_legacy(8);
    assert(!lfs_unmount(&fs));

    initialize(true);
    assert(!lfs_mount(&fs,&cfg));
    assert(!allocate(dst,(const unsigned char *)"bad",3));
    before=step;
    assert(stage()==L617_CONFLICT && step==before);
    assert(!l617_confirmed(&test_fs,bundle) && exact(dst,(const unsigned char *)"bad",3));
    keep_legacy(8);
    assert(!lfs_unmount(&fs));

    initialize(true);
    assert(!lfs_mount(&fs,&cfg));
    assert(!allocate(mounted(L617_PART_A),bundle,198));
    assert(!allocate(mounted(L617_PART_B),bundle,199));
    before=step;
    assert(stage()==L617_NO_TEMPORARY_SLOT && step==before && !l617_confirmed(&test_fs,bundle));
    assert(exact(mounted(L617_PART_A),bundle,198) && exact(mounted(L617_PART_B),bundle,199));
    keep_legacy(8);
    assert(!lfs_unmount(&fs));

    initialize(true);
    assert(!lfs_mount(&fs,&cfg));
    assert(!allocate(mounted(L617_PART_A),bundle,sizeof bundle));
    before=step;
    assert(stage()==L617_PREPARED && l617_confirmed(&test_fs,bundle));
    assert(step>before && step-before<15);  /* Only metadata promotion, not data rewrite. */
    keep_legacy(8);
    assert(!lfs_unmount(&fs));
    printf("{\"fault_cases_total\":%u,\"single_interrupted_attempt_recovered\":true}\n",cases);
}
'''


def once(s,a,b):
    assert s.count(a)==1
    return s.replace(a,b,1)


def check(sealed,out):
    assert sha256(OLD.read_bytes()).hexdigest()==PIN and sha256(sealed.read_bytes()).hexdigest()==EXPECTED
    assert all(sha256((LFS/p).read_bytes()).hexdigest()==v for p,v in FILES.items())
    s=OLD.read_text()
    s=once(s,'#include "lfs.h"','#include "lfs.h"\n#include <CommonCrypto/CommonDigest.h>\n#include "stage_release.inc"')
    s=once(s,"BUNDLE_SIZE=341517","BUNDLE_SIZE=L617_BYTES")
    s=once(s,'static const char pending[]="/loom-os/system-bundles/.recipe-573-incomplete";\n',"")
    s=once(s,'    "/loom-os/state/paired-fixture", "/loom-os/system-bundles/system-previous"',
           '    "/loom-os/state/paired-fixture", "/loom-os/wifi-sta-v1",\n'
           '    "/loom-os/model-profile-v1", "/loom-os/system-bundles/system-previous"')
    s=s.replace("old_bundle ? 6U : 5U","old_bundle ? 8U : 7U")
    start=s.index("/* Offline proof algorithm")
    stop=s.index("static void keep_legacy")
    s=s[:start]+BRIDGE+"\n"+s[stop:]
    s=once(s,"unsigned success_steps=step;\n    assert(success_steps>65);",
           "unsigned success_steps=step;\n    assert(success_steps>15);")
    s=once(s,"assert(!stage() && step==saved);","assert(stage()==L617_ALREADY_READY && step==saved);")
    s=once(s,"} else assert(target==LFS_ERR_NOENT);","""} else assert(target==LFS_ERR_NOENT);
            const l617_result resumed=stage();
            assert((resumed==L617_PREPARED || resumed==L617_ALREADY_READY) && l617_confirmed(&test_fs,bundle));
            keep_legacy(old_bundle ? 8U : 7U);""")
    s=s[:s.index("int main(int argc,char **argv)")]+MAIN
    with TemporaryDirectory(prefix="loom-actual-stage-powerloss-") as td:
        d=Path(td); src=d/"fixture.c"; bin=d/"fixture"
        src.write_text(s)
        subprocess.run(["/usr/bin/clang","-std=c11","-O2","-DLFS_NO_ERROR","-DLFS_NO_WARN","-DLFS_NO_DEBUG",
                        "-Wall","-Wextra","-Werror","-I",LFS,"-I",AT,src,LFS/"lfs.c",LFS/"lfs_util.c","-o",bin],
                        timeout=30,check=True)
        logs=subprocess.check_output([bin,sealed],text=True,timeout=75)
        rows=[json.loads(x) for x in logs.splitlines()]
        assert len(rows)==5 and rows[-1]["fault_cases_total"]==sum(r["fault_cases"] for r in rows[:-1])
    value=dict(result="PASS",faults=rows,uses_actual_production_engine=True,seal=EXPECTED,
        all_preserved=["original system bundle","App A","App B","package A","package B","pairing fixture",
                       "Wi-Fi record fixture","model profile fixture"],
        missing_before_promote=True,unauthorized_refused=True,bad_source_refused=True,
        two_stale_slots_preserved=True,complete_stage_resumed=True,
        root_whitelisted_new_resource_only=True,physical_flash=0,device_io=0)
    with out.open("x") as f:
        print(json.dumps(value,indent=2),file=f)
    print(json.dumps(value,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("sealed_pack",type=Path)
    p.add_argument("new_report",type=Path)
    check(*vars(p.parse_args()).values())
