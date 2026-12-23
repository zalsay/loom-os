# Owner-only display/touch diagnostic candidate

Call only from the selected, resident application owner task. The candidate
uses the existing adapter and owner policy, does not start the board or display
baseline, and is not registered in app startup, RPC, tests callable on-device,
or CMake. There are no Lua, gesture/exit, or application cleanup callbacks.

The diagnostic takes a new singleton through one init, at most one fixed
touch-registration/geometry/snapshot probe, and at most one explicit close on
the same owner task. It refuses to take over a previously bound adapter.
Init/probe results survive close; the close has a separately stated cooperative
budget. A late successful lock is still paired with unlock before cleanup.

- If no open was attempted, there is no new session to close.
- An error opening, even with a null handle, does not prove rollback succeeded.
  The adapter quarantines and the cycle does not close an unproven handle.
- A failed close or unusable clock can leave an owned session retained.
- A successful close response can retire the adapter's reference. It is an API
  acknowledgement only, not a verified hardware or callback release. It never
  promotes this diagnostic to Runtime ready or deployable.

The macOS fixture uses the actual C adapter/policy with explicit fake leaf
services and task identity. Target relocation against the 381 SDK context does
not run FreeRTOS or validate real cleanup timing. The next integration gate is
a legitimate presenter baseline and a versioned positive teardown receipt;
do not enable device execution or bypass these conditions based on host tests.
