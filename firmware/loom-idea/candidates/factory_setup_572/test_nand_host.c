/* Local filesystem fixtures only. No NAND, hardware, recovery, USB or OTA calls. */
#define LOOM_572_HOST 1
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <CommonCrypto/CommonDigest.h>

static const char *local_file;
static unsigned opened, attempts, vfs, diagnostic;
static bool out_of_heap;

bool loom_system_sha256(const unsigned char *p, size_t n, unsigned char digest[32])
{
    assert(n <= 512*1024);
    return CC_SHA256(p, (CC_LONG)n, digest) == digest;
}

static unsigned char *loom_572_alloc(size_t n)
{
    attempts++;
    return out_of_heap ? NULL : malloc(n);
}

static int loom_572_open(const char *path);
#include "loom_system_assets.c"

static int loom_572_open(const char *path)
{
    assert(!strcmp(path, LOOM_SYSTEM_EXPECTED_NAND_PATH));
    opened++;
    return open(local_file, O_RDONLY|O_NOFOLLOW|O_NONBLOCK);
}

typedef int esp_err_t;
enum { ESP_OK=0, ESP_ERR_INVALID_STATE=-1, LOOM_PHASE_SYSTEM_VFS=2, LOOM_FAILED=-3 };
#define ESP_LOGE(tag, ...) do { (void)(tag); } while (0)
#define ESP_LOGI(tag, ...) do { (void)(tag); } while (0)
static const char *TAG = "host NAND preflight fixture";
static void loom_diag_note_esp(void *failure,int phase,esp_err_t err)
{
    (void)failure;
    assert(phase == LOOM_PHASE_SYSTEM_VFS && err != ESP_OK);
    diagnostic++;
}
static esp_err_t loom_system_vfs_init(void) { vfs++; return ESP_OK; }

/* The real candidate's exact early-stage gate, with the later app/OTA
 * confirmation code left out of this local test binary. */
static esp_err_t owner_preflight(void)
{
    void *failure=NULL;
    esp_err_t err;
#include "boot_gate_572_fixture.inc"
    return ESP_OK;
}

static void check_one(const char *root, const char *name)
{
    char logical[192], fixture[1024];
    assert(snprintf(logical, sizeof(logical), "/system/%s", name) < (int)sizeof(logical));
    assert(snprintf(fixture, sizeof(fixture), "%s/%s", root, name) < (int)sizeof(fixture));
    loom_system_view_t view, again;
    FILE *f=fopen(fixture,"rb");
    assert(f);
    assert(loom_system_read(logical,strlen(logical),&view)==LOOM_SYSTEM_OK);
    assert(view.data && view.size);
    for (size_t i=0;i<view.size;i++) assert(fgetc(f)==(int)view.data[i]);
    assert(fgetc(f)==EOF && fclose(f)==0);
    assert(loom_system_read(logical,strlen(logical),&again)==LOOM_SYSTEM_OK);
    assert(again.size==view.size && again.data==view.data);
}

int main(int argc,char **argv)
{
    assert(argc==4);
    local_file=argv[2];
    const char *p="/system/main.lua";
    loom_system_view_t view;
    assert(loom_system_read(p,strlen(p),&view)==LOOM_SYSTEM_UNAVAILABLE && !view.data && !opened);
    out_of_heap=!strcmp(argv[1],"oom");
    const bool success=!strcmp(argv[1],"valid");
    const esp_err_t gate=owner_preflight();
    assert((vfs==1)==success && (diagnostic==0)==success && opened==1);
    if (!success) {
        assert(gate==LOOM_FAILED && vfs==0);
        assert(loom_system_read(p,strlen(p),&view)==LOOM_SYSTEM_UNAVAILABLE && !view.data);
        return 0;
    }
    assert(gate==ESP_OK && attempts==1);
    assert(loom_system_asset_count()==74);
    for(size_t i=0;i<74;i++) check_one(argv[3],loom_system_asset_name(i));
    assert(opened==1 && attempts==1);
    return 0;
}
