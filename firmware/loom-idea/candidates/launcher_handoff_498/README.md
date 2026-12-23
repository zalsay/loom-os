# IDEA 498 — resident-display Launcher exit candidate

This overlay is derived from pinned IDEA 496 source. It does not modify
496, publish a firmware image, expose a new RPC, or change the existing
manifest-smoke START. It is not part of the booted device.

- The native owner admits one Launcher per boot. It verifies and lends the
  existing display session rather than opening a second exclusive session.
- A result-bearing cleanup runs on the current owner for the matching job,
  Lua VM and borrowed display, only after the retained runner can no longer
  dispatch Lua. The cleanup adapter must use the provided parking screen,
  detach its Lua-owned objects/references, and never close this session.
- A failed or late cleanup cannot claim Home restored. After success the
  owner loads a separate dark, large-label Home screen. The LVGL presenter
  must submit a full raster for that exact screen and generation and return
  its newly completed transfer ticket within the deadline.
- The successful boot diagnostic is archived independently. The Home
  receipt is neither a Lua VM-close permission nor a Runtime-ready signal.
  No automatic recovery or retry is attempted on ambiguity.

The missing integration is the retained runner and the actual borrowed-session
Lua/LVGL cleanup adapter for entry 497. Do not connect the stock unconditional
`lua_close()` path, treat Lua's `lua_ui_closed` as a native receipt, or call
`display_service_close` as part of borrowed cleanup. The candidate is one-shot;
re-entry, full firmware linkage and physical screen/interaction are not verified.

The focused acceptance uses two S31 object compiles with the real frozen build
flags and one host harness with deterministic LVGL/transport substitutes. The
objects are temporary; no full image is produced.
