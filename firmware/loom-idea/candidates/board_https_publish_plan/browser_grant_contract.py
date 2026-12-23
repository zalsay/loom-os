"""Offline authorization contract for a separate future candidate without RTC.

Not a service, enrollment implementation, certificate provisioner, or adapter
for the existing dated-mTLS candidate. Host HMAC keys and tokens supplied to
the test are fixtures only; production uses the privileged on-board key API
and atomic protected storage, after separate authorization of that scope.
"""
from dataclasses import dataclass
from hashlib import sha256
import hmac
import json
import re
import sys

COOKIE="__Host-LoomModelConfig"
PURPOSE=b"loom/board-browser/model-config/write/v1\x00"
ROUTE="/loom/config"
TOKEN=re.compile(r"[0-9a-f]{64}\Z")
TAG=re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True)
class Record:
    version: int
    scope: str
    digest: str


def parse_cookie(field):
    if not isinstance(field,str) or len(field)>2048 or not field.isascii() or "\r" in field or "\n" in field:
        return None
    found=None
    for pair in field.split(";"):
        name,equals,value=pair.strip().partition("=")
        if name==COOKIE:
            if found is not None or equals!="=" or not TOKEN.fullmatch(value):
                return None
            found=value
    return found


def digest(key,token):
    # Test backend only; in firmware the key operation must not export its key.
    return hmac.digest(key,PURPOSE+bytes.fromhex(token),sha256).hex()


def authenticated_model_write(*, tls, route, host, origin, type_is_form, cookie, record, key, ip_identity):
    if (not tls or not isinstance(ip_identity,str) or not ip_identity or route!=ROUTE
            or host!=ip_identity or origin!="https://"+ip_identity
            or not type_is_form or not isinstance(record,Record) or record.version!=1
            or record.scope!="model-config:write" or not isinstance(record.digest,str)
            or not TAG.fullmatch(record.digest)):
        return False
    token=parse_cookie(cookie)
    return bool(token and hmac.compare_digest(digest(key,token),record.digest))


def mock_finish_authorized_enrollment(*, approved_local, tls, issued_fixture, fixture_key):
    """Models the state after a separately verified, one-time local grant."""
    if not approved_local or not tls or not TOKEN.fullmatch(issued_fixture):
        return None
    record=Record(1,"model-config:write",digest(fixture_key,issued_fixture))
    return record, (f"{COOKIE}={issued_fixture}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=31536000")


def test():
    key=b"TEST ONLY HMAC fixture secret"
    first="12"*32
    second="34"*32
    base={"approved_local":True,"tls":True,"issued_fixture":first,"fixture_key":key}
    assert mock_finish_authorized_enrollment(**{**base,"approved_local":False}) is None
    assert mock_finish_authorized_enrollment(**{**base,"tls":False}) is None
    assert mock_finish_authorized_enrollment(**{**base,"issued_fixture":""}) is None
    record,cookie=mock_finish_authorized_enrollment(**base)
    rotate,_=mock_finish_authorized_enrollment(**{**base,"issued_fixture":second})
    assert all(f in cookie for f in ["; Path=/","; Secure","; HttpOnly","; SameSite=Strict","; Max-Age="])
    assert "; Domain=" not in cookie and first not in repr(record)
    path="192.0.2.2"
    fields=dict(tls=True,route=ROUTE,host=path,origin="https://"+path,type_is_form=True,
                cookie=cookie.split(";")[0], record=record,key=key,ip_identity=path)
    def allowed(**k): return authenticated_model_write(**{**fields,**k})
    assert allowed()
    assert allowed(record=Record(**vars(record)))  # Restart with same committed record.
    checks=[
        {"tls":False},{"route":"/install"},{"route":ROUTE+"?q"},
        {"host":"wrong.invalid"},{"origin":"https://wrong.invalid"},{"origin":""},
        {"origin":"http://"+path},{"type_is_form":False},{"cookie":""},
        {"cookie":f"{COOKIE}={second}"},{"cookie":f"{COOKIE}={first}; {COOKIE}={first}"},
        {"cookie":f"{COOKIE}=\"{first}\""},{"cookie":f"{COOKIE}={first}\r\n"},
        {"record":None},{"record":rotate},{"record":Record(1,"usb-install",record.digest)},
        {"record":Record(0,record.scope,record.digest)},{"record":Record(1,record.scope,"broken")},
        {"record":Record(1,record.scope,None)},
    ]
    for c in checks:
        assert not allowed(**c),c.keys()
    assert allowed(record=rotate,cookie=f"{COOKIE}={second}")
    print(json.dumps(dict(result="PASS",deny_cases=len(checks)+3,
           protects_only_model_write=True,sticky_after_restart=True,
           revoked_and_rotated_token_rejected=True,does_not_use_board_wall_time=True,
           cookie_set_only_with_authorized_local_tls=True,
           tested_in_production=False,enrollment_channel_implemented=False,hardware_io=0),indent=2))


if __name__=="__main__":
    if len(sys.argv)!=1:
        raise SystemExit("offline contract tests only")
    test()
