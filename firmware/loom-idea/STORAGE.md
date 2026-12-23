# Storage owner milestone

`loom_storage` is the stage-480 bridge between the Mosaico Board Manager and
ESP-Claw's logical path API. It must run after `esp_board_manager_init()`:
Board Manager initializes all selected devices, including `nand_flash`, so this
owner only obtains the existing handle with
`esp_board_manager_get_device_handle("nand_flash", ...)`.

The owner queries `mosaico_nand_flash_get_space()` and registers `/nand` as
`CLAW_PATH_DATA`, `/system` as `CLAW_PATH_SYSTEM`, and the NAND space callback
for DATA. Both paths are checked as absolute, bounded paths with no `..`
sequence before either root is changed. There is no `mkdir`, format, mount,
device re-init or fallback path in this component.

Initialization is one-shot. Invalid input, a missing handle, a failed space
query, an impossible capacity result or a path/provider error consumes the
attempt and leaves the owner not ready; later calls return
`ESP_ERR_INVALID_STATE`. The host verifier runs each scenario in a fresh
process so static one-shot state cannot hide a retry.

Stage 482 embeds the fixed stage-481 Lua snapshot into the display app.
`loom_system_read()` is a separate, read-only C provider; it does not change
`claw_paths`, register VFS or fall back to DATA. It verifies the pinned hash
before returning an immutable byte span. This does not make `/system` a
mounted filesystem. `system_resources_ready` and `runtime_verified` remain
false; `LOOM_CAP_STORAGE` is not published.

Offline verification:

```sh
python3 -B tools/verify_storage.py --output <fresh-report.json>
```

The verifier covers empty, relative and parent paths, missing NAND handles,
space-query failure/invalid capacity, duplicate initialization and failure
without retry. It uses ASan/UBSan and injected callbacks; it never accesses a
device.
