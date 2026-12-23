# Owned-slot Lua backup exporter

`mosaico_lua_backup_export_owned.lua` is an isolated, one-shot exporter for a source file already on `/nand`. It does not change or relax `mosaico_lua_backup_export.lua` and does not infer absence from `storage.stat` errors.

## Contract

Load the module and call:

```lua
local exporter = dofile("tools/mosaico_lua_backup_export_owned.lua")
local result, code = exporter.export({
    source = "/nand/apps/example/main.lua",
    nonce = "0123456789ab",
})
```

The options table must contain exactly `source` and `nonce`. The source is a printable-ASCII `/nand/` path with no traversal components, control characters, backslash, or colon. The nonce is exactly 12 lowercase hexadecimal characters. The source string may not equal either derived slot. Callers cannot choose output or report paths.

`slot_artifacts(nonce)` returns the fixed `output` and `report` paths, plus the exact `output_pending`, `report_pending`, and `report_started` marker strings. For nonce `0123456789ab`, the paths are:

- `/nand/inbox/owned-backup-0123456789ab.bin`
- `/nand/inbox/owned-backup-0123456789ab.report`

Both files must already exist as regular files. Before any source metadata/read or write, each slot is checked with `storage.stat` for the exact expected size and opened `rb` for a bounded `marker_length + 1` byte readback. The bytes must exactly match the role- and nonce-specific canonical `PENDING` marker. Unknown/two-value `stat` failures, missing files, directories, permission errors, size mismatches, malformed markers, and prior `STARTED`, `COMPLETED`, partial, or real data all fail closed. `storage.exists` is not consulted.

After source regular-file metadata and size are validated, both pending slots are verified again. Only then is the report changed to `STARTED`; the transition is flushed, closed, and read back exactly. The output marker is checked again immediately before its fixed derived path is opened `wb`. Source bytes are read only as binary, in exact chunks of at most 256 bytes, with a 128 KiB limit, a 30-second `system.millis` budget, and a final one-byte growth check. Short, irregular, growing, shrinking, or unreadable input stops the operation. Writes, flushes, closes, clock failures, and report verification failures also stop it; every opened handle is closed where the runtime permits.

On success, the report is replaced only if it still exactly matches this invocation's `STARTED` marker, then flushed, closed, and read back. Its canonical fields are `schema`, `version`, `nonce`, `role=report`, `state=COMPLETED`, `source_bytes`, `output_bytes`, and `sha256`. It contains neither source path, file contents, nor raw exception text. The return value contains schema, nonce, byte counts, and SHA-256 but no paths. Failures return `(nil, stable_code)` without exposing storage/IO exception details.

## Safety boundary

This is intentionally one-shot, not an atomic create/compare-and-swap protocol. The marker is checked before a later `wb`, so another writer can replace a slot in that interval. Rechecking narrows the race but cannot eliminate it. Do not run concurrently, retry with the same nonce, delete or restore partial files, or treat multiple clicks as safe. A per-module in-memory nonce guard rejects another call in the same loaded module, including when a report `wb` fails before changing the PENDING bytes; this guard does not survive module reload/reboot and is not a persistence or concurrency guarantee. A failure after the transition leaves `STARTED` and any partial owned output in place; use a separately prepared fresh nonce/slot set after review. A report write failure before the `STARTED` body can be established may leave a partial or unchanged report, which is also not permission to retry blindly, including after reloading the module.

Source stat size is checked before and after the `STARTED` transition, and the read loop detects observed growth/shrinkage. A same-size concurrent rewrite is not a filesystem snapshot; the hash describes the exact bytes successfully copied. Path-string collision checks do not detect filesystem aliases such as symlinks/hard links if the device storage layer follows them. These limitations are deliberate and must not be described as atomic ownership or concurrency safety.

The SHA-256 is calculated from the source chunks passed to successful writes. The output file is checked for regular-file type and size, not reopened for a full byte/hash readback. A `COMPLETED` report is therefore not proof of a fully readback-verified backup; a separate bounded download and independent hash comparison are still required before accepting a device backup.

## Host test

The standalone mock test is:

```sh
lua tests/mosaico_lua_backup_export_owned_test.lua
```

It covers preallocated markers on the two-return-error backend shape, unknown destinations, cross-role/nonce markers, prior/partial content, races caught by the final check, bounded SHA-256 copies, source mutation, IO/clock/cleanup failures, and retry refusal. Every mock file open enforces the source-read-only and fixed-slot-write boundary. The main agent reviews and runs the host test in its separately prepared recording session. It does not exercise Mosaico firmware or a real device.

## Fresh Works entry and deployment

`tools/mosaico_owned_backup.py` renders an independent `Loom Backup <nonce-prefix>` entry with the SHA-pinned exporter embedded. It reads only a bounded, private, schema-1 binding containing this nonce and source pointer. The binding is not embedded in public artifacts. Its output/report marker contract is schema 1, independent of the older schema-2 diagnostic probes. A printed `completed` is not accepted instead of the report and downloaded bytes.

Deployment requires a fresh `...-ep04-owned-backup-deploy-<id>` session, reviewed input/artifact SHA-256 manifest, exact manifest-digest approval, private 0700 directory/0600 binding and live formal Otty/QuickTime recording gates. Each request revalidates these inputs. It creates two new directories and five new files (script, private binding, output PENDING, report PENDING, launcher last), at most 27 requests / 90-second checked budget. Routes and POST bytes are fixed to this nonce; source/old reports, run/restart/delete/config APIs are excluded. A failed or ambiguous write is journaled and never retried or cleaned up. HTTP create APIs are not atomic exclusive-create operations: preflight/listing checks do not protect against a concurrent writer. Use only one operator, no concurrent deployment.

Uploads are read back byte-for-byte; this is not execution, Works registry visibility, source export, full backup, or Runtime acceptance. If the new title is absent after checking every Works page, request authorization for one normal restart; do not repeatedly upload or click old entries. Execution and the independent bounded download/hash comparison are separate, explicitly authorized recording sessions. Local journal schema 2 is only transport metadata, not the Lua marker/report contract.

Focused offline tests: `LOOM_TEST_LUA=<verified-lua> python -B -m unittest tools.tests.test_mosaico_owned_backup -v`. The real rendered Lua entry is run against in-memory IO/storage/JSON mocks, including safe failure paths; transport tests use only a fake device.
