"""Python client -> real C RPC handler -> real NAND VM + Claw -> synthetic HTTP."""
from pathlib import Path
from tempfile import TemporaryDirectory
import asyncio, os, runpy, struct, subprocess
from cryptography.hazmat.primitives.asymmetric import ec
import ask

here=Path(__file__).resolve().parent
build=runpy.run_path(str(here/'build.py'))
suite=runpy.run_path(str(here.with_name('agent_feedback_633')/'test_agent.py'))['suite']
debug=ec.generate_private_key(ec.SECP256R1())
other=ec.generate_private_key(ec.SECP256R1())
suite.integrate=lambda main,test_key: build['integrate'](main,test_key=test_key,debug=debug)
original=suite.harness
def harness(d):
    original(d)
    edit=build['edit']
    edit(d/'test.c','int main(void) {',(here/'peer.inc').read_text()+'\nint main(void) {')
    edit(d/'test.c','    free(a627_cache);a627_cache=NULL;', '    peer634();\n    free(a627_cache);a627_cache=NULL;')
suite.harness=harness

def exercise(pipe):
    def rpc(p,deny=False):
        pipe.stdin.write(struct.pack('<H',len(p))+p)
        pipe.stdin.flush()
        count,=struct.unpack('<H',pipe.stdout.read(2))
        if deny:
            assert count==65535
            return
        assert count<=796,(count,p[:4])
        data=pipe.stdout.read(count)
        assert len(data)==count
        return data
    boot=987654321
    nonce=os.urandom(16)
    hello=ask.packet(ask.HELLO)
    ref=rpc(hello)[4:20]+nonce
    read=ask.packet(ask.READ,ref,b'\0\0')
    close=ask.packet(ask.CLOSE,ref)
    def submit(text,key=debug):
        return ask.sign(key,ask.packet(ask.ASK,ref,text))
    for txt in [b'\x00',b' ',b'\xc0\xaf',b'\xed\xa0\x80',b'\xf4\x90\x80\x80',b'\xf0']:
        rpc(submit(txt),True)
    rpc(submit(b'bad key',other),True)
    good=submit(b'hi')
    rpc(good[:36]+b'ho'+good[38:],True)
    rpc(good[:-1],True)
    rpc(good+b'x'*512,True)
    rpc(read,True)
    assert rpc(good)[3]==ask.WAIT
    rpc(good,True)
    assert rpc(hello)[3]==ask.BUSY
    assert rpc(read)[3]==ask.WAIT
    rpc(read[:20]+os.urandom(16)+read[36:],True)
    rpc(read[:-2]+b'\x01\x00',True)
    rpc(b'r')
    assert rpc(read)[28:]==b'first answer'
    rpc(read[:-2]+b'\xff\xff',True)
    rpc(close)
    rpc(good,True)
    rpc(read,True)
    print('PASS signed admission, malformed UTF-8, replay, stale token, bounds')
    async def queries():
        submitted=0
        mode='long'
        async def exchange(p):
            nonlocal submitted
            r=rpc(p)
            if p[3]==ask.ASK:
                submitted+=1
                if mode=='loss': raise TimeoutError
            if p[3]==ask.READ and r[3]==ask.WAIT:
                rpc(b'r')
                if mode=='long': rpc(b'l')
            return r
        result=await ask.ask(exchange,boot,debug,'你好',delay=0)
        assert result['reply']=='a'+'好'*900 and result['http']=='2xx'
        rpc(b'e')
        mode='error'
        result=await ask.ask(exchange,boot,debug,'hi',delay=0)
        assert not result['ok'] and 'Access denied' in result['error'] and 'private' not in str(result)
        assert result['http']=='4xx'
        rpc(b's')
        mode='loss'
        try: await ask.ask(exchange,boot,debug,'hi',delay=0)
        except TimeoutError: pass
        else: assert False
        rpc(b'x'); rpc(b'r')
        assert submitted==3
        mode='busy'
        rpc(b'b')
        try: await ask.ask(exchange,boot,debug,'hi',delay=0)
        except ask.AskError as e: assert 'busy' in str(e)
        else: assert False
        rpc(b'u')
        for invalid in ['',' '*8,'a'*513,'a\0b']:
            try: await ask.ask(exchange,boot,debug,invalid,delay=0)
            except ask.AskError: pass
            else: assert False
        assert submitted==4
    asyncio.run(queries())
    print('PASS Python Ask -> C handler, UTF-8 split, redacted errors, busy, dropped ACK without resubmit')
    for abandon in (b't',b'd'):
        ref=rpc(hello)[4:20]+os.urandom(16)
        assert rpc(submit(b'q'*512))[3]==ask.WAIT
        rpc(abandon); rpc(b'x')
        rpc(ask.packet(ask.READ,ref,b'\0\0'),True)
        rpc(b'r')
    print('PASS disconnect and deadline cleanup while worker still holds its reference')
    pipe.stdin.write(b'\0\0'); pipe.stdin.flush()

class Driver:
    @staticmethod
    def run(cmd,**kw):
        if len(cmd)!=1: return subprocess.run(cmd,**kw)
        with subprocess.Popen(cmd,cwd=kw['cwd'],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
            try:
                while True:
                    line=proc.stdout.readline()
                    assert line
                    if line==b'LQ1 ready\n': break
                    print(line.decode().strip())
                exercise(proc)
                output,_=proc.communicate(timeout=20)
                print(output.decode().strip())
                assert proc.returncode==0
            finally:
                if proc.poll() is None: proc.kill()
suite.subprocess=Driver
if __name__=='__main__':
    import signal
    if not __debug__: raise RuntimeError('checks required')
    signal.alarm(50)
    with TemporaryDirectory() as d: suite.test(Path(d))
