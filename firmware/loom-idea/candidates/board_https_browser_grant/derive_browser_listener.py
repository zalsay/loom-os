"""Generate a separate HTTPS-only browser grant listener from the pinned route.

It does not modify/replace the dated mTLS experiment. Generation never accesses
the board, trust store, external network or existing user records.
"""
from hashlib import sha256
from pathlib import Path
import argparse

AT=Path(__file__).resolve().parent
SOURCE=AT.with_name("board_https_model_config")/"esp_config_listener.inc"
PIN="f86d863e5e6f7c3aea39f2aa5f1d84da44e50f105e84efa0edc2d03cbce2fd88"


def once(s,a,b):
    if s.count(a)!=1: raise ValueError("pinned listener anchor mismatch")
    return s.replace(a,b,1)


def listener():
    original=SOURCE.read_bytes()
    if sha256(original).hexdigest()!=PIN: raise ValueError("different protected mTLS baseline")
    s=original.decode()
    s=s[s.index("#include <stdatomic.h>"):]
    s='''/* EXCLUSIVE native browser credential mode, separate from dated mTLS.
 * TLS is mandatory. Browser trust validates this server's IP certificate
 * and validity. This device mode never asks for TLS client certificates;
 * it requires a separate authenticated product grant on every form request.
 * Unknown/missing identity means no HTTPS listener. Initial credential
 * provisioning is deliberately absent from this source. */\n'''+s
    start=s.index("#if defined(CONFIG_ESP_TLS_SERVER_MIN_AUTH_MODE_OPTIONAL)")
    stop=s.index("typedef l616_commit_result",start)
    s=s[:start]+s[stop:]
    s=once(s,"typedef l616_commit_result (*loom_commit_in_worker)(const char *,size_t);\n","")
    s=once(s,"    const uint8_t *model_config_client_ca;\n    size_t model_config_client_ca_len;\n","")
    s=once(s,"    loom_commit_in_worker commit;\n","")
    s=once(s,'''    /* IPv4 SAN identity and current certificate validity were both checked
       by the provisioning owner before this component is invoked. */
    uint32_t valid_for_ip;
    bool trusted_clock;''','''    /* Certified IP and server key from the trusted commissioning owner.
       A different address never silently starts or changes the cert. */
    uint32_t valid_for_ip;''')
    s=once(s,"static _Atomic bool loom_https_ready;","static _Atomic bool loom_https_ready;\nstatic l618_grant l618_live;")
    s=once(s,'''    /* This callback is registered only on the mTLS-required listener below.
       ESP-TLS completes client CA verification before HTTP parsing. */''','''    /* Only the standard SSL listener may call this function. HTTPS alone
       never authorizes the request; demand a grant before serving the form. */''')
    s=once(s,'''    if(httpd_req_get_hdr_value_len(req,"Transfer-Encoding"))
        return loom_https_reply(req,"400 Bad Request","Invalid content");''','''    const size_t cookie_len=httpd_req_get_hdr_value_len(req,"Cookie");
    if(!cookie_len || cookie_len>L618_COOKIE_HEADER_MAX)
        return loom_https_reply(req,"403 Forbidden","Configuration access not granted");
    char cookie[L618_COOKIE_HEADER_MAX+1];
    const bool authorized=httpd_req_get_hdr_value_str(req,"Cookie",cookie,sizeof cookie)==ESP_OK &&
        l618_check_cookie(&l618_live,cookie,cookie_len);
    m575_wipe(cookie,sizeof cookie);
    if(!authorized) return loom_https_reply(req,"403 Forbidden","Configuration access not granted");
    if(httpd_req_get_hdr_value_len(req,"Transfer-Encoding"))
        return loom_https_reply(req,"400 Bad Request","Invalid content");''')
    s=once(s,"loom_form_write_allowed(true,req->uri","loom_form_write_allowed(authorized,req->uri")
    s=once(s,"        result=loom_https_setup->commit(body,n);","        result=l618_serial_commit(body,n);")
    s=once(s,"        loom_https_setup=NULL;","        loom_https_setup=NULL;\n        m575_wipe(&l618_live,sizeof l618_live);")
    s=once(s,'''       !setup->model_config_client_ca || !setup->model_config_client_ca_len || !setup->commit ||
       !setup->trusted_clock ||\n''','')
    s=once(s,'''    cfg.cacert_pem=setup->model_config_client_ca;
    cfg.cacert_len=setup->model_config_client_ca_len;''','''    /* No default, self-issued or embedded private key. Independent grant
       loading is mandatory; the HTTPS server does not mint a grant. */
    if(!l618_read_grant(&l618_live)) return ESP_ERR_INVALID_STATE;''')
    s=once(s,"    if(err!=ESP_OK) return err;\n    loom_https_setup=setup;",'''    if(err!=ESP_OK) {
        m575_wipe(&l618_live,sizeof l618_live);
        return err;
    }
    loom_https_setup=setup;''')
    return s.replace("loom_https","l618_https")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_include",type=Path)
    with parser.parse_args().new_include.open("x") as f:
        f.write(listener())
