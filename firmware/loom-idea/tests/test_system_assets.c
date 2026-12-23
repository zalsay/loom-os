#include "loom_system_assets.h"
#include "loom_system_sha256.h"

#include <CommonCrypto/CommonDigest.h>
#include <stdio.h>
#include <string.h>

#define CHECK(x) do { if (!(x)) { \
    fprintf(stderr, "check failed at %d: %s\n", __LINE__, #x); return 1; \
} } while (0)

static int hash_mode;
static unsigned calls;

/* Host-only SHA-256 backend. Mode 1 injects a hash-library failure; mode 2
 * injects a digest mismatch. Neither replaces the normal exact-byte tests. */
bool loom_system_sha256(const unsigned char *data, size_t size, unsigned char digest[32])
{
    ++calls;
    if (hash_mode == 1) return false;
    if (CC_SHA256(data, (CC_LONG)size, digest) == NULL) return false;
    if (hash_mode == 2) digest[0] ^= 1;
    return true;
}

static loom_system_result_t read_asset(const char *path, loom_system_view_t *out)
{
    return loom_system_read(path, strlen(path), out);
}

static int compare_all(int argc, char **argv)
{
    size_t bytes = 0, count = 0;
    for (int i = 2; i < argc; i++) {
        char path[192];
        int n = snprintf(path, sizeof(path), "/system/%s", argv[i]);
        CHECK(n > 0 && (size_t)n < sizeof(path));
        loom_system_view_t view = {0};
        CHECK(loom_system_read(path, (size_t)n, &view) == LOOM_SYSTEM_OK);
        CHECK(view.data != NULL && view.size != 0);
        FILE *source = fopen(argv[i], "rb");
        CHECK(source != NULL);
        unsigned char chunk[512];
        for (size_t pos = 0; pos < view.size;) {
            size_t length = view.size - pos;
            if (length > sizeof(chunk)) length = sizeof(chunk);
            CHECK(fread(chunk, 1, length, source) == length);
            CHECK(memcmp(view.data + pos, chunk, length) == 0);
            pos += length;
        }
        CHECK(fgetc(source) == EOF && feof(source));
        CHECK(fclose(source) == 0);
        bytes += view.size;
        ++count;
    }
    CHECK(calls == count);
    printf("PASS %zu files %zu bytes\n", count, bytes);
    return 0;
}

static int denied(void)
{
    static const char *invalid[] = {
        "", "/system", "/system/", "/systematic/main.lua", "/nand/main.lua",
        "main.lua", "/system//main.lua", "/system/./main.lua",
        "/system/api/../main.lua", "/system/ui\\launcher.lua",
        "/system/%6dain.lua", "/system/core/.lua", "/SYSTEM/main.lua",
        "/system/main.lua/", "/system/main.LUA",
    };
    loom_system_view_t out;
    for (size_t i = 0; i < sizeof(invalid) / sizeof(invalid[0]); ++i) {
        out = (loom_system_view_t){(const unsigned char *)"old", 3};
        CHECK(read_asset(invalid[i], &out) == LOOM_SYSTEM_INVALID_PATH);
        CHECK(!out.data && !out.size);
    }
    const char with_nul[] = "/system/main.lua\0suffix.lua";
    CHECK(loom_system_read(with_nul, sizeof(with_nul) - 1, &out) == LOOM_SYSTEM_INVALID_PATH);
    CHECK(loom_system_read(NULL, 16, &out) == LOOM_SYSTEM_INVALID_PATH);
    CHECK(loom_system_read("/system/main.lua", (size_t)-1, &out) == LOOM_SYSTEM_INVALID_PATH);
    CHECK(read_asset("/system/main.lua", NULL) == LOOM_SYSTEM_INVALID_PATH);
    CHECK(read_asset("/system/ui/other.lua", &out) == LOOM_SYSTEM_NOT_FOUND);
    CHECK(!out.data && !out.size && calls == 0);
    puts("PASS denied");
    return 0;
}

static int failures(void)
{
    const char launcher[] = "/system/ui/launcher.lua";
    loom_system_view_t view = {0};
    CHECK(read_asset(launcher, &view) == LOOM_SYSTEM_OK && view.size > 0);
    hash_mode = 1;
    CHECK(read_asset(launcher, &view) == LOOM_SYSTEM_HASH_ERROR && !view.data && !view.size);
    hash_mode = 2;
    CHECK(read_asset(launcher, &view) == LOOM_SYSTEM_INTEGRITY_ERROR && !view.data && !view.size);
    hash_mode = 0;
    CHECK(read_asset(launcher, &view) == LOOM_SYSTEM_OK && view.size > 0 && calls == 4);
    puts("PASS failures");
    return 0;
}

static int names(void)
{
    const size_t count = loom_system_asset_count();
    CHECK(count == 70);
    CHECK(loom_system_asset_name(count) == NULL);
    for (size_t i = 0; i < count; ++i) {
        const char *name = loom_system_asset_name(i);
        CHECK(name != NULL && strstr(name, ".lua") != NULL);
        char path[192];
        int n = snprintf(path, sizeof(path), "/system/%s", name);
        CHECK(n > 0 && (size_t)n < sizeof(path));
        loom_system_view_t view = {0};
        CHECK(loom_system_read(path, (size_t)n, &view) == LOOM_SYSTEM_OK);
    }
    puts("PASS names");
    return 0;
}

int main(int argc, char **argv)
{
    if (argc > 2 && strcmp(argv[1], "all") == 0) return compare_all(argc, argv);
    if (argc == 2 && strcmp(argv[1], "denied") == 0) return denied();
    if (argc == 2 && strcmp(argv[1], "failures") == 0) return failures();
    if (argc == 2 && strcmp(argv[1], "names") == 0) return names();
    return 2;
}
