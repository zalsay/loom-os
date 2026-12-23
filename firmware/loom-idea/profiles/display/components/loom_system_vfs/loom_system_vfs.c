#include "loom_system_vfs.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

#include "esp_vfs.h"
#include "freertos/FreeRTOS.h"
#include "loom_system_assets.h"

#define LOOM_SYSTEM_VFS_SLOTS 4
#define LOOM_SYSTEM_VFS_PATH_MAX 192
#define LOOM_SYSTEM_VFS_FD_BASE 0

typedef struct {
    const unsigned char *data;
    size_t size;
    off_t offset;
    bool used;
} loom_system_vfs_slot_t;

static loom_system_vfs_slot_t s_slots[LOOM_SYSTEM_VFS_SLOTS];
static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;
static bool s_mounted;

static int slot_from_fd(int fd)
{
    if (fd < LOOM_SYSTEM_VFS_FD_BASE ||
        fd >= LOOM_SYSTEM_VFS_FD_BASE + LOOM_SYSTEM_VFS_SLOTS) {
        return -1;
    }
    return fd - LOOM_SYSTEM_VFS_FD_BASE;
}

static bool full_path(const char *path, char *out, size_t size)
{
    if (!path || !out || size < sizeof("/system/")) {
        return false;
    }
    int written = snprintf(out, size, "/system%s", path[0] == '/' ? path : "/");
    if (written < 0 || (size_t)written >= size) {
        return false;
    }
    if (path[0] != '/') {
        written = snprintf(out, size, "/system/%s", path);
        if (written < 0 || (size_t)written >= size) {
            return false;
        }
    }
    return true;
}

static int system_open(const char *path, int flags, int mode)
{
    (void)mode;
    if ((flags & (O_WRONLY | O_RDWR | O_CREAT | O_TRUNC | O_APPEND)) != 0) {
        errno = EROFS;
        return -1;
    }
    char full[LOOM_SYSTEM_VFS_PATH_MAX];
    loom_system_view_t view = {0};
    if (!full_path(path, full, sizeof(full)) ||
        loom_system_read(full, strlen(full), &view) != LOOM_SYSTEM_OK) {
        errno = ENOENT;
        return -1;
    }

    portENTER_CRITICAL(&s_lock);
    int result = -1;
    for (int i = 0; i < LOOM_SYSTEM_VFS_SLOTS; ++i) {
        if (!s_slots[i].used) {
            s_slots[i] = (loom_system_vfs_slot_t){
                .data = view.data, .size = view.size, .offset = 0, .used = true};
            result = LOOM_SYSTEM_VFS_FD_BASE + i;
            break;
        }
    }
    portEXIT_CRITICAL(&s_lock);
    if (result < 0) {
        errno = EMFILE;
    }
    return result;
}

static int system_close(int fd)
{
    const int slot = slot_from_fd(fd);
    if (slot < 0) {
        errno = EBADF;
        return -1;
    }
    portENTER_CRITICAL(&s_lock);
    if (!s_slots[slot].used) {
        portEXIT_CRITICAL(&s_lock);
        errno = EBADF;
        return -1;
    }
    s_slots[slot] = (loom_system_vfs_slot_t){0};
    portEXIT_CRITICAL(&s_lock);
    return 0;
}

static ssize_t system_read(int fd, void *dst, size_t size)
{
    const int slot = slot_from_fd(fd);
    if (slot < 0 || !dst) {
        errno = EBADF;
        return -1;
    }
    portENTER_CRITICAL(&s_lock);
    loom_system_vfs_slot_t *entry = &s_slots[slot];
    if (!entry->used) {
        portEXIT_CRITICAL(&s_lock);
        errno = EBADF;
        return -1;
    }
    size_t remaining = entry->offset < (off_t)entry->size
        ? entry->size - (size_t)entry->offset : 0;
    size_t count = size < remaining ? size : remaining;
    memcpy(dst, entry->data + entry->offset, count);
    entry->offset += (off_t)count;
    portEXIT_CRITICAL(&s_lock);
    return (ssize_t)count;
}

static off_t system_lseek(int fd, off_t offset, int whence)
{
    const int slot = slot_from_fd(fd);
    if (slot < 0) {
        errno = EBADF;
        return -1;
    }
    portENTER_CRITICAL(&s_lock);
    loom_system_vfs_slot_t *entry = &s_slots[slot];
    if (!entry->used) {
        portEXIT_CRITICAL(&s_lock);
        errno = EBADF;
        return -1;
    }
    off_t base = whence == SEEK_SET ? 0 :
                 whence == SEEK_CUR ? entry->offset :
                 whence == SEEK_END ? (off_t)entry->size : -1;
    if (base < 0 || offset < -base || base + offset < 0 ||
        base + offset > (off_t)entry->size) {
        portEXIT_CRITICAL(&s_lock);
        errno = EINVAL;
        return -1;
    }
    entry->offset = base + offset;
    off_t result = entry->offset;
    portEXIT_CRITICAL(&s_lock);
    return result;
}

static int fill_stat(const char *path, struct stat *st)
{
    if (!st) {
        errno = EINVAL;
        return -1;
    }
    char full[LOOM_SYSTEM_VFS_PATH_MAX];
    loom_system_view_t view = {0};
    if (!full_path(path, full, sizeof(full)) ||
        loom_system_read(full, strlen(full), &view) != LOOM_SYSTEM_OK) {
        errno = ENOENT;
        return -1;
    }
    *st = (struct stat){
        .st_mode = S_IFREG | 0444,
        .st_size = (off_t)view.size,
    };
    return 0;
}

static int system_fstat(int fd, struct stat *st)
{
    const int slot = slot_from_fd(fd);
    if (slot < 0 || !st) {
        errno = EBADF;
        return -1;
    }
    portENTER_CRITICAL(&s_lock);
    if (!s_slots[slot].used) {
        portEXIT_CRITICAL(&s_lock);
        errno = EBADF;
        return -1;
    }
    *st = (struct stat){
        .st_mode = S_IFREG | 0444,
        .st_size = (off_t)s_slots[slot].size,
    };
    portEXIT_CRITICAL(&s_lock);
    return 0;
}

static int system_stat(const char *path, struct stat *st)
{
    return fill_stat(path, st);
}

static const esp_vfs_dir_ops_t s_dir = {
    .stat = system_stat,
};

static const esp_vfs_fs_ops_t s_vfs = {
    .open = system_open,
    .close = system_close,
    .read = system_read,
    .lseek = system_lseek,
    .fstat = system_fstat,
#if CONFIG_VFS_SUPPORT_DIR
    .dir = &s_dir,
#endif
};

esp_err_t loom_system_vfs_init(void)
{
    if (s_mounted) {
        return ESP_OK;
    }
    esp_err_t err = esp_vfs_register_fs("/system", &s_vfs,
                                        ESP_VFS_FLAG_STATIC | ESP_VFS_FLAG_READONLY_FS,
                                        NULL);
    if (err == ESP_OK) {
        s_mounted = true;
    }
    return err;
}

esp_err_t loom_system_vfs_deinit(void)
{
    if (!s_mounted) {
        return ESP_OK;
    }
    for (int i = 0; i < LOOM_SYSTEM_VFS_SLOTS; ++i) {
        if (s_slots[i].used) {
            return ESP_ERR_INVALID_STATE;
        }
    }
    esp_err_t err = esp_vfs_unregister("/system");
    if (err == ESP_OK) {
        s_mounted = false;
    }
    return err;
}

bool loom_system_vfs_mounted(void)
{
    return s_mounted;
}
