#include "rom.h"
#include "launcher_asset.h"
#include "esp_vfs.h"
#include "esp_vfs_ops.h"
#include <errno.h>
#include <fcntl.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>

/* Exactly one reader of one fixed image asset. No filesystem directory,
 * writes, persisted state, or fallback to a physical storage device. */
static struct {
    atomic_bool open;
    size_t offset;
} rom;

static int fail(int code)
{
    errno = code;
    return -1;
}

static bool valid(int fd)
{
    return fd == 0 && atomic_load(&rom.open);
}

static int open_file(void *ctx, const char *path, int flags, int mode)
{
    (void)ctx; (void)mode;
    if (strcmp(path, LOOM_ROM_FILE) != 0) return fail(ENOENT);
    if ((flags & (O_ACCMODE | O_CREAT | O_TRUNC | O_APPEND)) != O_RDONLY) return fail(EROFS);
    if (atomic_exchange(&rom.open, true)) return fail(EBUSY);
    rom.offset = 0;
    return 0;
}

static int close_file(void *ctx, int fd)
{
    (void)ctx;
    if (!valid(fd)) return fail(EBADF);
    atomic_store(&rom.open, false);
    return 0;
}

static ssize_t read_file(void *ctx, int fd, void *dst, size_t size)
{
    (void)ctx;
    if (!valid(fd)) return fail(EBADF);
    size_t left = sizeof(launcher_asset) - rom.offset;
    if (size > left) size = left;
    if (size) memcpy(dst, launcher_asset + rom.offset, size);
    rom.offset += size;
    return (ssize_t)size;
}

static off_t seek_file(void *ctx, int fd, off_t distance, int how)
{
    (void)ctx;
    if (!valid(fd)) return fail(EBADF);
    const off_t end = sizeof(launcher_asset);
    off_t origin;
    switch (how) {
    case SEEK_SET: origin = 0; break;
    case SEEK_CUR: origin = rom.offset; break;
    case SEEK_END: origin = end; break;
    default: return fail(EINVAL);
    }
    if (distance < -origin || distance > end - origin) return fail(EINVAL);
    rom.offset = (size_t)(origin + distance);
    return (off_t)rom.offset;
}

static int asset_stat(struct stat *st)
{
    *st = (struct stat){.st_mode = S_IFREG | 0444, .st_size = sizeof(launcher_asset)};
    return 0;
}

static int stat_path(void *ctx, const char *path, struct stat *st)
{
    (void)ctx;
    return strcmp(path, LOOM_ROM_FILE) == 0 ? asset_stat(st) : fail(ENOENT);
}

static int stat_fd(void *ctx, int fd, struct stat *st)
{
    (void)ctx;
    return valid(fd) ? asset_stat(st) : fail(EBADF);
}

esp_err_t loom_rom_mount(void)
{
    static const esp_vfs_dir_ops_t dir = {.stat_p = stat_path};
    static const esp_vfs_fs_ops_t ops = {
        .open_p = open_file, .close_p = close_file, .read_p = read_file,
        .lseek_p = seek_file, .fstat_p = stat_fd, .dir = &dir,
    };
    return esp_vfs_register_fs(LOOM_ROM_ROOT, &ops, ESP_VFS_FLAG_CONTEXT_PTR |
                               ESP_VFS_FLAG_STATIC | ESP_VFS_FLAG_READONLY_FS, NULL);
}
