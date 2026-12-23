/* Native validation and exact production file I/O with a host AEAD callback. */
#define LOOM575_HOST 1
#include "model_profile_575.inc"
#include <stdbool.h>
#include <unistd.h>
#include <stdio.h>
#include <stdlib.h>
typedef bool (*test_crypt_t)(bool,const m575_profile_t *,m575_profile_t *,uint8_t *);
static test_crypt_t backend;
static bool available;
static int point;
static int calls;
static void *m575_private(size_t n) { return calloc(1,n); }
static int m575_key_id(void) { return available ? 0:-1; }
static bool m575_crypto(bool write,const m575_profile_t *in,m575_profile_t *out,uint8_t box[M575_BOX]) {
    return available && backend && backend(write,in,out,box);
}
static ssize_t m575_test_write(int fd,const void *bytes,size_t n) {
    ++calls;
    if(point==1) return write(fd,bytes,n/2);
    return write(fd,bytes,n);
}
static int m575_test_sync(int fd) {
    ++calls;
    if(point==2) return -1;
    return fsync(fd);
}
static int m575_test_rename(const char *old,const char *dst) {
    ++calls;
    if(point==3) return -1;
    return rename(old,dst);
}
#define write m575_test_write
#define fsync m575_test_sync
#define rename m575_test_rename
#include "model_store_575.inc"
#undef write
#undef fsync
#undef rename
void open_fixture(test_crypt_t callback,bool key,int fail_at) {
    backend=callback; available=key; point=fail_at; calls=0;
}
bool put(const m575_profile_t *p) { return m575_save(p); }
int get(m575_profile_t *p) { return m575_load(p); }
int mutations(void) { return calls; }
bool capability(void) { return m575_probe_crypto(); }
