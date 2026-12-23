"""Package the Agent independently of the firmware. Only the public key goes into NOR."""
import argparse
import json
import os
import re
import stat
import struct
from pathlib import Path
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

HERE = Path(__file__).resolve().parent
DOC = HERE.parents[3]/'system/agent/skills/loom_app_development/SKILL.md'
KEY = Path.home()/'.local/share/loom-agent-signing/v1.pem'
MAGIC = b'LOOMAGT1'


def key(init=False):
    if init:
        KEY.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        secret = ec.generate_private_key(ec.SECP256R1())
        data = secret.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption())
        with os.fdopen(os.open(KEY, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as out:
            out.write(data)
    st = KEY.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077 or st.st_uid != os.getuid():
        raise ValueError('expected owner-only signing key')
    secret = serialization.load_pem_private_key(KEY.read_bytes(), password=None)
    if not isinstance(secret, ec.EllipticCurvePrivateKey) or not isinstance(secret.curve, ec.SECP256R1):
        raise ValueError('expected P-256 key')
    return secret


def public(secret):
    return secret.public_key().public_bytes(serialization.Encoding.X962,
                                             serialization.PublicFormat.UncompressedPoint)


def render():
    raw = DOC.read_text(encoding='utf-8')
    match = re.fullmatch(r'---\n(.+?)\n---\n(.+)', raw, re.S)
    if not match or '\0' in raw or ']====]' in raw or len(raw.encode()) > 6144:
        raise ValueError('invalid skill')
    meta = json.loads(match[1])
    name = meta['name']
    if name != DOC.parent.name or not meta['description'].strip():
        raise ValueError('invalid skill metadata')
    tool = dict(type='function', function=dict(name='load_skill',description=f"Read {name}: {meta['description']}",
        parameters=dict(type='object', properties=dict(name=dict(type='string', enum=[name])),
                        required=['name'],additionalProperties=False)))
    fields = {'SKILL_TOOL': json.dumps(tool,ensure_ascii=False), 'SKILL_ID': name, 'DOCUMENT': match[2]}
    return re.sub(r'@([A-Z_]+)@',lambda m:fields[m[1]],(HERE/'agent.lua').read_text()).encode()


def sign(secret, generation, code):
    if not 0 < generation <= 0xffffffff or not 0 < len(code) <= 16384 or b'\0' in code:
        raise ValueError('invalid generation or module size')
    message = MAGIC + struct.pack('<I', generation) + code
    alg = ec.ECDSA(hashes.SHA256())
    signature = secret.sign(message, alg)
    secret.public_key().verify(signature, message, alg)
    return message + b''.join(x.to_bytes(32,'big') for x in utils.decode_dss_signature(signature))


if __name__ == '__main__':
    arg = argparse.ArgumentParser()
    arg.add_argument('--init-key',action='store_true',help='create once, never replace an existing key')
    arg.add_argument('generation',type=int)
    arg.add_argument('output',type=Path)
    opts = arg.parse_args()
    data = sign(key(opts.init_key),opts.generation,render())
    with opts.output.open('xb') as out:
        out.write(data)
    print('Signed Agent generation',opts.generation,'bytes',len(data))
