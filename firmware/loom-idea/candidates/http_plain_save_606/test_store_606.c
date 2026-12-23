/* Host test for plain-text model store + form submit. */
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <stdlib.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/stat.h>

#define LOOM606_HOST 1
#include "model_profile_606.h"
#include "model_profile_606.inc"
#include "model_store_606.inc"
#include "model_submit_606.inc"

static int fails=0;
#define CHECK(x) do{if(!(x)){printf("FAIL %d: %s\n",__LINE__,#x);fails++;}}while(0)

static void test_crc32(void) {
    const char *s="hello";
    uint32_t c=m606_crc32(s,5);
    CHECK(c==0x3610a686u);
    printf("crc32 hello: %08x\n",c);
}

static void test_profile_valid(void) {
    m575_profile_t p={0};
    p.provider=M575_OPENAI; p.effort=M575_DEFAULT;
    strcpy(p.endpoint,"https://api.openai.com/v1");
    strcpy(p.model,"gpt-5.6-sol");
    strcpy(p.key,"sk-test1234567890");
    CHECK(m575_profile_valid(&p));
    strcpy(p.endpoint,"http://insecure.com");
    CHECK(!m575_profile_valid(&p));
    strcpy(p.endpoint,"https://api.openai.com/v1");
    strcpy(p.key,"bad key!");
    CHECK(!m575_profile_valid(&p));
}

static void test_store_roundtrip(void) {
    unlink(M606_FILE);
    m575_profile_t p={0},out={0};
    p.provider=M575_ANTHROPIC; p.effort=M575_DEFAULT;
    strcpy(p.endpoint,"https://api.anthropic.com/v1");
    strcpy(p.model,"claude-sonnet-4-6");
    strcpy(p.key,"sk-ant-test-key-12345");
    CHECK(m575_save(&p));
    int r=m575_load(&out);
    CHECK(r==M575_OK);
    CHECK(memcmp(&p,&out,sizeof p)==0);
    /* Plaintext check at offset 4+2+129+65=200 */
    int fd=open(M606_FILE,O_RDONLY);
    char buf[512]; int n=read(fd,buf,sizeof buf-1); close(fd);
    CHECK(n>0);
    buf[n]=0;
    const char *key_ptr=(const char *)(buf+4+2+129+65);
    CHECK(strncmp(key_ptr,"sk-ant-test-key-12345",21)==0);

    /* Corrupt file */
    fd=open(M606_FILE,O_WRONLY);
    lseek(fd,10,SEEK_SET);
    char x='X'; write(fd,&x,1); close(fd);
    m575_wipe(&out,sizeof out);
    r=m575_load(&out);
    CHECK(r==M575_BAD);
    printf("corrupt load: %d\n",r);
    /* Restore for next test */
    unlink(M606_FILE);
    CHECK(m575_save(&p));
}

static void test_form_submit(void) {
    unlink(M606_FILE);
    const char *body1="p=0&u=https%3A%2F%2Fapi.openai.com%2Fv1&m=gpt-5.6-sol&e=0&r=1&k=sk-test-abcdef123456";
    int r=loom_form_submit(body1,strlen(body1));
    CHECK(r==L606_SAVED);
    printf("first submit: %d\n",r);
    m575_profile_t p={0};
    int lr=m575_load(&p);
    CHECK(lr==M575_OK);
    CHECK(p.provider==M575_OPENAI);
    CHECK(strcmp(p.model,"gpt-5.6-sol")==0);
    CHECK(strcmp(p.key,"sk-test-abcdef123456")==0);
    /* Keep key, same values -> UNCHANGED */
    const char *body2="p=0&u=https%3A%2F%2Fapi.openai.com%2Fv1&m=gpt-5.6-sol&e=0&r=0&k=";
    r=loom_form_submit(body2,strlen(body2));
    CHECK(r==L606_UNCHANGED);
    printf("unchanged submit: %d\n",r);
    /* Change model, keep key */
    const char *body3="p=0&u=https%3A%2F%2Fapi.openai.com%2Fv1&m=gpt-5.4-mini&e=0&r=0&k=";
    r=loom_form_submit(body3,strlen(body3));
    CHECK(r==L606_SAVED);
    lr=m575_load(&p);
    CHECK(lr==M575_OK);
    CHECK(strcmp(p.model,"gpt-5.4-mini")==0);
    CHECK(strcmp(p.key,"sk-test-abcdef123456")==0);
    printf("keep-key submit: %d model=%s\n",r,p.model);
    /* Bad provider */
    const char *body4="p=9&u=https%3A%2F%2Fapi.openai.com%2Fv1&m=test&e=0&r=1&k=x";
    r=loom_form_submit(body4,strlen(body4));
    CHECK(r==L606_INVALID);
    printf("bad provider: %d\n",r);
    /* Missing fields */
    const char *body5="p=0&u=test";
    r=loom_form_submit(body5,strlen(body5));
    CHECK(r==L606_INVALID);
    printf("missing fields: %d\n",r);
}

int main(void) {
    test_crc32();
    test_profile_valid();
    test_store_roundtrip();
    test_form_submit();
    if(fails) { printf("%d FAILURES\n",fails); return 1; }
    assert(unlink(M606_FILE)==0);
    printf("ALL PASS\n");
    return 0;
}
