# IDEA 497 candidate: manual Loom Launcher entry

This is a standalone Lua source candidate. It uses the exact 496 SYSTEM
Launcher, navigation and UI modules with real Lua and is not selected by the
496 image, its asset packer or its single-use START. No default boot path,
capability flags, Vibe/bootloader/partitions, DATA, or acceptance hooks change.

The private `entry.run({active=...})` is for one fresh, native-owned VM; the
owner must bound the session and stop from its own task. The Launcher uses a
fixed demo, read-only settings page, and an explicit **Exit to IDEA Home**
tile. Callbacks only enqueue actions. Cleanup happens after LVGL dispatch has
returned, a stop supersedes newly queued navigation, and pending actions are
cleared before teardown. Closing wins only when `ui.shutdown()` returns true.

The native integration must consume both fields of the returned receipt:

- `user_exit / lua_ui_closed`: the Lua UI reports one successful shutdown.
  It does not certify callback drain, completed default-home repaint, or
  safe VM close.
- `owner_stopped`, `tick_limit`, or `failed` remain distinct from an explicit
  exit even if Lua-side cleanup succeeds. The iteration cap is not a
  wall-clock or native task timeout.
- `blocked` or `unknown`: do not re-enter, free the VM, or start a replacement
  display owner. Preserve the live ownership evidence; never blindly retry.
- `not_acquired`: this entry did not acquire a UI, or UI init rejected and
  reported no remaining Lua-side cleanup.

Next integration: adapt the 405 trial's link-tested lease-return/fallback painter
to the 496-based profile, use a separate manual Launcher command, and have a
resident native owner attest exact transfer completion on return. Do not run
this entry by swapping the manifest path in 496's stock `cap_lua_run_script`
runner: the diagnostic already owns the exclusive LVGL lease and that runner's
unconditional VM close cannot consume a blocked cleanup receipt.

IDEA Home means a local default screen in the Loom IDEA; it is not the original
factory main application or Vibe mode. Hardware boot-mode transitions are not
part of the Lua exit.
