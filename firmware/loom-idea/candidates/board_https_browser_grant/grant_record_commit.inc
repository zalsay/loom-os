/* For the reviewed, owner-authorized commissioning component only. This unit
 * is not referenced from HTTP, startup, USB Install or normal model Save.
 * The verification adapter must be stopped and the new path exclusively owned
 * by this worker while installing/revoking. No generic path or data writer. */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <sys/stat.h>
#include <unistd.h>

#define L618_GRANT_PENDING L618_GRANT_FILE ".new"

static int l618_record_read_exact(const char *path,uint8_t data[L618_GRANT_LEN]) {
    const int fd=open(path,O_RDONLY|O_NOFOLLOW|O_NONBLOCK);
    if(fd<0) return errno==ENOENT ? 0:-1;
    struct stat st;
    uint8_t tail;
    bool ok=fstat(fd,&st)==0 && S_ISREG(st.st_mode) && st.st_size==L618_GRANT_LEN &&
        read(fd,data,L618_GRANT_LEN)==L618_GRANT_LEN && read(fd,&tail,1)==0;
    if(close(fd)!=0) ok=false;
    return ok ? 1:-1;
}

static bool l618_make_record(l618_mac_fn mac,const uint8_t token[L618_TAG_LEN],
                             bool revoke,uint8_t fresh[L618_GRANT_LEN]) {
    memset(fresh,0,L618_GRANT_LEN);
    fresh[0]='L'; fresh[1]='M'; fresh[2]=1; fresh[3]=revoke?0:1;
    if(!revoke && (!token || !l618_proof(mac,token,fresh+4))) return false;
    return l618_record_seal(mac,fresh,fresh+36);
}

/* Only verified owner records enter here. The token itself never reaches
 * storage. Corrupt existing state and unknown leftovers are not overwritten.
 * The commissioning layer must not expose new writable filesystem permissions. */
static bool l618_commit_record_for_local_owner(l618_mac_fn mac,const uint8_t token[L618_TAG_LEN],
         bool revoke,bool independently_approved_local,bool verifier_stopped) {
    if(!independently_approved_local || !verifier_stopped || !mac) return false;
    uint8_t fresh[L618_GRANT_LEN]={0}, present[L618_GRANT_LEN]={0}, staged[L618_GRANT_LEN]={0};
    l618_grant validated={0};
    bool result=false;
    if(!l618_make_record(mac,token,revoke,fresh)) goto cleanup;
    const int was=l618_record_read_exact(L618_GRANT_FILE,present);
    if(was<0 || (was==1 && !l618_load_authenticated(&validated,mac,present,sizeof present))) goto cleanup;
    if(was==1 && !memcmp(present,fresh,sizeof fresh)) {
        result=true;
        goto cleanup;
    }
    const int temporary=l618_record_read_exact(L618_GRANT_PENDING,staged);
    if(temporary<0 || (temporary==1 && memcmp(staged,fresh,sizeof fresh))) goto cleanup;
    if(temporary==0) {
        const int fd=open(L618_GRANT_PENDING,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW,0600);
        if(fd<0) goto cleanup;
        const bool synced=write(fd,fresh,sizeof fresh)==sizeof fresh && fsync(fd)==0;
        if(close(fd)!=0 || !synced) goto cleanup;
    }
    if(l618_record_read_exact(L618_GRANT_PENDING,staged)!=1 || memcmp(staged,fresh,sizeof fresh) ||
       !l618_load_authenticated(&validated,mac,staged,sizeof staged)) goto cleanup;
    const int now=l618_record_read_exact(L618_GRANT_FILE,staged);
    if(now!=was || (now==1 && memcmp(present,staged,sizeof present))) goto cleanup;
    if(rename(L618_GRANT_PENDING,L618_GRANT_FILE)!=0) goto cleanup;
    result=l618_record_read_exact(L618_GRANT_FILE,staged)==1 && !memcmp(staged,fresh,sizeof fresh) &&
        l618_load_authenticated(&validated,mac,staged,sizeof staged);
cleanup:
    m575_wipe(fresh,sizeof fresh);
    m575_wipe(present,sizeof present);
    m575_wipe(staged,sizeof staged);
    m575_wipe(&validated,sizeof validated);
    return result;
}
