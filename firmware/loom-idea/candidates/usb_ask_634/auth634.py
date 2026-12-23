"""Private debug identity, distinct from the release signing key."""
from pathlib import Path
import importlib.util, os, stat
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec,utils

KEY=Path.home()/'.local/share/loom-usb-ask/v1.pem'
spec=importlib.util.spec_from_file_location('debug_identity',Path(__file__).resolve().parent.with_name('agent_nand_631')/'bundle.py')
provider=importlib.util.module_from_spec(spec)
spec.loader.exec_module(provider)
provider.KEY=KEY

def debug_key(init=False):
    if init: KEY.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    s=KEY.parent.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o077:
        raise ValueError('expected an owner-only debug key directory')
    return provider.key(init=init and not KEY.exists())

def sign(secret,packet):
    if not packet.startswith(b'LQ1\x01') or not 36<len(packet)<=548:
        raise ValueError('invalid Ask packet')
    sig=secret.sign(packet,ec.ECDSA(hashes.SHA256()))
    return packet+b''.join(n.to_bytes(32,'big') for n in utils.decode_dss_signature(sig))
