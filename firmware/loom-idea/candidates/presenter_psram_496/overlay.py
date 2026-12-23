"""Apply only diagnostics to the sealed presenter sources, never to 495r2."""
from pathlib import Path

VENDOR = "vendor/loom_frozen_components/espressif__esp_display_present/"
HEADER = "loom_present_mem_diag.h"
ADD_CONFIG = b"""# ESP-Mosaico octal PSRAM is needed by the TE presenter. Add it to the
# capability heap without relocating app sections or changing ordinary malloc.
CONFIG_SPIRAM=y
CONFIG_SPIRAM_MODE_OCT=y
CONFIG_SPIRAM_SPEED_250M=y
CONFIG_SPIRAM_BOOT_INIT=y
CONFIG_SPIRAM_USE_CAPS_ALLOC=y
CONFIG_SPIRAM_IGNORE_NOTFOUND=y
# CONFIG_SPIRAM_XIP_FROM_PSRAM is not set
# CONFIG_SPIRAM_MEMTEST is not set
"""


def replace(source, before, after):
    if source.count(before) != 1:
        raise ValueError(f"non-unique source anchor: {before[:72]!r}")
    return source.replace(before, after, 1)


def edit(path, *changes):
    body = path.read_text()
    for before, after in changes:
        body = replace(body, before, after)
    return body.encode()


def patches(base):
    src = base / VENDOR / "src"
    heap = '#include "esp_heap_caps.h"\n'
    diagnostic = heap + f'#include "{HEADER}"\n'
    return {
        VENDOR + "private_include/" + HEADER: Path(__file__).with_name(HEADER).read_bytes(),
        VENDOR + "src/runtime/present_drawbuf.c": edit(
            src / "runtime/present_drawbuf.c", (heap, diagnostic),
            ("        if (pool->buffers[index] == NULL) {\n",
             """        if (pool->buffers[index] == NULL) {
            loom_present_alloc_failed("drawbuf", index, pool->bytes,
                                      ESP_DISPLAY_PRESENT_DRAWBUF_ALIGNMENT, caps);
            if (in_psram) {
                loom_present_alloc_failed("drawbuf_fallback", index, pool->bytes,
                                          ESP_DISPLAY_PRESENT_DRAWBUF_ALIGNMENT,
                                          MALLOC_CAP_INTERNAL | MALLOC_CAP_DMA);
            }
""")),
        VENDOR + "src/producer/present_te_render.c": edit(
            src / "producer/present_te_render.c", (heap, diagnostic),
            ("    if (te_compose == NULL) {\n        return ESP_ERR_NO_MEM;",
             """    if (te_compose == NULL) {
        loom_present_alloc_failed("te_state", 0, sizeof(*te_compose), 0,
                                  MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
        return ESP_ERR_NO_MEM;"""),
            ("        if (te_compose->draw.buffers[index] == NULL) {\n            release_buffers",
             """        if (te_compose->draw.buffers[index] == NULL) {
            loom_present_alloc_failed("te_frame", index, draw_bytes,
                                      ESP_DISPLAY_PRESENT_DRAWBUF_ALIGNMENT,
                                      MALLOC_CAP_SPIRAM | MALLOC_CAP_DMA |
                                      MALLOC_CAP_8BIT | MALLOC_CAP_CACHE_ALIGNED);
            loom_present_alloc_failed("te_frame_fallback", index, draw_bytes,
                                      ESP_DISPLAY_PRESENT_DRAWBUF_ALIGNMENT,
                                      MALLOC_CAP_INTERNAL | MALLOC_CAP_DMA |
                                      MALLOC_CAP_8BIT | MALLOC_CAP_CACHE_ALIGNED);
            release_buffers"""),
            ("&te_compose->te_ctx);\n    if (ret != ESP_OK) {",
             '&te_compose->te_ctx);\n    if (ret != ESP_OK) {\n'
             '        ESP_LOGE(TAG, "stage=te_sync error=%d", (int)ret);')),
        VENDOR + "src/esp_display_presenter.c": edit(
            src / "esp_display_presenter.c", (heap, diagnostic),
            ('    ESP_RETURN_ON_FALSE(presenter, ESP_ERR_NO_MEM, TAG, "no state memory");',
             '''    if (presenter == NULL) {
        loom_present_alloc_failed("presenter_state", 0, sizeof(*presenter), 0,
                                  MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
        return ESP_ERR_NO_MEM;
    }'''),
            ("    if (ret != ESP_OK) {\n        (void)presenter_release_binding(presenter);",
             '    if (ret != ESP_OK) {\n'
             '        ESP_LOGE(TAG, "stage=target_callbacks error=%d", (int)ret);\n'
             '        (void)presenter_release_binding(presenter);')),
        VENDOR + "src/target/present_target.c": edit(
            src / "target/present_target.c", (heap, diagnostic),
            ('    ESP_RETURN_ON_FALSE(target, ESP_ERR_NO_MEM, TAG, "no target memory");',
             '''    if (target == NULL) {
        loom_present_alloc_failed("target_state", 0, sizeof(*target), 0,
                                  MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
        return ESP_ERR_NO_MEM;
    }''')),
        "main/loom_platform_display.c": edit(base / "main/loom_platform_display.c",
            ('#include "esp_err.h"\n', '#include "esp_err.h"\n' + heap),
            ("    err = display_service_presenter_start_baseline(\n",
             '''    ESP_LOGI(TAG, "present heap: psram_total=%zu psram_largest=%zu internal_dma_largest=%zu",
             heap_caps_get_total_size(MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT),
             heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT),
             heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_DMA | MALLOC_CAP_8BIT));
    err = display_service_presenter_start_baseline(
''')),
    }
