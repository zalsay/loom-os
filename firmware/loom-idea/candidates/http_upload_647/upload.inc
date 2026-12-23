#include "upload.h"
#include "cJSON.h"
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#ifdef LOOM606_HOST
#define U647_DIR "http-inbox"
#else
#define U647_DIR "/nand/loom-os/http-inbox"
#endif

/* The HTTP server is single-threaded. The launcher may still hold a borrow
 * when a connection times out. In that case only the launcher frees it. */
static upload647 *offer647;
static bool borrowed647;
static void drop647(upload647 *r) {
    m575_wipe(r, sizeof *r + r->size + 1);
    free(r);
}
upload647 *upload647_take(void) {
    portENTER_CRITICAL(&mailbox);
    upload647 *r = offer647 && !borrowed647 && !offer647->result ? offer647 : NULL;
    if (r) borrowed647 = true;
    portEXIT_CRITICAL(&mailbox);
    return r;
}
void upload647_finish(upload647 *r, int result) {
    portENTER_CRITICAL(&mailbox);
    bool expired = offer647 != r;
    if (!expired) {
        r->result = result;
        borrowed647 = false;
    }
    portEXIT_CRITICAL(&mailbox);
    if (expired) drop647(r);
}

/* Bound recursion and object count before entering cJSON on a device stack.
 * Reject embedded NULs (the resident JSON binding uses C strings), duplicate
 * keys and nulls (which otherwise disappear from Lua arrays). */
static bool tree647(const cJSON *item) {
    if (cJSON_IsNull(item)) return false;
    for (const cJSON *p = item->child; p; p = p->next) {
        if (p->string) {
            for (const cJSON *q = item->child; q != p; q = q->next)
                if (!strcmp(q->string, p->string)) return false;
        }
        if (!tree647(p)) return false;
    }
    return true;
}
static bool json647(const char *s, size_t n) {
    int depth = 0, count = 0;
    bool quoted = false;
    for (size_t i = 0; i < n; i++) {
        unsigned char c = s[i];
        if (c < 32 && (quoted || (c != 9 && c != 10 && c != 13))) return false;
        if (quoted && c == '\\') {
            if (++i >= n || (n-i >= 5 && !memcmp(s+i, "u0000", 5))) return false;
        } else if (c == '"') quoted = !quoted;
        else if (!quoted) {
            if (c == '{' || c == '[') {
                if (++depth > 8) return false;
                ++count;
            } else if (c == '}' || c == ']') {
                if (--depth < 0) return false;
            } else if (c == ',') ++count;
            if (count > 512) return false;
        }
    }
    if (quoted || depth || memchr(s, 0, n)) return false;
    cJSON *doc = cJSON_ParseWithOpts(s, NULL, true);
    bool ok = cJSON_IsObject(doc) &&
        cJSON_IsArray(cJSON_GetObjectItemCaseSensitive(doc, "files")) && tree647(doc);
    cJSON_Delete(doc);
    return ok;
}

/* The directory is outside the USB volume. No other writer owns it.
 * Keep unfinished data invisible to Install, and verify before publishing. */
