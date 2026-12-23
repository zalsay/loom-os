# 565 · paired Mac USB Install, no blue status fill

An app-only candidate derived from the exact sealed 562. It does not modify or deploy 562. The candidate archive is in `copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-12-18-ep04-idea-565-paired-install-candidate`.

## Initial enrollment, only after a separately authorized deployment

1. Build the local helper, `/usr/bin/swiftc MacKey.swift -o /path/to/loom-mac-key`, keeping the resulting trusted executable in a private directory. Use the pinned Iris Python from the adjacent 560 tool.
2. With only the selected board connected, run `paired_bridge.py pair --build-receipt <565 RESULT.json> --key-tool <loom-mac-key> --device-id <known id> --control <verified control tty> --data <verified data tty>`.
3. On Loom, open **Settings → Pair Mac for Install** while the pairing tool is connected. Press Return in the Mac tool, then **Check** on Loom. Compare **all three groups** shown on the Mac and device (96-bit fingerprint); only tap **Trust Mac** if they are identical. One request is retained in RAM at a time, pinned to that boot and USB session and expiring after 120 seconds. Until the explicit local confirmation succeeds, USB opening is denied. Only one previously trusted Mac key is supported; replacing it requires forgetting it first.
4. Thereafter run the same command in `serve` mode. The Mac bearer is private, loopback-only and one-shot. A bodyless authorized POST opens the same Install catalog as the physical button; it never installs, switches or launches an app. No repeated physical tap or new pairing is needed across reconnects or ordinary reboots. The bridge is not an always-listening service and is not installed as a background launch item.
5. To revoke, open **Settings → Forget paired Mac → Forget** on the device. This blocks the current challenge and future opens. A storage error is reported as failure, not as durable revocation; if that occurs, keep the USB disconnected and do not rely on the old permission after reboot until it has been cleared successfully.

## Implementation boundaries

- The firmware uses the existing USB-only Iris Launcher control RPC. It never enables the legacy on-device HTTP or LAN service. The old one-tap unauthenticated wire request cannot open Install in 565. The preexisting unrelated control actions were not broadened. A remote request does not replace an active App or a competing local navigation action.
- A P-256 private key is generated in the Mac Secure Enclave without software fallback. Only its enclave-wrapped identity is stored in a private 0700 directory and 0600 file. No raw private key is exposed or transferred. The ESP retains only the authorized public key in one named NVS entry. Local ownership and successful persistence are required to enroll or revoke; storage errors fail closed for the current boot. ESP partition layout, bootloader, Vibe and application package stores are unchanged by the build.
- Once paired, each request uses a fresh 8-second one-use challenge. The device derives a boot-local nonce via HMAC-SHA256 with a 256-bit seed drawn from the ESP-IDF startup SAR entropy source. The signed domain binds the specific Install action, new nonce, boot, active Iris USB session and launcher revision. Signature verification uses PSA ECDSA P-256/SHA-256. Stale/replayed/revoked/invalid proof does not open the catalog; uncertain responses are never automatically retried.
- As before, other arbitrary users on the same Mac account and privileged local software are inside that account's trust boundary; the service is not a defense against a compromised Mac/firmware or an active relay built into the physical USB path. The Mac bridge checks the exact sealed build receipt and app image, selected USB endpoints and live ELF/boot before listening or dispatching.
- For the visual change, only the IDEA-owned system status strip's background is transparent over black. The status title, navbar geometry, buttons, Settings/Back behavior and non-IDEA theme path are retained. It does not recolor or remove the native boot or Recovery UI.

## Offline verification

- `build.py NEW_DIRECTORY`: exact sealed 562 source/assets, 565 S31 application link, all 74 embedded assets, checksummed app-only image, unchanged protected layout.
- `check_native.py`: actual generated C and owner Lua under host tests; simulated NVS and crypto inputs exercise local enrollment, foreign key, wrong session/boot, expiry, replay, cancellation, revocation and storage errors.
- `test_bridge.py` plus adjacent 560 `test_bridge.py`: signed transport binding and local HTTP bearer/route behavior. No USB hardware.
- `MacKey.swift selftest` and `selftest-enclave`: disposable key/signature and wrapped key reopening on this Mac. No product identity created.
- `check_idea.py NEW_DIRECTORY`: real 480×480 LVGL host comparison plus interactions. This uses simulated App data and a test pairing callback, not a live device.
