#include <Security/Security.h>
static bool n631_verify(const uint8_t *data,size_t size,const uint8_t *signature) {
    const void *keys[]={kSecAttrKeyType,kSecAttrKeyClass};
    const void *values[]={kSecAttrKeyTypeECSECPrimeRandom,kSecAttrKeyClassPublic};
    CFDictionaryRef attrs=CFDictionaryCreate(NULL,keys,values,2,
        &kCFTypeDictionaryKeyCallBacks,&kCFTypeDictionaryValueCallBacks);
    CFDataRef bytes=CFDataCreate(NULL,n631_public_key,sizeof n631_public_key);
    SecKeyRef key=SecKeyCreateWithData(bytes,attrs,NULL);
    CFDataRef msg=CFDataCreate(NULL,data,size), sig=CFDataCreate(NULL,signature,64);
    assert(key);
    bool ok=SecKeyVerifySignature(key,kSecKeyAlgorithmECDSASignatureMessageRFC4754SHA256,msg,sig,NULL);
    CFRelease(key); CFRelease(bytes); CFRelease(attrs); CFRelease(msg); CFRelease(sig);
    return ok;
}
