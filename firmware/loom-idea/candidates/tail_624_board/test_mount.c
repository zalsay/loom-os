#include <stdbool.h>
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <CommonCrypto/CommonDigest.h>
#include "tail_hashes.h"
#define LOOM624_HOST
enum {ESP_PARTITION_TYPE_DATA=1, ESP_PARTITION_SUBTYPE_APP_OTA_1=17, ESP_PARTITION_MMAP_DATA=0, ESP_OK=0};
typedef unsigned esp_partition_mmap_handle_t;
typedef struct {
    const char *label; unsigned subtype, address, size; bool readonly;
} esp_partition_t;
static esp_partition_t app={"loom_app",17,0x500000,0x700000,false};
static esp_partition_t parts[]={{"loom_system",0x42,0xc00000,0x200000,true},
                                {"loom_ui",0x41,0xe00000,0x200000,true}};
static unsigned char system_data[SYSTEM_BYTES],ui_data[UI_BYTES];
static unsigned mappings, fail_address;
static const esp_partition_t *esp_ota_get_running_partition(void) {return &app;}
static const esp_partition_t *esp_partition_find_first(int type,int subtype,const char *name) {
    assert(type==1);
    for (int i=0;i<2;i++) if (parts[i].subtype==(unsigned)subtype && !strcmp(parts[i].label,name)) return parts+i;
    return NULL;
}
static int esp_partition_mmap(const esp_partition_t *p,size_t off,size_t size,int mode,const void **ptr,unsigned *handle){
    assert(off==(p==parts?0xd0000:0) && mode==0 && size==(p==parts?SYSTEM_BYTES:UI_BYTES));
    if(p->address==fail_address) return -1;
    *ptr=p==parts?system_data:ui_data;
    *handle=p==parts?1:2;
    assert(!(mappings & *handle));
    mappings|=*handle;
    return 0;
}
static void esp_partition_munmap(unsigned h){assert(mappings&h);mappings^=h;}
static bool loom_system_sha256(const unsigned char *p,size_t n,unsigned char out[32]){
    return CC_SHA256(p,(CC_LONG)n,out)!=NULL;
}
#include "tail_mount.inc"
static void read_blob(const char *file,unsigned char *buf,size_t n){
    FILE *fp=fopen(file,"rb");
    assert(fp && fread(buf,1,n,fp)==n && fgetc(fp)==EOF && !fclose(fp));
}
static int rejects;
static void denied(void){
    assert(!loom624_mount() && !loom624_system && !loom624_ui && !mappings);
    ++rejects;
}
int main(void){
    read_blob("loom_system.bin",system_data,SYSTEM_BYTES);
    read_blob("loom_ui.bin",ui_data,UI_BYTES);
    app.address=0x210000; denied(); app.address=0x500000;
    app.subtype=16; denied(); app.subtype=17;
    for(int i=0;i<2;i++){
        esp_partition_t old=parts[i];
        parts[i].label="missing"; denied(); parts[i]=old;
        parts[i].readonly=false; denied(); parts[i]=old;
        parts[i].address+=4096; denied(); parts[i]=old;
        parts[i].size-=4096; denied(); parts[i]=old;
        fail_address=parts[i].address; denied(); fail_address=0;
        unsigned char *p=i?ui_data:system_data;
        p[0]^=1; denied(); p[0]^=1;
    }
    assert(loom624_mount() && loom624_ui==ui_data && loom624_system==system_data && mappings==3);
    printf("PASS: %d rejected loads, no mapping leaks, both exact resources mounted\n",rejects);
}
