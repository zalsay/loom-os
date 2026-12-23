# IDEA 507 — reopen Loom from IDEA Home

507 is an offline candidate layered on the exact generated sources of the
packaged 506. It preserves startup into Loom, the Demo, and Exit to IDEA Home.
A clean exit now closes the Lua VM and leaves one reusable native Home screen.
The Home button **Open Loom** and the USB Iris **REOPEN** action converge on the
same app_main owner. Neither restarts the board.

Only a current, fully presented Home and a valid display lease can precede
another Launcher. Each open uses a new owner job, VM, and strictly newer frame
proof. Duplicate, stale or failed transitions are not retried. An unclean
release keeps the existing quarantine and retains the VM; a successful
reopen does not probe or confirm OTA again.

## USB compatibility and success

Uses the existing USB-only service `0x4c4f`, method 1, with the existing schema
1 envelope. REOPEN is action **4**, valid from IDEA Home (view **5**) only.
The request still binds the observed Boot ID and current revision. The existing
single active intent, session and expiry rules are retained. A new status view,
OPENING (**7**), distinguishes a consumed request from a successful one.
An accepted request is not proof of launch: require the same Boot ID, the
queued action ticket, and APPLIED (**3**) at Launcher (view **1**). APPLIED
requires the new Launcher first-frame proof. Local button actions do not
create a USB ticket; a historical outcome can remain in the status reply.

The sealed 506 host runner only recognizes actions 0–3 and views 0–6. It must
not be used unchanged for 507. A future recorded live harness should permit the
new enums only for a positively identified 507 image, and must not retry an
uncertain request. No network listener, arbitrary touch, Lua upload or new
Iris method was added.

## Verify

From the repository root:

```sh
python3 -B firmware/loom-idea/candidates/launcher_reopen_507/verify.py link
```

The check verifies the 506 source receipt, then compiles the changed S31
translation units and links a temporary application ELF using the existing
cache. The host runs the generated native owner, presenter ledgers, runner,
borrowed adapter and RPC with real Lua and frozen SYSTEM assets; graphics and
device primitives are simulated. It checks the complete boot → Home → USB
reopen → Home → button reopen → Home cycle, USB admission/expiry, stale
frames, a non-current Home, loss of display lease, and an unsuccessful cleanup.
Temporary outputs are removed; there is no flash image or device access.

Device acceptance remains pending. Package only the standalone IDEA
`main_app` before proposing an update that leaves Vibe/recovery intact. After
separate authorization and installation, check the first boot, then EXIT →
REOPEN → EXIT over USB with the same Boot ID and the expected visible frames.
The physical button still needs its own on-device press/observation.
