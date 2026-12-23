#define main iris_original_main
#include "files_lifecycle_test.c"
#undef main
#include "loom_packages.inc"

#define PACKAGE "org.loom-os.hello.json"
#define TARGET LOOM_PACKAGE_DIR "/" PACKAGE
static iris_file_handle_t handle = {.fd = -1};
static iris_file_write_receipt_t receipt;
static iris_file_completion_t reply;
static iris_file_work_t request;

static void begin(uint8_t type)
{
    request = (iris_file_work_t){.type = type, .session_id = 42, .stream_id = handle.stream_id};
}

static void send_request(unsigned expected)
{
    process_work(&request, &reply, &handle, &receipt);
    assert(iris_get_le16(reply.payload) == expected);
}

static void path_request(uint8_t type, const char *name)
{
    begin(type);
    request.payload[0] = 9;
    iris_put_le16(request.payload + 2, strlen(name));
    memcpy(request.payload + 4, "loom-pkgs", 9);
    memcpy(request.payload + 13, name, strlen(name));
    request.payload_size = 13 + strlen(name);
}

static void upload(const uint8_t *data, size_t size, bool corrupt)
{
    path_request(ESP_IRIS_FILE_WRITE_OPEN, PACKAGE);
    iris_put_le64(request.payload + request.payload_size, size);
    request.payload_size += IRIS_FILE_WRITE_OPEN_TRAILER_SIZE;
    send_request(ESP_IRIS_FILE_STATUS_OK);
    for (size_t pos = 0; pos < size;) {
        size_t n = size - pos;
        if (n > CONFIG_ESP_IRIS_FILE_CHUNK_BYTES) n = CONFIG_ESP_IRIS_FILE_CHUNK_BYTES;
        begin(ESP_IRIS_FILE_WRITE);
        iris_put_le64(request.payload, pos);
        iris_put_le16(request.payload + 8, n);
        memcpy(request.payload + 12, data + pos, n);
        request.payload_size = 12 + n;
        send_request(ESP_IRIS_FILE_STATUS_OK);
        pos += n;
        assert(iris_get_le64(reply.payload + 4) == pos && access(TARGET, F_OK) != 0);
    }
    begin(ESP_IRIS_FILE_COMMIT);
    request.payload_size = 32;
    assert(CC_SHA256(data, (CC_LONG)size, request.payload));
    if (corrupt) request.payload[0] ^= 1;
    send_request(corrupt ? ESP_IRIS_FILE_STATUS_HASH_MISMATCH : ESP_IRIS_FILE_STATUS_OK);
    assert((access(TARGET, F_OK) == 0) == !corrupt);
}

int main(void)
{
    assert(loom_package_register() == ESP_OK);
    started = true;
    iris_file_volume_t *volume = find_volume((const uint8_t *)"loom-pkgs", 9);
    assert(volume && !strcmp(volume->base_path, LOOM_PACKAGE_DIR));
    assert(volume->capabilities == (ESP_IRIS_FILE_VOLUME_READ | ESP_IRIS_FILE_VOLUME_LIST |
                                    ESP_IRIS_FILE_VOLUME_WRITE | ESP_IRIS_FILE_VOLUME_HASH));
    path_request(ESP_IRIS_FILE_STAT_REQUEST, "");
    send_request(ESP_IRIS_FILE_STATUS_BUSY);
    assert(loom_package_publish(false) == ESP_FAIL && access(LOOM_ROOT_DIR, F_OK) != 0);
    send_request(ESP_IRIS_FILE_STATUS_IO);
    assert(mkdir(LOOM_ROOT_DIR, 0700) == 0);
    assert(symlink(LOOM_DATA_PATH, LOOM_PACKAGE_DIR) == 0);
    assert(loom_package_publish(true) == ESP_FAIL && unlink(LOOM_PACKAGE_DIR) == 0);
    assert(loom_package_publish(true) == ESP_OK);
    send_request(ESP_IRIS_FILE_STATUS_OK);
    path_request(ESP_IRIS_FILE_READ_OPEN, "../state");
    send_request(ESP_IRIS_FILE_STATUS_INVALID_ARGUMENT);
    uint8_t data[4096];
    size_t size = fread(data, 1, sizeof(data), stdin);
    assert(size > 0 && feof(stdin));
    upload(data, size, true);
    upload(data, size, false);
    path_request(ESP_IRIS_FILE_WRITE_OPEN, PACKAGE);
    request.payload_size += IRIS_FILE_WRITE_OPEN_TRAILER_SIZE;
    send_request(ESP_IRIS_FILE_STATUS_EXISTS);
    path_request(ESP_IRIS_FILE_DELETE, PACKAGE);
    send_request(ESP_IRIS_FILE_STATUS_READ_ONLY);
    path_request(ESP_IRIS_FILE_READ_OPEN, PACKAGE);
    send_request(ESP_IRIS_FILE_STATUS_OK);
    assert(iris_get_le64(reply.payload + 8) == size);
    for (size_t pos = 0; pos < size;) {
        begin(ESP_IRIS_FILE_READ);
        request.payload_size = 12;
        iris_put_le64(request.payload, pos);
        iris_put_le16(request.payload + 8, CONFIG_ESP_IRIS_FILE_CHUNK_BYTES);
        send_request(ESP_IRIS_FILE_STATUS_OK);
        size_t n = reply.payload_size - IRIS_FILE_READ_DATA_HEADER_SIZE;
        assert(n && n <= size - pos);
        assert(!memcmp(data + pos, reply.payload + IRIS_FILE_READ_DATA_HEADER_SIZE, n));
        pos += n;
    }
    begin(ESP_IRIS_FILE_CLOSE);
    send_request(ESP_IRIS_FILE_STATUS_OK);
    printf("PASS Iris inbox: deferred readiness, scoped access, bad hash rejected, %zu bytes committed and read back\n", size);
    return 0;
}
