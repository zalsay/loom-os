"""Release-source scope checks for 566 (no access to a connected device)."""
import build
import storage_patch

b,_,_=build.b562.native_base()
root,_,source=b["overlay"].patches()
c=source["main/main.c"]
assert c.count(b'esp_iris_file_volume_register_deferred(')==1
assert b'#define LOOM_PACKAGE_DIR LOOM_ROOT_DIR "/packages"' in c
assert b'.base_path = LOOM_PACKAGE_DIR' in c
assert b'#error "506 Launcher control requires USB-only Iris"' in c
sdk=(root/"build/config/sdkconfig.h").read_text()
assert "#define CONFIG_TINYUSB_CDC_COUNT 2\n" in sdk
assert all(f"#define {option} " not in sdk for option in (
    "CONFIG_TINYUSB_MSC_ENABLED","CONFIG_LITTLEFS_SPIFFS_COMPAT"))
driver=(root/"vendor/loom_frozen_components/joltwallet__littlefs/src/esp_littlefs.c").read_text()
lfs=(root/"vendor/loom_frozen_components/joltwallet__littlefs/src/littlefs/lfs.c").read_text()
assert "lfs_remove(efs->fs, path)" in driver and "esp_littlefs_file_sync(efs, file)" in driver
assert "m & O_EXCL" in driver and "flags & LFS_O_EXCL" in lfs
assert "lfs_dir_commitcrc" in lfs and "lfs_bd_sync(lfs" in lfs
pkg=(build.b562.ROOT/"core/sandbox.lua").read_text()
sandbox=pkg[pkg.index("    local allow = {"):pkg.index("    for key, value in pairs(allow)")]
assert all(x not in sandbox for x in ("io =", "os =", "debug =", "dofile", "loadfile"))
store=(storage_patch.CAND/"loom_install_storage.inc").read_text()
assert '"/nand/loom-os/state/loom-usb-install-v1"' in store and "O_WRONLY|O_CREAT|O_EXCL" in store
assert all(x not in store for x in ("mkdir", "truncate", "nvs_", '"/nand/loom-os/packages'))
print("PASS: packaged Apps have no raw I/O, USB serves just the fixed package volume, no USB mass storage, and selected LittleFS does not create/remove parent directories")
