/* Private LittleFS authorization record, outside exported Iris packages and
 * App-private storage. No call from normal boot: load lazily on owner Settings
 * or a recognized paired-Install USB request. No NVS driver or formatting. */
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#ifndef L566_PATH
#define L566_PATH "/nand/loom-os/state/loom-usb-install-v1"
#endif

enum { L566_HASH=32, L566_HEADER=8, L566_BODY=L566_HEADER+L565_KEY,
       L566_RECORD=L566_BODY+L566_HASH };
static const uint8_t l566_header[L566_HEADER]={'L','O','O','M','U','S','B',1};
enum l566_read { L566_FAILED, L566_MISSING, L566_VALID };
#ifndef LOOM565_HOST_TEST
static bool l566_hash(const uint8_t *bytes, size_t len, uint8_t *out)
{
    size_t count=0;
    return psa_hash_compute(PSA_ALG_SHA_256,bytes,len,out,L566_HASH,&count)==PSA_SUCCESS
        && count==L566_HASH;
}
#endif

static enum l566_read l566_read_record(uint8_t *key)
{
    int fd=open(L566_PATH,O_RDONLY);
    if (fd<0) return errno==ENOENT ? L566_MISSING : L566_FAILED;
    struct stat st;
    uint8_t buf[L566_RECORD], digest[L566_HASH], tail;
    bool ok=fstat(fd,&st)==0 && S_ISREG(st.st_mode) && st.st_size==sizeof(buf)
        && read(fd,buf,sizeof(buf))==sizeof(buf) && read(fd,&tail,1)==0;
    if (close(fd)!=0 || !ok || memcmp(buf,l566_header,sizeof(l566_header)) ||
        !l566_hash(buf,L566_BODY,digest) || memcmp(buf+L566_BODY,digest,sizeof(digest)))
        return L566_FAILED;
    memcpy(key,buf+L566_HEADER,L565_KEY);
    return L566_VALID;
}

static bool l565_store(const uint8_t *key)
{
    if (!key) {
        if (unlink(L566_PATH)!=0 && errno!=ENOENT) return false;
        uint8_t unused[L565_KEY];
        return l566_read_record(unused)==L566_MISSING;
    }
    uint8_t buf[L566_RECORD];
    memcpy(buf,l566_header,sizeof(l566_header));
    memcpy(buf+L566_HEADER,key,L565_KEY);
    if (!l566_hash(buf,L566_BODY,buf+L566_BODY)) return false;
    // One new file only; never overwrite an existing authorization record.
    int fd=open(L566_PATH,O_WRONLY|O_CREAT|O_EXCL,0600);
    if (fd<0) return false;
    bool ok=write(fd,buf,sizeof(buf))==sizeof(buf) && fsync(fd)==0;
    if (close(fd)!=0) ok=false;
    uint8_t stored[L565_KEY];
    if (ok) ok=l566_read_record(stored)==L566_VALID && !memcmp(stored,key,L565_KEY);
    if (!ok) {
        // This attempt exclusively created this specific file, never an older key.
        (void)unlink(L566_PATH);
    }
    return ok;
}
