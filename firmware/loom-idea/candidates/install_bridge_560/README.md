# 560: opt-in, local-only HTTP → Iris USB → Loom Install catalog

This App-only candidate derives from sealed IDEA 556. Production IDEA does **not** run the old on-device LAN HTTP worker. Build and validation make no device requests. The separately authorized live installation is recorded in session 561 below; the build and test scripts themselves neither install nor touch hardware.

## Design

There is exactly one HTTP action: bodyless `POST /v1/loom/install-catalog/open`. The manually started Mac process binds IPv4 loopback only, serves for at most 120 seconds, requires a random per-run bearer from a mode-0600 file in a private temporary directory, consumes one authenticated attempt, and rejects browser Origin, foreign Host, body, and other paths. The bearer is neither persisted nor written to logs or arguments. No LAN server, connection relay to the LAN, general RPC/coordinate/API proxy, arbitrary files, auto-install, App start, settings mutation or device update is exposed.

The candidate extends the existing Iris USB control service with one semantic launcher action, bound to the selected device, installed ELF, current boot, current control revision, and actual action ticket. A **physical** tap on **Settings → Allow USB Install (45s)** is required after the USB session connects. That one-time arm is in RAM, bound to that session, and consumed by admission. A different session, action replay, expiry, wrong mode, and a local UI departure fail closed. Only the resident owner Lua binding may arm it. A physical navigation event wins over a queued remote operation. The remote action invokes the same catalog as the physical Install button; confirming an installation is still done on the device. Existing app ownership, foreground rules and package permissions are unchanged.

No command below starts anything automatically. To use after a separately approved deployment (not available on 556), start `bridge.py` with the pinned Iris Python, the matching sealed 560 or 562 build receipt (beside its exact app-only image), and the currently verified device/USB pair. The bridge verifies the receipt and image before opening USB, then requires the matching live ELF and boot before serving and acting. Then arm on the device and have an authorized local caller use the ephemeral bearer for **one** bodyless POST. Do not repeat a timed-out request; inspect the screen first. Closing the tool or waiting for expiry removes the temporary bearer. Documentation for deployment or network permission is not implied by this candidate. The Mac same-account user (and local system administrators) is inside the trust boundary; this is not an Internet-facing server.

## Offline validation

From the root of the checkout, run these using Python 3 (use the pinned ESP-IDF SDK Python for the build):

- `test_bridge.py`: real loopback HTTP server with fake USB; both exact builds, altered receipt/image, cross-build and wrong live identity, valid token, missing/wrong credentials, Host/Origin, wrong routes/body, expiry, replay, wrong boot and ticket, bounded failure.
- `check_native.py`: actual generated C control code compiled for the host; rejects TCP, no physical arm, invalid boot/revision/session, expiration, replay and non-owner Lua; validates the single applied receipt.
- `check_idea.py`: native LVGL host execution of 560 IDEA-owner `main.lua`; no LAN worker, physical opt-in, catalog opens without installing, no replacement of a subview/active App, and existing manual install/open/stop/uninstall works.
- `build.py NEW_DIRECTORY`: verifies the sealed 556 image, builds and checks the ESP32-S31 app-only image, compares retained Vibe layout and bootloader pins, embeds and verifies all 74 SYSTEM Lua assets. It generates no bootloader, partition table, Vibe or combined flash image.

The 560 image was later confirmed installed and booting on the development board in [session 561](../../../../copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-12-18-ep04-idea-561-update-560/验收记录.md). The HTTP-triggered catalog action and real-board USB timing are still unverified.
