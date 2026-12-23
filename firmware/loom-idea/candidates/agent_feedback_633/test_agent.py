"""Run the 631 Claw/NAND tests with the new reporting and a synthetic failed request."""
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import runpy

here=Path(__file__).resolve().parent
candidate=runpy.run_path(str(here/'build.py'))
prior=candidate['prior']
spec=importlib.util.spec_from_file_location('nand_host_tests',prior.HERE/'test.py')
suite=importlib.util.module_from_spec(spec)
spec.loader.exec_module(suite)
suite.integrate=candidate['integrate']
suite.patch_core=candidate['patch_core']
old_harness=suite.harness

def harness(d):
    old_harness(d)
    c=d/'test.c'
    prior.edit(c,'    assert(!strcmp(r->url,expected_url));','''    assert((loom633_agent_status()&255)==F633_MODEL);
    if(scenario==999) {
        ++calls;
        loom633_http_status(401);
        *err=strdup("HTTP 401: private response content");
        return ESP_FAIL;
    }
    loom633_http_status(200);
    assert(!strcmp(r->url,expected_url));''')
    prior.edit(c,'    puts("PASS real Claw tool round, reasoning replay, final answer");','''
    uint32_t ok=loom633_agent_status();
    assert((ok&65535)==(2<<8|F633_OK));
    scenario=999; calls=0;
    a627_job *failure=a627_submit("hi",true,false);
    assert(failure);
    run();
    assert(calls==1 && atomic_load(&failure->done) && failure->error);
    assert(strstr(failure->error,"Access denied") && !strstr(failure->error,"private"));
    assert((loom633_agent_status()&65535)==(4<<8|F633_RESPONSE));
    assert((loom633_agent_status()>>16)==(ok>>16)+1);
    a627_detach(&failure);
    assert(!strcmp(f633_failure("HTTP 429: secret"),"Rate or quota limit. Try later."));
    assert(strstr(f633_failure("HTTP request failed: ESP_FAIL"),"Connection failed"));
    puts("PASS worker progress, success, 401, redaction, quota and connection failure");''')
suite.harness=harness
if __name__=='__main__':
    with TemporaryDirectory() as directory:
        suite.test(Path(directory))
