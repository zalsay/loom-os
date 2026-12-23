# 605 · Remember Wi-Fi without automatic startup connections

605 carries forward 603's unified native LoomUI, the 594 display lock, and
594/603's existing complete AI Model format. The board's STA setup and
read-only device-IP /loom/config service remain separate from AI Model.
The HTTP resource has no write controls and contains no configuration data.

Opening the board's Wi-Fi page reads the saved network in the existing
background worker. It does not connect. The passphrase need not be typed
again: the board uses it on an explicit Connect. Updating the network
name clears the old passphrase rather than trying it against a different
network. A newly supplied profile is written only after an explicit Connect
gets a new matching association and the existing STA listener has a current
address. An unchanged saved profile does not get written merely by connecting
again. Failed attempts leave the previous on-device record in place and
temporary data is erased from memory when done. On a board without protected
storage the user can connect manually, but the firmware does not fall back
to plaintext persistence.

The dedicated user-data path is `/nand/loom-os/wifi-sta-v1` on the unchanged
filesystem, separate from the original `model-profile-v1`. The production
codec reuses the existing device-key restrictions and platform authenticated
encryption, with the Wi-Fi-specific key/record context. The new record stays
out of the firmware partition and is not erased by a normal main_app-only
update. A later build must retain this v1 format to reconnect without
retyping. Returning temporarily to 594 does not use this new record (594 does
not have the feature); it does not erase it. No promises are made about a
factory data wipe or a firmware that explicitly migrates/deletes the format.

Existing AI Model saves keep the provider, HTTPS endpoint, model name,
supported thinking depth, and full key (masked only on display) in the exact
same record format. Settings UI and backend still perform no provider
requests. The current model field takes a model name; the explicit reasoning
depth applies to the supported OpenAI reasoning model names compiled in the
existing profile. Other configured models retain their provider default.

Release sizing: the initial all-feature link uses the existing zlib stream.
The final measured link changes only the *offline encoding* of the same
ordered, fixed SYSTEM assets using the already pinned local Zopfli
0.2.3.post1 wheel (15 iterations, raw Deflate). Firmware uses the unchanged
bounded DEFLATE decoder and per-asset/readback integrity checks.

Tests are isolated and offline. `test_persistence_605.py` compiles two
host readers and exercises boot/reopen, round trips and failed writes using
synthetic credentials; it also repeats the existing model storage tests.
`test_wifi_watch_605.c` and `test_sta_binding_605.py` cover the real
connection-to-save coordinator using fake radio/SDK callbacks.
`test_ui_605.py` uses target extracted Launcher Lua and the native
LVGL pointer/keyboard with simulated radio and storage.
`test_compact_605.py` checks the actual target stream against the sealed
603 content and exercises the unchanged bounded reader's fault paths.
`verify_605.py` verifies the actual RISC-V artifact's schema, old startup
and new worker call edges, exact assets, checksum, and main_app size.
