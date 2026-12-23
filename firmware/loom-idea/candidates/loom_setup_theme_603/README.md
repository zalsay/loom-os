# 603: Native LoomUI setup

Scope: unify the **on-device** IDEA Wi-Fi and AI Model views with Launcher Settings.
The source of the native palette and core metrics is the exact LoomUI theme in
the sealed 594 ELF, not a parallel palette. The 480px view leaves the real
Loom OS top label visible and shares Settings' title grid, mark, body fonts,
card, and action geometry. AI Model has a dedicated scroll area that holds
position across input and Save; the footer remains reachable. Native input
editors share the same surfaces, keyboard, and Back/Cancel/Done
treatment; password and API Key entry are still blind.

The link adds only this native presentation overlay. 594's display-session
lock, background model storage, profile/provider validation, encryption and
masking, explicit Wi-Fi connection, IP-state refresh, and static Wi-Fi route
behavior are unchanged. The static network route remains device-IP
`/loom/config` GET/HEAD only after the device itself joins Wi-Fi, with no
credential or profile transport and no changes to the webpage. Neither
watchdog protections, startup behavior, partitions, existing app state,
pairing nor asset content are intentionally changed.

Validation (all offline):
- `link_603.py SEALED_571_MAP SEALED_575_ELF SEALED_587_ELF SEALED_588_ELF SEALED_594_ELF NEW_BUILD`:
  pinned build, verifies the actual linked 74 Lua modules, fonts and HTML
  against sealed 594.
- `../local_setup_display_lock_594/verify_594.py NEW_BUILD SEALED_587_ELF SEALED_588_ELF NEW_READBACK NEW_BIN`:
  original display-lock, target, image integrity and partition-size checks.
- `test_603.py 594 SEALED_594_ELF SEALED_594_ELF NEW_594_HOST_RASTERS` and
  `test_603.py 603 NEW_ELF SEALED_594_ELF NEW_603_HOST_RASTERS`: execute the
  actual embedded Launcher through native LVGL touch and keyboard events.
  These tests use disposable package/storage fixtures, no hardware or
  Wi-Fi traffic.
- `verify_theme_603.py` produces a comparative raster and identity report.
- The existing `test_storage_587.py` exercises the unchanged storage with
  synthetic credentials and verifies masking, encrypted saving and failed
  write recovery without network or device access.

This is a local candidate, not a device installation result. Model-provider
requests and browser access on the physical board are not part of the test.