static int publish647(const upload647 *r) {
    static const char tmp[] = U647_DIR "/.pending";
    char target[sizeof U647_DIR + sizeof r->id + 8];
    if (!r->id[0] || strspn(r->id, "abcdefghijklmnopqrstuvwxyz0123456789.-") != strlen(r->id)
        || r->id[0] == '.' || strstr(r->id, "..")) return 422;
    snprintf(target, sizeof target, U647_DIR "/%s.json", r->id);
    if (mkdir(U647_DIR, 0700) && errno != EEXIST) return 503;
    struct stat st;
    if (!stat(target, &st)) return 409;
    if (errno != ENOENT || (unlink(tmp) && errno != ENOENT)) return 503;
    int fd = open(tmp, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
    if (fd < 0) return 503;
    bool ok = write(fd, r->raw, r->size) == (ssize_t)r->size && !fsync(fd);
    if (close(fd)) ok = false;
    if (ok) {
        fd = open(tmp, O_RDONLY | O_NOFOLLOW);
        ok = fd >= 0 && !fstat(fd, &st) && st.st_size == (off_t)r->size;
        char check[512];
        for (size_t i = 0; ok && i < r->size; i += sizeof check) {
            size_t n = r->size-i < sizeof check ? r->size-i : sizeof check;
            ok = read(fd, check, n) == (ssize_t)n && !memcmp(check, r->raw+i, n);
        }
        if (fd >= 0 && close(fd)) ok = false;
    }
    if (ok && atomic_load(&ready) && !rename(tmp, target)) return 200;
    unlink(tmp);
    return 503;
}

static esp_err_t response647(httpd_req_t *req, int status, bool unread) {
    const char *msg = status == 200 ? "Uploaded. Open Tools > Install on the device to install this App." :
        status == 409 ? "App already installed or a package with this ID already exists." :
        status == 403 ? "Check the device code in Tools > Wi-Fi." :
        status == 429 ? "Wait 30 seconds before trying again." :
        status == 503 ? "Launcher or storage unavailable. Try again later." :
        status == 413 ? "Maximum size: 64 KiB." :
        status == 422 ? "Invalid LoomOS App package or unsupported permissions." :
        "Send one JSON App package.";
    esp_err_t err = h643_result(req, status, 1, msg, strlen(msg));
    return unread ? ESP_FAIL : err;
}

static esp_err_t receive647(httpd_req_t *req) {
    size_t n = req->content_len;
    if (!atomic_load(&ready)) return response647(req, 503, true);
    char type[24], code[9] = {0};
    if (strcmp(req->uri, "/loom/upload") || req->method != HTTP_POST || !n ||
        httpd_req_get_hdr_value_len(req, "Transfer-Encoding") ||
        httpd_req_get_hdr_value_str(req, "Content-Type", type, sizeof type) != ESP_OK ||
        strcmp(type, "application/json")) return response647(req, 400, true);
    if (n > 65536) return response647(req, 413, true);
    bool has = httpd_req_get_hdr_value_str(req, "X-Loom-Code", code, sizeof code) == ESP_OK;
    int denied = auth647(has && strlen(code) == 8 ? code : NULL);
    m575_wipe(code, sizeof code);
    if (denied) return response647(req, -denied, true);
    upload647 *r = h643_alloc(sizeof *r + n + 1);
    if (!r) return response647(req, 503, true);
    r->size = n;
    size_t pos = 0;
    int64_t limit = esp_timer_get_time() + INT64_C(6000000);
    while (pos < n && atomic_load(&ready) && esp_timer_get_time() < limit) {
        int got = httpd_req_recv(req, r->raw + pos, n - pos);
        if (got <= 0 || (size_t)got > n-pos) break;
        pos += got;
    }
    if (pos != n || !atomic_load(&ready) || esp_timer_get_time() >= limit) {
        drop647(r);
        return response647(req, 400, true);
    }
    if (!json647(r->raw, n)) {
        drop647(r);
        return response647(req, 422, false);
    }
    portENTER_CRITICAL(&mailbox);
    offer647 = r;
    borrowed647 = false;
    portEXIT_CRITICAL(&mailbox);
    limit = esp_timer_get_time() + INT64_C(2000000);
    for (;;) {
        bool expired = !atomic_load(&ready) || esp_timer_get_time() >= limit;
        portENTER_CRITICAL(&mailbox);
        int status = expired ? 503 : r->result;
        bool borrowed = borrowed647;
        if (status) offer647 = NULL;
        portEXIT_CRITICAL(&mailbox);
        if (status) {
            if (status == 200) status = publish647(r);
            if (!borrowed) drop647(r);
            return response647(req, status, false);
        }
        vTaskDelay(pdMS_TO_TICKS(10)+1);
    }
}
