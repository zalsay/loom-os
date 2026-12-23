# Stable Runtime bootstrap autostart

The firmware's Runtime autostart hook is opt-in and disabled when its config is
missing. It only reads this DATA-root contract:

```text
DATA/loom-os-runtime/autostart.json
DATA/loom-os-runtime/bootstrap.lua
```

The config must be a JSON object with exactly `schema: 1` and `enabled: true` or
`false`. The bootstrap path is firmware-fixed and is never accepted from the
config. The Runtime-side `core.autostart` module exposes:

```lua
autostart.configure({ data_root = storage.get_root_dir() })
autostart.status()       -- { enabled, available, bootstrap_path } or nil, error
autostart.set_enabled(true_or_false) -- true or nil, error
```

Enabling is refused until the fixed stable bootstrap exists. Config updates are
written to a temporary file, renamed into place, and read back before success
is reported. Invalid config, missing bootstrap, or an async-job submission
failure does not stop the factory Claw/Works startup. A missing config means
disabled; an invalid config fails closed and is logged.

Autostart runs only after Claw starts and DATA recovery succeeds. It submits the
stable bootstrap once as an asynchronous Lua job. It does not take a release
path, execute an arbitrary configured script, enable a watchdog/restart loop,
change touch requirements, or mark the UI healthy. The normal touch gate remains
required; a blocked UI state remains blocked.

This needs firmware containing the boot hook and a deployed stable bootstrap.
A pure Runtime Lua update on older firmware does not add boot-time capability.
Do not enable it until the bootstrap and a provisioned Runtime are both present.

The native authenticated `runtime.start` HTTP action now uses the same fixed
bootstrap and shares a single submission-attempt gate with autostart. It can
start a provisioned Runtime after Claw/DATA initialization even if opt-in
autostart is disabled. It cannot deploy a release, set an arbitrary path,
replace an active job, or retry an attempted submission in the same boot.
`bootstrap_submitted` proves only asynchronous acceptance, not Runtime health.
See [native control](../docs/mosaico-input-api.md) for credentials and boot-bound
request IDs. New firmware and privileged provisioning are still required.
