"""Run the actual C worker and existing signed NAND / USB Ask tests with synthetic audio + HTTP."""
import runpy,sys,tempfile,signal
from pathlib import Path
from build_voice import HERE,storage,agent,patch

usb=HERE.with_name("usb_ask_634")
sys.path.insert(0,str(usb))
suite=runpy.run_path(str(usb/'test.py'))['suite']
base=suite.integrate
fixture=suite.harness

def integrate(main,test_key):
    base(main,test_key=test_key)
    storage(main)
    agent(main)

def harness(d):
    fixture(d)
    patch(d/'test.c',[
        ('#include "../http_plain_save_606/ui_606.inc"','#include "profiles.inc"'),
        ('#include "agent.inc"',(HERE/'mock_audio.inc').read_text()+'\n#include "agent.inc"'),
        ('int main(void) {',(HERE/'checks.inc').read_text()+'\nint main(void) {'),
        ('    nand_checks();','    nand_checks();\n    check_voice();')])

if __name__=='__main__':
    signal.alarm(50)
    suite.integrate=integrate
    suite.harness=harness
    with tempfile.TemporaryDirectory() as d: suite.test(Path(d))
