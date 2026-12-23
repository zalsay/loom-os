/* A release is a signed Lua source file, never a native object or bytecode.
 * The inbox is writable; authenticate the exact buffer passed to Lua. */
#include "agent_public.h"
#ifndef AGENT_HOST
#include "psa/crypto.h"
#define N631_INBOX "/nand/loom-os/packages/"
static bool n631_verify(const uint8_t *data,size_t size,const uint8_t *signature) {
    psa_key_attributes_t attr=PSA_KEY_ATTRIBUTES_INIT;
    mbedtls_svc_key_id_t id=MBEDTLS_SVC_KEY_ID_INIT;
    const psa_algorithm_t alg=PSA_ALG_ECDSA(PSA_ALG_SHA_256);
    psa_set_key_type(&attr,PSA_KEY_TYPE_ECC_PUBLIC_KEY(PSA_ECC_FAMILY_SECP_R1));
    psa_set_key_bits(&attr,256);
    psa_set_key_usage_flags(&attr,PSA_KEY_USAGE_VERIFY_MESSAGE);
    psa_set_key_algorithm(&attr,alg);
    if(psa_crypto_init()!=PSA_SUCCESS ||
       psa_import_key(&attr,n631_public_key,sizeof n631_public_key,&id)!=PSA_SUCCESS) return false;
    bool ok=psa_verify_message(id,alg,data,size,signature,64)==PSA_SUCCESS;
    return psa_destroy_key(id)==PSA_SUCCESS && ok;
}
#else
#define N631_INBOX ""
#include "verify_host.inc"
#endif

enum { N631_HEADER=12, N631_SIG=64, N631_LIMIT=16384 };
typedef struct {
    uint32_t generation;
    size_t size;
    uint8_t bytes[];
} n631_module;

static n631_module *n631_read(const char *path) {
    int fd=open(path,O_RDONLY|O_NOFOLLOW|O_NONBLOCK);
    if(fd<0) return NULL;
    struct stat st;
    n631_module *m=NULL;
    size_t n=0;
    if(!fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_size>N631_HEADER+N631_SIG &&
       st.st_size<=N631_HEADER+N631_SIG+N631_LIMIT) {
        n=(size_t)st.st_size;
        m=m575_private(sizeof(*m)+n);
    }
    size_t pos=0;
    while(m && pos<n) {
        ssize_t got=read(fd,m->bytes+pos,n-pos);
        if(got<=0) break;
        pos+=(size_t)got;
    }
    uint8_t tail;
    bool complete=m && pos==n && read(fd,&tail,1)==0;
    if(close(fd) || !complete || memcmp(m->bytes,"LOOMAGT1",8) ||
       !n631_verify(m->bytes,n-N631_SIG,m->bytes+n-N631_SIG)) {
        free(m);
        return NULL;
    }
    memcpy(&m->generation,m->bytes+8,4); /* S31 and the host harness are little-endian. */
    m->size=n-N631_HEADER-N631_SIG;
    if(!m->generation || memchr(m->bytes+N631_HEADER,0,m->size)) {
        free(m);
        return NULL;
    }
    return m;
}

static n631_module *n631_load(void) {
    n631_module *a=n631_read(N631_INBOX "agent-a.lna");
    n631_module *b=n631_read(N631_INBOX "agent-b.lna");
    if(!a || (b && b->generation>a->generation)) { free(a); return b; }
    free(b);
    return a;
}
